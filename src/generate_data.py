"""Generate simulated e-wallet and bank files with planted errors.

Output:
  data/incoming/wallet_YYYY-MM-DD.csv   what the e-wallet recorded that day
  data/incoming/bank_YYYY-MM-DD.csv     what the bank booked that day
  data/answer_key/answer_key.csv        planted errors, for evaluation only

A few extra days are written after the last day. Their wallet files have only a
header, and their bank files have only late transactions from earlier days.
All timestamps are local time in Asia/Jakarta.
"""

import argparse
import csv
import random
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from pathlib import Path

from config import MATCH_WINDOW_DAYS

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

WALLET_COLUMNS = ["trx_id", "user_id", "merchant_id", "type", "amount", "trx_at"]
BANK_COLUMNS = ["bank_ref", "trx_id", "amount", "booked_at"]
KEY_COLUMNS = ["trx_date", "trx_id", "error_type", "detail"]

TRX_TYPES = ["PAYMENT", "TRANSFER", "TOPUP", "CASHOUT"]
# Amounts are rounded to a realistic step for each type (in rupiah).
AMOUNT_STEP = {"PAYMENT": 500, "TRANSFER": 1_000, "TOPUP": 10_000, "CASHOUT": 50_000}

# LATE: just before midnight, booked the next day. LATE_MULTI_DAY: booked 2 or more days later.
ERROR_TYPES = [
    "MISSING_IN_BANK", "MISSING_IN_WALLET", "AMOUNT_MISMATCH", "DUPLICATE", "LATE", "LATE_MULTI_DAY",
]
ERROR_RATE = 0.01  # share of daily transactions, for each error type

# Relative traffic for hour 0..23: quiet at night, busy at lunch and evening.
HOUR_WEIGHTS = [1, 1, 1, 1, 1, 2, 4, 6, 7, 7, 8, 10, 11, 9, 7, 7, 8, 10, 11, 11, 9, 7, 4, 2]


def make_users(rng, count):
    """Give every user their own spending level, activity and favourite types."""
    return [
        {
            "user_id": f"U{number:05d}",
            "typical_amount": rng.lognormvariate(11, 0.8),  # median about Rp60,000
            "activity": rng.lognormvariate(0, 0.5),
            "type_weights": [rng.uniform(3, 10), rng.uniform(1, 5), rng.uniform(1, 4), rng.uniform(0, 2)],
        }
        for number in range(1, count + 1)
    ]


def make_transactions(rng, day, count, users, merchants):
    """Create one day of transactions. At most one planted error per transaction."""
    errors_per_type = round(count * ERROR_RATE)
    planted = [error for error in ERROR_TYPES for _ in range(errors_per_type)]
    planted += [None] * (count - len(planted))

    transactions = []
    for user, error in zip(rng.choices(users, [u["activity"] for u in users], k=count), planted):
        trx_type = rng.choices(TRX_TYPES, user["type_weights"])[0]
        step = AMOUNT_STEP[trx_type]
        amount = max(1, round(user["typical_amount"] * rng.lognormvariate(0, 0.4) / step)) * step

        if error == "LATE":  # only happens shortly before midnight
            clock = time(23, rng.randint(30, 59), rng.randint(0, 59))
        else:
            hour = rng.choices(range(24), HOUR_WEIGHTS)[0]
            clock = time(hour, rng.randint(0, 59), rng.randint(0, 59))

        transactions.append({
            "user_id": user["user_id"],
            "merchant_id": rng.choice(merchants) if trx_type == "PAYMENT" else "",
            "type": trx_type,
            "amount": amount,
            "trx_at": datetime.combine(day, clock),
            "error": error,
        })

    # IDs follow time order, so an ID never hints at which rows have errors.
    transactions.sort(key=lambda trx: trx["trx_at"])
    for number, trx in enumerate(transactions, start=1):
        trx["trx_id"] = f"TRX-{day:%Y%m%d}-{number:05d}"
    return transactions


