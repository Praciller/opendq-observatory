import os
from collections.abc import Iterator

import psycopg
import pytest
from opendq.storage.migrations import apply_migrations
from opendq.storage.repository import Repository

from database_guard import guarded_test_database_url


@pytest.fixture()
def safe_database_url() -> str:
    """The only database these fixtures may erase; refuses unsafe targets."""
    return guarded_test_database_url(os.environ)


@pytest.fixture()
def db_connection(safe_database_url: str) -> Iterator[psycopg.Connection[object]]:
    with psycopg.connect(safe_database_url) as connection:
        yield connection


@pytest.fixture()
def repository(db_connection: psycopg.Connection[object]) -> Repository:
    with db_connection.cursor() as cursor:
        cursor.execute("DROP SCHEMA public CASCADE")
        cursor.execute("CREATE SCHEMA public")
    db_connection.commit()
    apply_migrations(db_connection)
    return Repository(db_connection)
