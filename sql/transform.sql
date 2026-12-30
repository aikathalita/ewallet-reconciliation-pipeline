-- Clean one day of raw data: record duplicates, then keep one row per trx_id.
-- %(run_date)s is filled in by src/run_sql.py.

CREATE TABLE IF NOT EXISTS duplicate_rows (
    source      TEXT NOT NULL,     -- wallet or bank
    file_date   DATE NOT NULL,
    trx_id      TEXT,
    copy_number INTEGER NOT NULL,  -- 2 = second copy, 3 = third copy, ...
    bank_ref    TEXT,              -- bank rows only
    amount      TEXT,
    recorded_at TEXT               -- trx_at or booked_at
);

CREATE TABLE IF NOT EXISTS clean_wallet (
    file_date   DATE NOT NULL,
    trx_id      TEXT,
    user_id     TEXT,
    merchant_id TEXT,
    type        TEXT,
    amount      BIGINT,
    trx_at      TIMESTAMP          -- local time, Asia/Jakarta
);

CREATE TABLE IF NOT EXISTS clean_bank (
    file_date DATE NOT NULL,
    bank_ref  TEXT,
    trx_id    TEXT,
    amount    BIGINT,
    booked_at TIMESTAMP            -- local time, Asia/Jakarta
);

-- Remove results of an earlier run for this date, so a rerun never adds rows.
DELETE FROM duplicate_rows WHERE file_date = %(run_date)s;
DELETE FROM clean_wallet   WHERE file_date = %(run_date)s;
DELETE FROM clean_bank     WHERE file_date = %(run_date)s;

-- Number the rows that share a trx_id: 1, 2, 3, ... The earliest row gets 1.
CREATE TEMP TABLE numbered_wallet ON COMMIT DROP AS
SELECT *,
       ROW_NUMBER() OVER (PARTITION BY trx_id ORDER BY trx_at, amount) AS copy_number
FROM raw_wallet
WHERE file_date = %(run_date)s;

CREATE TEMP TABLE numbered_bank ON COMMIT DROP AS
SELECT *,
       ROW_NUMBER() OVER (PARTITION BY trx_id ORDER BY booked_at, bank_ref) AS copy_number
FROM raw_bank
WHERE file_date = %(run_date)s;

-- Copies 2 and up are duplicates.
INSERT INTO duplicate_rows (source, file_date, trx_id, copy_number, bank_ref, amount, recorded_at)
SELECT 'wallet', file_date, trx_id, copy_number, NULL, amount, trx_at
FROM numbered_wallet
WHERE copy_number > 1
UNION ALL
SELECT 'bank', file_date, trx_id, copy_number, bank_ref, amount, booked_at
FROM numbered_bank
WHERE copy_number > 1;

-- Copy 1 is kept. Text becomes numbers and timestamps; an invalid value stops the run.
INSERT INTO clean_wallet (file_date, trx_id, user_id, merchant_id, type, amount, trx_at)
SELECT file_date, trx_id, user_id, merchant_id, type, amount::BIGINT, trx_at::TIMESTAMP
FROM numbered_wallet
WHERE copy_number = 1;

INSERT INTO clean_bank (file_date, bank_ref, trx_id, amount, booked_at)
SELECT file_date, bank_ref, trx_id, amount::BIGINT, booked_at::TIMESTAMP
FROM numbered_bank
WHERE copy_number = 1;

-- Shown in the terminal: raw rows = clean rows + duplicates.
SELECT 'wallet' AS source,
       (SELECT COUNT(*) FROM numbered_wallet) AS raw_rows,
       (SELECT COUNT(*) FROM clean_wallet WHERE file_date = %(run_date)s) AS clean_rows,
       (SELECT COUNT(*) FROM duplicate_rows WHERE file_date = %(run_date)s AND source = 'wallet') AS duplicates
UNION ALL
SELECT 'bank',
       (SELECT COUNT(*) FROM numbered_bank),
       (SELECT COUNT(*) FROM clean_bank WHERE file_date = %(run_date)s),
       (SELECT COUNT(*) FROM duplicate_rows WHERE file_date = %(run_date)s AND source = 'bank');
