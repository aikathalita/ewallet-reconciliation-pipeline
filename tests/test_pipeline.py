"""End-to-end tests: small CSV files in, reconciliation results out."""

from datetime import date, timedelta

import pytest

from config import MATCH_WINDOW_DAYS
from db import connect
from evaluate import evaluate
from generate_data import generate
from load import LoadError, load_file
from run_sql import QualityError, run_step

DAY_1 = date(2026, 1, 1)


def day(number):
    return DAY_1 + timedelta(days=number - 1)


def query(sql):
    with connect() as conn:
        return conn.execute(sql).fetchall()


def write_files(folder, run_date, wallet=(), bank=()):
    """Write both CSV files. wallet: (trx_id, amount, time). bank: (trx_id, amount)."""
    lines = ["trx_id,user_id,merchant_id,type,amount,trx_at"]
    lines += [f"{trx_id},U1,,TRANSFER,{amount},{run_date} {time}" for trx_id, amount, time in wallet]
    (folder / f"wallet_{run_date}.csv").write_text("\n".join(lines) + "\n")
    lines = ["bank_ref,trx_id,amount,booked_at"]
    lines += [f"B{n},{trx_id},{amount},{run_date} 23:59:0{n}" for n, (trx_id, amount) in enumerate(bank)]
    (folder / f"bank_{run_date}.csv").write_text("\n".join(lines) + "\n")


def run_pipeline(folder, run_date):
    load_file("wallet", run_date, folder)
    load_file("bank", run_date, folder)
    for step in ("transform", "reconcile", "quality_check", "summary"):
        run_step(step, run_date)


def statuses():
    return dict(query("SELECT trx_id, status FROM recon_result"))


def test_missing_file_stops_and_keeps_old_rows(tmp_path):
    write_files(tmp_path, day(1), wallet=[("T1", 1000, "10:00:00")])
    load_file("wallet", day(1), tmp_path)
    (tmp_path / f"wallet_{day(1)}.csv").unlink()

    with pytest.raises(LoadError, match="wallet file for 2026-01-01 not found"):
        load_file("wallet", day(1), tmp_path)
    assert query("SELECT COUNT(*) FROM raw_wallet") == [(1,)]


def test_duplicates_are_recorded_and_counted_once(tmp_path):
    write_files(
        tmp_path, day(1),
        wallet=[("T1", 1000, "10:00:00"), ("T1", 1000, "10:00:00"), ("T2", 500, "11:00:00")],
        bank=[("T1", 1000), ("T2", 500), ("T2", 500)],
    )
    run_pipeline(tmp_path, day(1))

    assert query("SELECT source, trx_id FROM duplicate_rows ORDER BY source") == [("bank", "T2"), ("wallet", "T1")]
    assert query("SELECT status, trx_count, total_amount FROM daily_summary") == [("MATCHED", 2, 1500)]


def test_same_day_statuses(tmp_path):
    write_files(
        tmp_path, day(1),
        wallet=[("SAME", 1000, "10:00:00"), ("DIFFERENT", 1000, "10:00:00"), ("ONLY_WALLET", 1000, "10:00:00")],
        bank=[("SAME", 1000), ("DIFFERENT", 900), ("ONLY_BANK", 1000)],
    )
    run_pipeline(tmp_path, day(1))

    assert statuses() == {
        "SAME": "MATCHED",
        "DIFFERENT": "AMOUNT_MISMATCH",
        "ONLY_WALLET": "MISSING_IN_BANK",
        "ONLY_BANK": "MISSING_IN_WALLET",
    }


def test_missing_near_midnight_is_pending_then_missing_in_bank(tmp_path):
    """The small simulated data set does not contain this case."""
    write_files(tmp_path, day(1), wallet=[("T1", 1000, "23:50:00")])
    write_files(tmp_path, day(2))

    run_pipeline(tmp_path, day(1))
    assert statuses() == {"T1": "PENDING"}
    assert query("SELECT status, trx_count FROM daily_summary") == [("PENDING", 1)]

    run_pipeline(tmp_path, day(2))
    assert statuses() == {"T1": "MISSING_IN_BANK"}
    assert query("SELECT status, trx_count FROM daily_summary") == [("MISSING_IN_BANK", 1)]


