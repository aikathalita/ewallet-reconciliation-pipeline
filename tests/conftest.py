"""Shared test setup. Tests use their own database, so real results are never touched."""

import os

import pytest
from dotenv import load_dotenv

from db import PROJECT_DIR, connect

TEST_DB = "reconciliation_test"


@pytest.fixture(scope="session", autouse=True)
def test_database():
    """Create the test database, point connect() to it, and drop it at the end."""
    load_dotenv(PROJECT_DIR / ".env")
    main_db = os.environ["POSTGRES_DB"]

    def run_on_main_db(sql):
        os.environ["POSTGRES_DB"] = main_db
        conn = connect()
        conn.autocommit = True  # CREATE/DROP DATABASE cannot run inside a transaction
        conn.execute(sql)
        conn.close()

    run_on_main_db(f"DROP DATABASE IF EXISTS {TEST_DB}")
    run_on_main_db(f"CREATE DATABASE {TEST_DB}")
    os.environ["POSTGRES_DB"] = TEST_DB
    yield
    run_on_main_db(f"DROP DATABASE {TEST_DB}")


@pytest.fixture(autouse=True)
def empty_database(test_database):
    """Start every test without tables."""
    with connect() as conn:
        assert conn.info.dbname == TEST_DB
        conn.execute("DROP SCHEMA public CASCADE")
        conn.execute("CREATE SCHEMA public")
