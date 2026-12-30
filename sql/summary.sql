-- Daily summary: number of transactions and total amount for each status.
-- Refreshes the same days as reconcile.sql, because their statuses may have changed.

CREATE TABLE IF NOT EXISTS daily_summary (
    trx_date     DATE NOT NULL,
    status       TEXT NOT NULL,
    trx_count    INTEGER NOT NULL,
    total_amount BIGINT NOT NULL,  -- wallet amount, or bank amount if not in wallet
    PRIMARY KEY (trx_date, status)
);

DELETE FROM daily_summary
WHERE trx_date BETWEEN %(run_date)s::DATE - %(match_days)s AND %(run_date)s::DATE + %(match_days)s;

INSERT INTO daily_summary (trx_date, status, trx_count, total_amount)
SELECT trx_date, status, COUNT(*), SUM(COALESCE(wallet_amount, bank_amount))
FROM recon_result
WHERE trx_date BETWEEN %(run_date)s::DATE - %(match_days)s AND %(run_date)s::DATE + %(match_days)s
GROUP BY trx_date, status;

-- Shown in the terminal.
SELECT trx_date, status, trx_count, total_amount
FROM daily_summary
WHERE trx_date BETWEEN %(run_date)s::DATE - %(match_days)s AND %(run_date)s::DATE + %(match_days)s
ORDER BY trx_date, status;