def test_late_bank_record_is_matched_only_inside_the_window(tmp_path):
    last_day = 1 + MATCH_WINDOW_DAYS
    wallet = [("LAST_DAY", 1000, "10:00:00"), ("LAST_DAY_DIFFERENT", 1000, "10:00:00"), ("TOO_LATE", 1000, "10:00:00")]
    for number in range(1, last_day + 2):
        write_files(tmp_path, day(number), wallet=wallet if number == 1 else ())
    write_files(tmp_path, day(last_day), bank=[("LAST_DAY", 1000), ("LAST_DAY_DIFFERENT", 900)])
    write_files(tmp_path, day(last_day + 1), bank=[("TOO_LATE", 1000)])

    for number in range(1, last_day + 2):
        run_pipeline(tmp_path, day(number))

    assert sorted(query("SELECT trx_id, trx_date, status FROM recon_result")) == [
        ("LAST_DAY", day(1), "MATCHED_LATE"),
        ("LAST_DAY_DIFFERENT", day(1), "AMOUNT_MISMATCH"),
        ("TOO_LATE", day(1), "MISSING_IN_BANK"),
        ("TOO_LATE", day(last_day + 1), "MISSING_IN_WALLET"),
    ]


def test_quality_check_stops_the_pipeline(tmp_path):
    write_files(tmp_path, day(1), wallet=[("T1", 1000, "10:00:00")], bank=[("T1", 1000)])
    damages = {
        "empty_id": "UPDATE clean_bank SET trx_id = ' '",
        "duplicate_in_result": "INSERT INTO recon_result SELECT * FROM recon_result",
        "wallet_not_in_result": "DELETE FROM recon_result",
        "invalid_status": "UPDATE recon_result SET status = 'UNKNOWN'",
    }
    for check_name, damage in damages.items():
        run_pipeline(tmp_path, day(1))  # a rerun repairs the previous damage
        with connect() as conn:
            conn.execute(damage)
        with pytest.raises(QualityError, match=check_name):
            run_step("quality_check", day(1))


def test_simulated_data_is_fully_detected_and_reruns_change_nothing(tmp_path):
    generate(DAY_1, days=2, trx_per_day=100, seed=1, data_dir=tmp_path)
    incoming = tmp_path / "incoming"
    all_days = [day(number) for number in range(1, 3 + MATCH_WINDOW_DAYS)]
    for run_date in all_days:
        run_pipeline(incoming, run_date)

    report = evaluate(tmp_path / "answer_key" / "answer_key.csv")
    assert sum(row["planted"] for row in report) == 12
    assert all(row["missed"] == 0 and row["false_alarm"] == 0 for row in report)

    tables = ("raw_wallet", "raw_bank", "duplicate_rows", "recon_result", "daily_summary")
    before = [sorted(map(str, query(f"SELECT * FROM {table}"))) for table in tables]
    for run_date in (all_days[0], all_days[2], all_days[1]):  # rerun old dates, out of order
        run_pipeline(incoming, run_date)
    assert [sorted(map(str, query(f"SELECT * FROM {table}"))) for table in tables] == before


def test_day_processed_after_later_days_repairs_their_results(tmp_path):
    """Day 1 failed at first, days 2 and 3 went on, then day 1 is run again."""
    write_files(tmp_path, day(1), wallet=[("LATE", 1000, "23:50:00"), ("LATER", 1000, "10:00:00")])
    write_files(tmp_path, day(2), bank=[("LATE", 1000)])
    write_files(tmp_path, day(3), bank=[("LATER", 1000)])

    for number in (2, 3, 1):
        run_pipeline(tmp_path, day(number))

    assert sorted(query("SELECT trx_id, trx_date, status FROM recon_result")) == [
        ("LATE", day(1), "MATCHED_LATE"),
        ("LATER", day(1), "MATCHED_LATE"),
    ]
    assert query("SELECT trx_date, status, trx_count FROM daily_summary") == [(day(1), "MATCHED_LATE", 2)]
