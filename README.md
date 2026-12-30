# E-Wallet Transaction Reconciliation Pipeline

A daily data pipeline that compares e-wallet records with bank records and flags every transaction that does not match. **All data in this project is simulated.** It contains no real users, transactions or company data.

Built with Python, SQL, PostgreSQL, Apache Airflow 3 and Docker.

![33 daily runs in Airflow, all successful](docs/images/airflow-grid.png)

## The problem

When someone pays with an e-wallet, the payment is recorded twice: once by the e-wallet and once by the bank. The two records should agree, but sometimes they do not. A record can be missing on one side, have a different amount, appear twice, or reach the bank file days later. Unless someone compares both sides every day, these differences stay hidden.

This pipeline compares them daily and gives each transaction one status:

| Status | Meaning |
|---|---|
| `MATCHED` | Both sides agree |
| `MATCHED_LATE` | Both sides agree, but the bank recorded it 1 to 3 days later |
| `AMOUNT_MISMATCH` | Found on both sides with different amounts |
| `MISSING_IN_BANK` | Only the e-wallet has it |
| `MISSING_IN_WALLET` | Only the bank has it |
| `PENDING` | Made at 23:30 or later and not in the bank file yet, so it is too early to call it missing |

## How it works

```mermaid
flowchart LR
    W[wallet CSV] --> LW[load_wallet]
    B[bank CSV] --> LB[load_bank]
    LW --> T[transform]
    LB --> T
    T --> R[reconcile]
    R --> Q[quality_check]
    Q --> S[summary]
    T -.-> D[(duplicate_rows)]
    R -.-> RR[(recon_result)]
    S -.-> DS[(daily_summary)]
```

1. **Load** copies each CSV file into a raw table without changing it. A missing or malformed file stops the run with a clear message.
2. **Transform** records duplicates in their own table and keeps one row per transaction, using `ROW_NUMBER()`.
3. **Reconcile** pairs both sides with a `FULL OUTER JOIN` and assigns the status.
4. **Quality check** stops the pipeline if it finds an empty ID, a repeated transaction, a wallet transaction without a result, or an unknown status.
5. **Summary** stores the number of transactions and the total amount per status and day.

Airflow runs these steps every day at midnight Jakarta time, for the day that has just ended. The DAG only sets the order and the schedule. The logic is in `src/` and `sql/`, so it also runs and can be tested without Airflow.

![The six steps in the Airflow graph view](docs/images/airflow-graph.png)

### Design decisions

- **Late bank records.** Each run also recalculates the three days before it, so a transaction reported as missing becomes `MATCHED_LATE` when its bank record arrives. The window is a single setting in `src/config.py`.
- **Safe reruns.** Every step replaces the rows of the dates it handles, inside one database transaction. Running a date again never adds or duplicates data.
- **Repairing later days.** If a day fails and is rerun after later days have finished, those later days are recalculated too. Otherwise a late transaction could be reported twice.
- **Hidden answer key.** The planted errors are listed in a separate file that is not mounted into the Airflow containers. Only the evaluation script reads it.

## Results

Test data: 300,000 transactions over 30 days, plus 3 extra days for late bank records.

| Planted error | Planted | Found | Missed | False alarms |
|---|---:|---:|---:|---:|
| Amount mismatch | 3,000 | 3,000 | 0 | 0 |
| Duplicate | 3,000 | 3,000 | 0 | 0 |
| Late, next day | 3,000 | 3,000 | 0 | 0 |
| Late, 2 to 3 days | 3,000 | 3,000 | 0 | 0 |
| Missing in bank | 3,000 | 3,000 | 0 | 0 |
| Missing in wallet | 3,000 | 3,000 | 0 | 0 |

These numbers show that the rules work as designed. They do not predict accuracy on real data, because the errors were planted by the same project that detects them.

On a laptop, Airflow took about 5 seconds per day of data and about 3 minutes for all 33 days.

### What happens when a file is missing

I removed one bank file on purpose and ran that day again. `load_bank` failed after three attempts, the later steps did not run, and the failure was written to the `pipeline_alerts` table. The earlier results stayed unchanged. After I restored the file and reran the day, the results were identical to those before the test.

![A run stopped on purpose: load_bank failed and the later steps did not run](docs/images/airflow-failure.png)

## Run it yourself

You need Docker with Docker Compose, Python 3.11 or newer, and about 4 GB of free memory. The commands are for Linux, macOS or WSL.

**1. Get the code and install the Python packages**

```bash
git clone https://github.com/aikathalita/ewallet-reconciliation-pipeline.git
cd ewallet-reconciliation-pipeline
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

**2. Create your settings file**, then open `.env` and replace every `change_me`

```bash
cp .env.example .env
```

**3. Generate the simulated data.** Do this before starting Docker

```bash
python src/generate_data.py --days 30 --trx-per-day 10000
```

**4. Start PostgreSQL and Airflow.** The first start downloads the images

```bash
docker compose up -d --wait
```

**5. Turn on the DAG.** It processes all 33 days, oldest first

```bash
docker compose exec airflow-scheduler airflow dags unpause reconciliation -y
```

Follow the progress at http://localhost:8080. The username is `admin` and the password is `AIRFLOW_ADMIN_PASSWORD` from your `.env`.

**6. When all runs are finished, compare the results with the answer key**

```bash
python src/evaluate.py
```

**Run the tests.** They use their own temporary database

```bash
pytest
```

**Run one step without Airflow**

```bash
python src/load.py wallet 2026-11-10
python src/run_sql.py reconcile 2026-11-10
```

**Stop everything.** Add `-v` to delete the stored data as well

```bash
docker compose down
```

## Project structure

```
dags/       Airflow DAG: order and schedule only
sql/        Transform, reconcile, quality check and summary
src/        Data generator, loader, SQL runner, alerts and evaluation
tests/      Eight end-to-end tests
docs/       Runbook and screenshots
```

If a run fails, see the [runbook](docs/runbook.md).

## AI assistance

This project was built with the help of [Claude Code](https://claude.com/claude-code). The results were checked with automated tests and against the answer key of planted errors.

## Limitations

- **The data is simpler than real data.** It contains only the error types I planned for, and each type affects 1% of transactions. That rate was chosen for testing and is not based on real figures.
- **`MISSING_IN_BANK` is provisional for three days**, because the bank record may still arrive.
- **A bank record that is four or more days late is not matched.** It appears as `MISSING_IN_BANK` on the first date and `MISSING_IN_WALLET` on the later one.
- **Only duplicates within one file are removed.** If the bank sends the same transaction again in a later file within the window, the quality check stops the run and someone has to look at it.
- **Alerts are only written to a table.** Nobody is notified, and an alert cannot be stored if the database itself is down.
- **It runs on one machine.** The tables have no indexes or partitions, which is fine for 300,000 transactions but not for years of data.
