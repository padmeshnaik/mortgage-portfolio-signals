"""Integration tests can only use the isolated Compose test database."""

import os

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text

from risklens.storage.connection import database
from risklens.storage.publish import seed_demo


@pytest.fixture(scope="session")
def postgres() -> None:
    if (
        os.getenv("RISKLENS_DB_HOST") != "db-test"
        or os.getenv("RISKLENS_DB_NAME") != "risklens_test"
    ):
        pytest.skip("Use docker compose --profile test run --rm test")
    with database("migrator").connect() as conn:
        if conn.scalar(text("select current_database()")) != "risklens_test":
            pytest.fail("Wrong test database")
    command.upgrade(Config("alembic.ini"), "head")
    seed_demo(42)
