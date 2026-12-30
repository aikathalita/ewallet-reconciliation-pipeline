-- Bank rows exactly as they appear in the CSV file.
-- Every CSV column is TEXT, so a strange value is stored instead of rejected.
CREATE TABLE IF NOT EXISTS raw_bank (
    file_date DATE NOT NULL,  -- date in the file name
    bank_ref  TEXT,
    trx_id    TEXT,
    amount    TEXT,
    booked_at TEXT
);
