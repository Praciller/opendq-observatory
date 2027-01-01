"""The destructive fixtures must refuse unsafe targets before opening a connection."""

import psycopg
import pytest

TEST_URL = "postgresql://opendq:opendq@localhost:5432/opendq_test"
REMOTE_URL = "postgresql://user:hunter2@ep-example.neon.tech/opendq_test"


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("DATABASE_URL", "OPENDQ_TEST_DATABASE_URL", "PGHOSTADDR", "PGSERVICE"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture()
def connection_attempts(monkeypatch: pytest.MonkeyPatch) -> list[object]:
    """Replace psycopg.connect so that no test in this file can reach a database."""
    attempts: list[object] = []

    def refuse(*args: object, **kwargs: object) -> None:
        attempts.append(args)
        raise AssertionError("a database connection was attempted")

    monkeypatch.setattr(psycopg, "connect", refuse)
    return attempts


@pytest.mark.parametrize("fixture_name", ["db_connection", "repository"])
@pytest.mark.parametrize("test_url", [None, REMOTE_URL])
def test_fixtures_refuse_before_connecting(
    fixture_name: str,
    test_url: str | None,
    connection_attempts: list[object],
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
) -> None:
    monkeypatch.setenv("DATABASE_URL", TEST_URL)
    if test_url is not None:
        monkeypatch.setenv("OPENDQ_TEST_DATABASE_URL", test_url)

    with pytest.raises(ValueError, match="OPENDQ_TEST_DATABASE_URL"):
        request.getfixturevalue(fixture_name)

    assert connection_attempts == []


def _validate(url: str | None, **environment: str) -> str:
    from database_guard import guarded_test_database_url

    values = dict(environment)
    if url is not None:
        values["OPENDQ_TEST_DATABASE_URL"] = url
    return guarded_test_database_url(values)


@pytest.mark.parametrize(
    "url",
    [
        TEST_URL,
        "postgresql://opendq:opendq@127.0.0.1:5433/test_opendq",
        "postgres://opendq:opendq@[::1]:5432/opendq_test_ci",
        "host=localhost port=5432 dbname=opendq_test user=opendq",
    ],
)
def test_guard_accepts_local_test_databases(url: str) -> None:
    application_url = "postgresql://user:hunter2@ep-example.neon.tech/neondb"
    assert _validate(url, DATABASE_URL=application_url) == url


@pytest.mark.parametrize(
    "url",
    [
        None,
        "",
        "   ",
        "not a connection string",
        REMOTE_URL,
        # Names that are not test databases, including one that only contains the letters.
        "postgresql://opendq:opendq@localhost:5432/opendq",
        "postgresql://opendq:opendq@localhost:5432/opendq_latest",
        # libpq would fall back to a default host or database.
        "postgresql://opendq:opendq@localhost:5432",
        "postgresql:///opendq_test",
        # Query parameters override the host and database written in the URL.
        "postgresql://localhost/opendq_test?host=ep-example.neon.tech",
        "postgresql://localhost/opendq_test?hostaddr=203.0.113.9",
        "postgresql://localhost/opendq_test?dbname=neondb",
        "postgresql://localhost/opendq_test?service=production",
        "postgresql://localhost,ep-example.neon.tech/opendq_test",
        "postgresql://localhost.neon.tech/opendq_test",
    ],
)
def test_guard_refuses_unsafe_targets(url: str | None) -> None:
    with pytest.raises(ValueError, match="OPENDQ_TEST_DATABASE_URL"):
        _validate(url)


@pytest.mark.parametrize("variable", ["PGHOSTADDR", "PGSERVICE"])
def test_guard_refuses_libpq_environment_that_can_redirect(variable: str) -> None:
    with pytest.raises(ValueError, match=variable):
        _validate(TEST_URL, **{variable: "203.0.113.9"})


@pytest.mark.parametrize(
    "database_url",
    [
        TEST_URL,
        "postgresql://other:secret@127.0.0.1/opendq_test?sslmode=disable",
        # Other ways to reach the same local server, or a target that cannot be determined.
        "postgresql:///opendq_test?host=/var/run/postgresql&port=5432",
        "postgresql://my-laptop.local/opendq_test",
        "postgresql://remote.example/opendq_test?hostaddr=127.0.0.1",
        "postgresql://opendq_test@localhost",
        "postgresql:///?service=local",
    ],
)
def test_guard_refuses_the_application_database(database_url: str) -> None:
    with pytest.raises(ValueError, match="same database as DATABASE_URL"):
        _validate(TEST_URL, DATABASE_URL=database_url)


def test_guard_never_repeats_credentials() -> None:
    with pytest.raises(ValueError) as error:
        _validate(REMOTE_URL)

    assert "hunter2" not in str(error.value)
