-- One row for every task that still failed after all retries.
CREATE TABLE IF NOT EXISTS pipeline_alerts (
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    run_date   DATE,
    task       TEXT NOT NULL,
    message    TEXT NOT NULL
);
