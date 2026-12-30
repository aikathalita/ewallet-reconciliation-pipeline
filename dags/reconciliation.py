"""Daily wallet and bank reconciliation.

This file only sets the order and the schedule. The work is done by the code in src/ and sql/.
"""

from datetime import timedelta

import pendulum
from airflow.sdk import CronDataIntervalTimetable, dag, task

from alert import record_alert
from load import load_file
from run_sql import run_step

TIMEZONE = "Asia/Jakarta"


def local_date(logical_date):
    """The day to process. Airflow keeps time in UTC, our files use Jakarta dates."""
    return logical_date.in_timezone(TIMEZONE).date()


def alert_on_failure(context):
    """Airflow calls this when a task has failed and has no retries left."""
    record_alert(
        local_date(context["logical_date"]),
        context["task_instance"].task_id,
        str(context["exception"]),
    )


@task
def load(source, logical_date=None):
    print(f"{load_file(source, local_date(logical_date))} rows loaded")


@task
def run_sql(step, logical_date=None):
    for row in run_step(step, local_date(logical_date)):
        print(row)


@dag(
    # Runs at midnight in Jakarta and processes the day that has just ended.
    schedule=CronDataIntervalTimetable("0 0 * * *", timezone=TIMEZONE),
    # The simulated files cover these dates only.
    start_date=pendulum.datetime(2026, 11, 1, tz=TIMEZONE),
    end_date=pendulum.datetime(2026, 12, 3, tz=TIMEZONE),
    catchup=True,  # also run the past dates, oldest first
    max_active_runs=1,
    default_args={
        "retries": 2,
        "retry_delay": timedelta(minutes=1),
        "on_failure_callback": alert_on_failure,
    },
)
def reconciliation():
    load_wallet = load.override(task_id="load_wallet")("wallet")
    load_bank = load.override(task_id="load_bank")("bank")
    transform = run_sql.override(task_id="transform")("transform")
    reconcile = run_sql.override(task_id="reconcile")("reconcile")
    quality_check = run_sql.override(task_id="quality_check")("quality_check")
    summary = run_sql.override(task_id="summary")("summary")

    [load_wallet, load_bank] >> transform >> reconcile >> quality_check >> summary


reconciliation()
