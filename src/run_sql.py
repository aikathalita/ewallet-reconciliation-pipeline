"""Run one SQL step of the pipeline for one date.

Usage: python src/run_sql.py transform 2026-11-01
"""

import argparse
import sys
from datetime import date

import psycopg

from config import MATCH_WINDOW_DAYS
from db import SQL_DIR, connect

STEPS = ["transform", "reconcile", "summary"]


def run_step(step, run_date):
    """Run sql/<step>.sql in one transaction. Returns its SELECT results as dicts."""
    sql = (SQL_DIR / f"{step}.sql").read_text()
    results = []
    with connect() as conn:
        # ClientCursor fills in parameters itself, so one file may hold many statements.
        cur = psycopg.ClientCursor(conn, row_factory=psycopg.rows.dict_row)
        cur.execute(sql, {"run_date": run_date, "match_days": MATCH_WINDOW_DAYS})
        while True:
            if cur.description:
                results += cur.fetchall()
            if not cur.nextset():
                return results


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("step", choices=STEPS)
    parser.add_argument("run_date", type=date.fromisoformat, help="YYYY-MM-DD")
    args = parser.parse_args()
    try:
        results = run_step(args.step, args.run_date)
    except psycopg.Error as error:
        sys.exit(f"ERROR: {args.step} failed for {args.run_date}: {error}")
    print(f"{args.step} {args.run_date}: done")
    for row in results:
        print("  " + "  ".join(f"{name}={value}" for name, value in row.items()))


if __name__ == "__main__":
    main()
