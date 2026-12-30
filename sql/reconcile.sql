-- Compare wallet and bank records, and give every transaction a status.
-- Processes the run date and checks the day before again, because a transaction
-- close to midnight can arrive in the bank file one day later.

CREATE TABLE IF NOT EXISTS recon_result (
    trx_date      DATE NOT NULL,  -- wallet file date, or bank file date if not in wallet
    trx_id        TEXT,
    user_id       TEXT,
    type          TEXT,
    wallet_amount BIGINT,
    bank_amount   BIGINT,
    trx_at        TIMESTAMP,
    booked_at     TIMESTAMP,
    status        TEXT
);

-- Remove the results of both days, then build them again.
DELETE FROM recon_result
WHERE trx_date BETWEEN %(run_date)s::DATE - 1 AND %(run_date)s::DATE;

WITH wallet AS (
    -- One day further back, to recognise bank rows that belong to that day.
    SELECT * FROM clean_wallet
    WHERE file_date BETWEEN %(run_date)s::DATE - 2 AND %(run_date)s::DATE
),
bank AS (
    -- One day ahead, so rerunning an old date still finds its late transactions.
    SELECT * FROM clean_bank
    WHERE file_date BETWEEN %(run_date)s::DATE - 2 AND %(run_date)s::DATE + 1
),
paired AS (
    SELECT
        COALESCE(wallet.file_date, bank.file_date) AS trx_date,
        COALESCE(wallet.trx_id, bank.trx_id)       AS trx_id,
        wallet.user_id,
        wallet.type,
        wallet.amount    AS wallet_amount,
        bank.amount      AS bank_amount,
        wallet.trx_at,
        bank.booked_at,
        wallet.file_date AS wallet_date,
        bank.file_date   AS bank_date
    FROM wallet
    FULL OUTER JOIN bank
        ON  bank.trx_id = wallet.trx_id
        AND bank.file_date BETWEEN wallet.file_date AND wallet.file_date + 1
)
INSERT INTO recon_result
    (trx_date, trx_id, user_id, type, wallet_amount, bank_amount, trx_at, booked_at, status)
SELECT
    trx_date, trx_id, user_id, type, wallet_amount, bank_amount, trx_at, booked_at,
    -- The first rule that is true decides the status.
    CASE
        WHEN wallet_date IS NULL THEN 'MISSING_IN_WALLET'
        WHEN bank_date IS NULL
             AND trx_at::TIME >= TIME '23:30'   -- close to midnight
             AND wallet_date = %(run_date)s     -- next bank file not checked yet
             AND NOT EXISTS (SELECT 1 FROM bank WHERE bank.file_date = %(run_date)s::DATE + 1)
             THEN 'PENDING'
        WHEN bank_date IS NULL THEN 'MISSING_IN_BANK'
        WHEN wallet_amount IS DISTINCT FROM bank_amount THEN 'AMOUNT_MISMATCH'
        WHEN bank_date > wallet_date THEN 'MATCHED_LATE'
        ELSE 'MATCHED'
    END
FROM paired
WHERE trx_date BETWEEN %(run_date)s::DATE - 1 AND %(run_date)s::DATE;

-- Shown in the terminal.
SELECT trx_date, status, COUNT(*) AS transactions
FROM recon_result
WHERE trx_date BETWEEN %(run_date)s::DATE - 1 AND %(run_date)s::DATE
GROUP BY trx_date, status
ORDER BY trx_date, status;
