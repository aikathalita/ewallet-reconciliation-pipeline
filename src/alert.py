"""Record pipeline failures in the pipeline_alerts table."""

from db import SQL_DIR, connect


def record_alert(run_date, task, message):
    with connect() as conn:
        conn.execute((SQL_DIR / "pipeline_alerts.sql").read_text())
        conn.execute(
            "INSERT INTO pipeline_alerts (run_date, task, message) VALUES (%s, %s, %s)",
            [run_date, task, message],
        )
