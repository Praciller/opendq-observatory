"""Choose the database that destructive test fixtures may reset.

The fixtures run ``DROP SCHEMA public CASCADE``, so the target is checked here, before any
connection is opened. Error messages never repeat the URL, which can hold a password.
"""

from __future__ import annotations

from collections.abc import Mapping

import psycopg
from psycopg.conninfo import conninfo_to_dict

TEST_DATABASE_VARIABLE = "OPENDQ_TEST_DATABASE_URL"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
# libpq reads these itself, and they can redirect a URL that looks local.
REDIRECTING_VARIABLES = ("PGHOSTADDR", "PGSERVICE")


def _target(url: str, environment: Mapping[str, str]) -> tuple[str, str, str]:
    """Return host, port and database as libpq reads them, query parameters included."""
    parameters = conninfo_to_dict(url)
    host = str(parameters.get("host") or "").lower()
    port = str(parameters.get("port") or environment.get("PGPORT") or "5432")
    return host, port, str(parameters.get("dbname") or "")


def guarded_test_database_url(environment: Mapping[str, str]) -> str:
    """Return the test database URL, or refuse with ``ValueError``."""
    url = environment.get(TEST_DATABASE_VARIABLE, "").strip()
    if not url:
        raise ValueError(
            f"{TEST_DATABASE_VARIABLE} is required for database tests, which erase their target; "
            "DATABASE_URL is never used"
        )
    for variable in REDIRECTING_VARIABLES:
        if environment.get(variable):
            raise ValueError(f"unset {variable}: it can redirect {TEST_DATABASE_VARIABLE}")
    try:
        parameters = conninfo_to_dict(url)
        host, port, database = _target(url, environment)
    except psycopg.Error:
        raise ValueError(f"{TEST_DATABASE_VARIABLE} is not a valid PostgreSQL URL") from None
    if host not in LOCAL_HOSTS or parameters.get("hostaddr") or parameters.get("service"):
        raise ValueError(f"{TEST_DATABASE_VARIABLE} must name localhost, 127.0.0.1 or ::1")
    if "test" not in database.lower().replace("-", "_").split("_"):
        raise ValueError(f"{TEST_DATABASE_VARIABLE} must name a test database, such as opendq_test")
    application_url = environment.get("DATABASE_URL", "").strip()
    if application_url:
        try:
            application = _target(application_url, environment)
        except psycopg.Error:
            application = None
        # The local names are one machine, so a different spelling is still the same target.
        if (
            application is not None
            and application[0] in LOCAL_HOSTS | {""}
            and application[1:] == (port, database)
        ):
            raise ValueError(
                f"{TEST_DATABASE_VARIABLE} must not be the same database as DATABASE_URL"
            )
    return url
