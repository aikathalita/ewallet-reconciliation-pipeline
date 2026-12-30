"""Compare planted errors (the answer key) with the errors the pipeline detected.

Usage: python src/evaluate.py
Run it after all days are processed. This is the only script that reads the answer key.
"""

import csv
import sys
from collections import defaultdict

from db import PROJECT_DIR, connect

ANSWER_KEY = PROJECT_DIR / "data" / "answer_key" / "answer_key.csv"


def read_planted(path):
    planted = defaultdict(set)
    with path.open(encoding="utf-8") as file:
        for row in csv.DictReader(file):
            planted[row["error_type"]].add(row["trx_id"])
    return planted


def read_detected():
    """Group everything the pipeline flagged by error type."""
    detected = defaultdict(set)
    with connect() as conn:
        rows = conn.execute("""
            SELECT trx_id, status, booked_at::DATE - trx_date AS days_late
            FROM recon_result
            WHERE status <> 'MATCHED'
        """)
        for trx_id, status, days_late in rows:
            if status == "MATCHED_LATE":  # the answer key separates these two cases
                status = "LATE" if days_late == 1 else "LATE_MULTI_DAY"
            detected[status].add(trx_id)
        for (trx_id,) in conn.execute("SELECT trx_id FROM duplicate_rows"):
            detected["DUPLICATE"].add(trx_id)
    return detected


def evaluate(answer_key=ANSWER_KEY):
    """Return one row per error type: planted, found, missed, false_alarm."""
    planted, detected = read_planted(answer_key), read_detected()
    return [
        {
            "error_type": error,
            "planted": len(planted[error]),
            "found": len(planted[error] & detected[error]),
            "missed": len(planted[error] - detected[error]),
            "false_alarm": len(detected[error] - planted[error]),
        }
        for error in sorted(planted.keys() | detected.keys())
    ]


def main():
    if not ANSWER_KEY.exists():
        sys.exit(f"ERROR: answer key not found: {ANSWER_KEY}. Run src/generate_data.py first.")
    rows = evaluate()
    print(f"{'error type':<20}{'planted':>9}{'found':>9}{'missed':>9}{'false alarm':>13}")
    for row in rows:
        print(f"{row['error_type']:<20}{row['planted']:>9}{row['found']:>9}{row['missed']:>9}{row['false_alarm']:>13}")
    if any(row["missed"] or row["false_alarm"] for row in rows):
        sys.exit("RESULT: some errors were missed or wrongly flagged")
    print("RESULT: every planted error was found, with no false alarms")


if __name__ == "__main__":
    main()
