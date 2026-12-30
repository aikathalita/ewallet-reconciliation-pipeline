-- Wallet rows exactly as they appear in the CSV file.
-- Every CSV column is TEXT, so a strange value is stored instead of rejected.
CREATE TABLE IF NOT EXISTS raw_wallet (
    file_date   DATE NOT NULL,  -- date in the file name
    trx_id      TEXT,
    user_id     TEXT,
    merchant_id TEXT,
    type        TEXT,
    amount      TEXT,
    trx_at      TEXT
);
