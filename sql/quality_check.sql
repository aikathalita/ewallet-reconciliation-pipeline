-- Quality checks on the days that reconcile.sql has just written.
-- Each row is one check. failed_rows must be 0, otherwise src/run_sql.py stops the pipeline.

-- 1. No empty IDs.
SELECT 'empty_id' AS check_name, COUNT(*) AS failed_rows
FROM (
    SELECT trx_id, user_id AS other_id, file_date FROM clean_wallet
    UNION ALL
    SELECT trx_id, bank_ref, file_date FROM clean_bank
) AS ids
WHERE file_date BETWEEN %(run_date)s::DATE - %(match_days)s AND %(run_date)s::DATE + %(match_days)s
  AND (COALESCE(TRIM(trx_id), '') = '' OR COALESCE(TRIM(other_id), '') = '')

UNION ALL

-- 2. No transaction appears twice in the result. One exception: a bank record that came
--    after the matching window is reported on its own date, as MISSING_IN_WALLET.
SELECT 'duplicate_in_result', COUNT(*)
FROM (
    SELECT trx_id
    FROM recon_result
    WHERE trx_date BETWEEN %(run_date)s::DATE - %(match_days)s AND %(run_date)s::DATE + %(match_days)s
    GROUP BY trx_id
    HAVING COUNT(*) > COUNT(DISTINCT trx_date)
        OR (COUNT(*) > 1 AND MAX(trx_date) - MIN(trx_date) <= %(match_days)s)
) AS repeated

UNION ALL

-- 3. Every transaction in the wallet file is in the result.
SELECT 'wallet_not_in_result', COUNT(*)
FROM raw_wallet
WHERE file_date BETWEEN %(run_date)s::DATE - %(match_days)s AND %(run_date)s::DATE + %(match_days)s
  AND NOT EXISTS (
      SELECT 1 FROM recon_result
      WHERE recon_result.trx_id = raw_wallet.trx_id
        AND recon_result.trx_date = raw_wallet.file_date
  )

UNION ALL

-- 4. Every status is one of the known statuses.
SELECT 'invalid_status', COUNT(*)
FROM recon_result
WHERE trx_date BETWEEN %(run_date)s::DATE - %(match_days)s AND %(run_date)s::DATE + %(match_days)s
  AND (status IS NULL OR status NOT IN (
      'MATCHED', 'AMOUNT_MISMATCH', 'MISSING_IN_BANK', 'MISSING_IN_WALLET', 'PENDING', 'MATCHED_LATE'
  ));
