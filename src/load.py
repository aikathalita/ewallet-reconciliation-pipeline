"""Load one daily CSV file into its raw table.

Usage: python src/load.py wallet 2026-11-01
       python src/load.py bank 2026-11-01
"""

import argparse
import sys
from datetime import date

import psycopg

from db import PROJECT_DIR, SQL_DIR, connect

INCOMING_DIR = PROJECT_DIR / "data" / "incoming"

COLUMNS = {
    "wallet": "trx_id, user_id, merchant_id, type, amount, trx_at",
    "bank": "bank_ref, trx_id, amount, booked_at",
}


class LoadError(Exception):
    """The file cannot be loaded. The raw table is left unchanged."""


def load_file(source, file_date, incoming_dir=INCOMING_DIR):
    """Replace the raw rows of one source and date. Returns the number of rows."""
    path = incoming_dir / f"{source}_{file_date}.csv"
    if not path.exists():
        raise LoadError(f"{source} file for {file_date} not found: {path}")
    if path.stat().st_size == 0:
        raise LoadError(f"{source} file for {file_date} is empty, not even a header: {path}")

    table = f"raw_{source}"
    columns = COLUMNS[source]

    # One transaction: if anything fails, the old rows are kept.
    with connect() as conn, conn.cursor() as cur:
        cur.execute((SQL_DIR / f"{table}.sql").read_text())
        cur.execute(f"CREATE TEMP TABLE staging (LIKE {table}) ON COMMIT DROP")
        cur.execute("ALTER TABLE staging DROP COLUMN file_date")
        try:
            # HEADER MATCH: fail if column names or their order are not as expected.
            with cur.copy(f"COPY staging ({columns}) FROM STDIN (FORMAT CSV, HEADER MATCH)") as copy:
                with path.open("rb") as file:
                    while block := file.read(65_536):
                        copy.write(block)
        except psycopg.DataError as error:
            raise LoadError(f"{path} has an unexpected format: {error}") from error

        cur.execute(f"DELETE FROM {table} WHERE file_date = %s", [file_date])
        cur.execute(
            f"INSERT INTO {table} (file_date, {columns}) SELECT %s, {columns} FROM staging",
            [file_date],
        )
        return cur.rowcount


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("source", choices=COLUMNS)
    parser.add_argument("file_date", type=date.fromisoformat, help="YYYY-MM-DD")
    args = parser.parse_args()
    try:
        rows = load_file(args.source, args.file_date)
    except LoadError as error:
        sys.exit(f"ERROR: {error}")
    print(f"raw_{args.source} {args.file_date}: {rows} rows loaded")


if __name__ == "__main__":
    main()
