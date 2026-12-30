# Runbook

What to do when the reconciliation pipeline fails or its results look wrong. Run all commands from the project folder. They use the database user `recon` and the database `reconciliation` from `.env.example`.

## Start here

**1. Find out what failed.** An alert is written after a step has failed three times.

```bash
docker compose exec postgres psql -U recon -d reconciliation \
  -c "SELECT created_at, run_date, task, message FROM pipeline_alerts ORDER BY created_at DESC LIMIT 10"
```

If the table does not exist, no alert has ever been recorded. You can also open the failed task at http://localhost:8080 and read its log.

**2. Find the message in the table below and fix the cause.**

**3. Run the date again.** See [Run a date again](#run-a-date-again).

| Message contains | Section |
|---|---|
| `file for ... not found` | [A file is missing](#a-file-is-missing) |
| `is empty` or `unexpected format` | [A file is damaged](#a-file-is-damaged) |
| `invalid input syntax` | [An amount or a time is invalid](#an-amount-or-a-time-is-invalid) |
| `failed checks` | [A quality check failed](#a-quality-check-failed) |
| `connection` | [The database cannot be reached](#the-database-cannot-be-reached) |

## Run a date again

In Airflow, open the run and choose **Clear** for all its tasks. Or use the command line:

```bash
D=2026-11-10   # the date of the data
L=$(TZ=UTC date -d "$D 00:00 +0700" +%FT%T+00:00)
docker compose exec airflow-scheduler airflow tasks clear reconciliation -s $L -e $L -y
```

Airflow stores time in UTC, and midnight in Jakarta is 17:00 UTC on the day before. The command converts the date for you. In the Airflow page, the run for 10 November is named `scheduled__2026-11-10T17:00:00+00:00`, after the moment it is due: midnight at the end of that day.

Running a date again is safe. It replaces the results of that date, and repairs the three days before and after it.

## Failures

### A file is missing

- **Symptom:** `load_wallet` or `load_bank` fails with `file for 2026-11-10 not found`. The later steps show `upstream_failed`.
- **Cause:** the file has not arrived, or its name is wrong. The expected names are `wallet_YYYY-MM-DD.csv` and `bank_YYYY-MM-DD.csv`.
- **Fix:** put the file in `data/incoming/` and run the date again. Do not create an empty file to get past the error. Every transaction of that day would be reported as missing.

### A file is damaged

- **Symptom:** a load step fails with `is empty, not even a header` or `has an unexpected format`.
- **Cause:** the file was cut off, or its columns were renamed, moved or removed.
- **Fix:** ask the sender for a correct file, replace it and run the date again. The rows loaded earlier are still in place. If the format has changed for good, update `COLUMNS` in `src/load.py` and the matching `sql/raw_*.sql` file.

### An amount or a time is invalid

- **Symptom:** `transform` fails with `invalid input syntax for type bigint` or `for type timestamp`. The message shows the bad value.
- **Cause:** the file contains text where a number or a time is expected.
- **Fix:** find the row in the raw table, ask the sender to correct the file, and run the date again. This example looks for amounts that are not whole numbers:

```bash
docker compose exec postgres psql -U recon -d reconciliation \
  -c "SELECT * FROM raw_bank WHERE amount !~ '^[0-9]+$'"
```

### A quality check failed

- **Symptom:** `quality_check` fails with `failed checks:` and the name of the check. The summary is not updated.

| Check | Likely cause | Fix |
|---|---|---|
| `empty_id` | A row in the file has no transaction, user or bank ID | Ask for a corrected file |
| `duplicate_in_result` | The same transaction was sent again in a file of another day | Remove it from the wrong file |
| `wallet_not_in_result` | `transform` or `reconcile` did not run for that date | Run the whole date again |
| `invalid_status` | `sql/reconcile.sql` was changed without updating the list in `sql/quality_check.sql` | Update the list |

- **Then:** run the date again.

### The database cannot be reached

- **Symptom:** steps fail with a connection error. There may be no alert, because alerts are stored in the same database.
- **Cause:** PostgreSQL is stopped or still starting.
- **Fix:** check the status and start it. Then run the failed dates again.

```bash
docker compose ps
docker compose up -d --wait
docker compose logs --tail 50 postgres
```

## Nothing failed, but something looks wrong

### Many transactions are `MISSING_IN_BANK`

- **Cause:** for the last three days this can be normal, because late bank records may still arrive. For older dates, the bank file was probably incomplete.
- **Fix:** compare the number of rows per file. If one day is much smaller than the others, ask for a complete file and run that date again.

```bash
wc -l data/incoming/bank_*.csv
```

### Transactions stay `PENDING`

- **Cause:** the next day has not been processed yet. `PENDING` is resolved by the next run.
- **Fix:** check whether the run of the next day failed, and fix that run first.

### The DAG does not appear, or does not start

- **Not in the list:** wait 30 seconds, then look for errors with `docker compose exec airflow-scheduler airflow dags list-import-errors`.
- **In the list but not running:** it may be paused. Turn it on with `docker compose exec airflow-scheduler airflow dags unpause reconciliation -y`.
- **No runs after 3 December 2026:** this is expected. The DAG has an `end_date` because the simulated files end there.

### The Triggerer is shown as unhealthy

- **Cause:** this project does not start the triggerer, because no task needs it.
- **Fix:** none needed.

### A new password in `.env` does not work

- **Cause:** database passwords are only read when the database is created for the first time.
- **Fix:** restore the old password in `.env`. If the stored data may be lost, delete everything with `docker compose down -v` and start again.
