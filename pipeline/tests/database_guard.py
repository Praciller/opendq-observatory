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


def _port_and_database(
    parameters: Mapping[str, object], environment: Mapping[str, str]
) -> tuple[str, str]:
    """Apply the libpq defaults: an unnamed database is the one named after the user."""
    port = parameters.get("port") or environment.get("PGPORT") or "5432"
    database = (
        parameters.get("dbname")
        or environment.get("PGDATABASE")
        or parameters.get("user")
        or environment.get("PGUSER")
        or ""
    )
    return str(port), str(database)


def _may_be_same_database(
    application_url: str, target: tuple[str, str], environment: Mapping[str, str]
) -> bool:
    """Compare port and database only.

    A socket directory, host name or address can all reach the same local server, so the host
    never proves that two URLs differ. A target that cannot be determined counts as the same.
    """
    try:
        parameters = conninfo_to_dict(application_url)
    except psycopg.Error:
        return False  # psycopg cannot connect to it either
    application = _port_and_database(parameters, environment)
    return bool(parameters.get("service")) or not application[1] or application == target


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
    except psycopg.Error:
        raise ValueError(f"{TEST_DATABASE_VARIABLE} is not a valid PostgreSQL URL") from None
    host = str(parameters.get("host") or "").lower()
    database = str(parameters.get("dbname") or "")
    if host not in LOCAL_HOSTS or parameters.get("hostaddr") or parameters.get("service"):
        raise ValueError(f"{TEST_DATABASE_VARIABLE} must name localhost, 127.0.0.1 or ::1")
    if "test" not in database.lower().replace("-", "_").split("_"):
        raise ValueError(f"{TEST_DATABASE_VARIABLE} must name a test database, such as opendq_test")
    application_url = environment.get("DATABASE_URL", "").strip()
    target = _port_and_database(parameters, environment)
    if application_url and _may_be_same_database(application_url, target, environment):
        raise ValueError(
            f"{TEST_DATABASE_VARIABLE} may be the same database as DATABASE_URL; "
            "use a different database name or port"
        )
    return url