def split_records(rng, day, transactions):
    """Turn true transactions into wallet rows, bank rows and answer key rows."""
    end_of_day = datetime.combine(day, time(23, 59, 59))
    midnight = datetime.combine(day, time())
    long_delays = range(2, MATCH_WINDOW_DAYS + 1)
    wallet, bank, key = [], [], []
    duplicate_count = long_delay_count = 0

    for trx in transactions:
        error = trx["error"]
        detail = ""
        wallet_row = {column: trx[column] for column in WALLET_COLUMNS}
        # Normal bookings stay on the same day; only late ones cross midnight.
        booked_at = min(trx["trx_at"] + timedelta(seconds=rng.randint(1, 120)), end_of_day)
        bank_row = {"trx_id": trx["trx_id"], "amount": trx["amount"], "booked_at": booked_at}

        if error == "AMOUNT_MISMATCH":
            difference = rng.choice([1_000, 2_500, 6_500])
            if trx["amount"] > 10_000 and rng.random() < 0.5:
                difference = -difference
            bank_row["amount"] += difference
            detail = f"wallet={trx['amount']} bank={bank_row['amount']}"
        elif error == "LATE":
            bank_row["booked_at"] = midnight + timedelta(days=1, seconds=rng.randint(1, 7_200))
            detail = f"booked_at={bank_row['booked_at']}"
        elif error == "LATE_MULTI_DAY":  # take turns: 2 days, 3 days, 2 days, ...
            delay = long_delays[long_delay_count % len(long_delays)]
            long_delay_count += 1
            bank_row["booked_at"] = midnight + timedelta(days=delay, seconds=rng.randint(1, 86_399))
            detail = f"booked_at={bank_row['booked_at']} days_late={delay}"

        if error != "MISSING_IN_WALLET":
            wallet.append(wallet_row)
        if error != "MISSING_IN_BANK":
            bank.append(bank_row)

        if error == "DUPLICATE":  # alternate between the two files
            duplicate_count += 1
            if duplicate_count % 2 == 1:
                wallet.append(dict(wallet_row))
                detail = "file=wallet"
            else:
                again = min(booked_at + timedelta(seconds=rng.randint(1, 60)), end_of_day)
                bank.append({**bank_row, "booked_at": again})
                detail = "file=bank"

        if error:
            key.append({"trx_date": day, "trx_id": trx["trx_id"], "error_type": error, "detail": detail})

    return wallet, bank, key


def write_csv(path, columns, rows):
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def write_day(incoming, day, wallet, bank):
    bank = sorted(bank, key=lambda row: row["booked_at"])
    for number, row in enumerate(bank, start=1):
        row["bank_ref"] = f"BNK-{day:%Y%m%d}-{number:05d}"
    write_csv(incoming / f"wallet_{day}.csv", WALLET_COLUMNS, wallet)
    write_csv(incoming / f"bank_{day}.csv", BANK_COLUMNS, bank)
    print(f"{day}  wallet: {len(wallet):>6} rows  bank: {len(bank):>6} rows")


def generate(start, days, trx_per_day, seed, data_dir=DATA_DIR):
    rng = random.Random(seed)
    users = make_users(rng, max(10, trx_per_day // 4))
    merchants = [f"M{number:04d}" for number in range(1, max(10, trx_per_day // 20) + 1)]

    incoming = data_dir / "incoming"
    answer_key = data_dir / "answer_key"
    incoming.mkdir(parents=True, exist_ok=True)
    answer_key.mkdir(parents=True, exist_ok=True)
    # Remove files from an earlier run so different sizes never get mixed.
    for pattern in ("wallet_*.csv", "bank_*.csv"):
        for old_file in incoming.glob(pattern):
            old_file.unlink()

    key = []
    bank_files = defaultdict(list)  # date -> rows; a row goes into the file of its booking date
    for offset in range(days):
        day = start + timedelta(days=offset)
        transactions = make_transactions(rng, day, trx_per_day, users, merchants)
        wallet, bank, day_key = split_records(rng, day, transactions)
        for row in bank:
            bank_files[row["booked_at"].date()].append(row)
        write_day(incoming, day, wallet, bank_files[day])
        key += day_key

    for offset in range(days, days + MATCH_WINDOW_DAYS):  # extra days for late transactions
        day = start + timedelta(days=offset)
        write_day(incoming, day, [], bank_files[day])
    write_csv(answer_key / "answer_key.csv", KEY_COLUMNS, key)
    print(f"answer key: {len(key)} planted errors")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--start", type=date.fromisoformat, default=date(2026, 11, 1))
    parser.add_argument("--days", type=int, default=3)
    parser.add_argument("--trx-per-day", type=int, default=200)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    generate(args.start, args.days, args.trx_per_day, args.seed)


if __name__ == "__main__":
    main()
