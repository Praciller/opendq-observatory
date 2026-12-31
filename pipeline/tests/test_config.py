import pytest
from opendq.config import Settings


def test_settings_require_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(ValueError, match="DATABASE_URL"):
        Settings.from_env()


def test_settings_use_public_endpoint_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://test:test@localhost/test")
    monkeypatch.delenv("OPEN_METEO_BASE_URL", raising=False)
    monkeypatch.delenv("USGS_BASE_URL", raising=False)

    settings = Settings.from_env()

    assert settings.open_meteo_base_url == "https://api.open-meteo.com/v1/forecast"
    assert settings.usgs_base_url.startswith("https://earthquake.usgs.gov/")


@pytest.mark.parametrize(
    ("value", "expected"), [(None, 0.1), ("", 0.1), ("0", 0.0), ("0.25", 0.25)]
)
def test_settings_read_the_rejection_rate(
    monkeypatch: pytest.MonkeyPatch, value: str | None, expected: float
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://test:test@localhost/test")
    monkeypatch.delenv("INGEST_MAX_REJECTION_RATE", raising=False)
    if value is not None:
        monkeypatch.setenv("INGEST_MAX_REJECTION_RATE", value)

    assert Settings.from_env().ingest_max_rejection_rate == expected


@pytest.mark.parametrize("value", ["10", "-0.1", "nan", "ten"])
def test_settings_refuse_an_invalid_rejection_rate(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://test:test@localhost/test")
    monkeypatch.setenv("INGEST_MAX_REJECTION_RATE", value)

    with pytest.raises(ValueError, match="INGEST_MAX_REJECTION_RATE"):
        Settings.from_env()
