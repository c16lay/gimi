"""Shared test setup: every test gets an empty database.

By default that is SQLite in memory. To run the same tests on Postgres:

    GIMI_TEST_DATABASE_URL=postgresql+psycopg://user:pw@host:5432/gimi_test uv run pytest

Use a throwaway database: the tables are dropped before every test.
"""

import os

os.environ["GIMI_DATABASE_URL"] = os.environ.get("GIMI_TEST_DATABASE_URL", "sqlite://")
os.environ["GIMI_ALLOW_FETCH"] = "false"

import pytest
from fastapi.testclient import TestClient

from gimi import api, db


@pytest.fixture(autouse=True)
def clean_state():
    db.metadata.drop_all(db.get_engine())
    db.init_db()
    api.key_limiter.reset()
    api.ip_limiter.reset()
    yield


@pytest.fixture
def client():
    return TestClient(api.app)


@pytest.fixture
def user():
    record, secret = db.create_key("test user")
    return {"record": record, "headers": {"Authorization": f"Bearer {secret}"}}


@pytest.fixture
def admin():
    record, secret = db.create_key("test admin", role="admin")
    return {"record": record, "headers": {"Authorization": f"Bearer {secret}"}}
