import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from opendq.errors import ErrorCode, IngestionError
from opendq.ingestion.results import IngestionResult
from opendq.ingestion.runner import run_all, run_source
from opendq.sources.open_meteo import OpenMeteoAdapter
from opendq.sources.usgs import USGSAdapter

FIXTURES = Path(__file__).parent / "fixtures"


class FixtureAdapter:
    source_slug = "fixture-source"
    dataset_slug = "fixture-dataset"
    source_name = "Fixture source"
    dataset_name = "Fixture dataset"
    description = "Fixture adapter"
    base_url = "https://example.test"

    def __init__(self, payload: dict[str, Any], *, fail: IngestionError | None = None) -> None:
        self.payload = payload
        self.fail = fail

    async def fetch(self) -> dict[str, Any]:
        if self.fail:
            raise self.fail
        return self.payload

    def normalize(self, payload: dict[str, Any]):
        return OpenMeteoAdapter.normalize_payload(payload)


@pytest.mark.asyncio
async def test_identical_weather_ingestion_becomes_no_change(repository) -> None:
    adapter = FixtureAdapter(json.loads((FIXTURES / "open_meteo.json").read_text()))

    first = await run_source(repository, adapter)
    second = await run_source(repository, adapter)

    assert first.status == "SUCCESS"
    assert first.records_written == 2
    assert first.quality_status == "SUCCESS"
    assert first.quality_evaluation_run_id is not None
    assert second.status == "NO_CHANGE"
    assert second.records_written == 0
    assert second.quality_status == "SUCCESS"
    assert second.quality_evaluation_run_id is not None


@pytest.mark.asyncio
async def test_timeout_finishes_run_as_failed(repository) -> None:
    adapter = FixtureAdapter({}, fail=IngestionError(ErrorCode.SOURCE_TIMEOUT, "request timed out"))

    result = await run_source(repository, adapter)

    assert result.status == "FAILED"
    assert result.error_code == ErrorCode.SOURCE_TIMEOUT
    with repository.connection.cursor() as cursor:
        cursor.execute(
            "SELECT status, finished_at FROM ingestion_runs WHERE run_id = %s", (result.run_id,)
        )
        row = cursor.fetchone()
    assert row is not None
    assert row[0] == "FAILED"
    assert row[1] is not None


@pytest.mark.asyncio
async def test_rejected_record_produces_partial_run(repository) -> None:
    payload = json.loads((FIXTURES / "open_meteo.json").read_text())
    payload["hourly"]["temperature_2m"][0] = None
    adapter = FixtureAdapter(payload)

    result = await run_source(repository, adapter, max_rejection_rate=0.5)

    assert result.status == "PARTIAL"
    assert result.records_written == 1
    assert result.records_rejected == 1


@pytest.mark.asyncio
async def test_database_write_failure_is_recorded_as_failed(repository, monkeypatch) -> None:
    adapter = FixtureAdapter(json.loads((FIXTURES / "open_meteo.json").read_text()))

    def fail(*args, **kwargs):
        raise RuntimeError("database write unavailable")

    monkeypatch.setattr(repository, "upsert_observations", fail)
    result = await run_source(repository, adapter)

    assert result.status == "FAILED"
    assert result.error_code == ErrorCode.DATABASE_ERROR


@pytest.mark.asyncio
async def test_quality_engine_error_does_not_rewrite_ingestion_but_fails_process(
    repository, monkeypatch
) -> None:
    adapter = FixtureAdapter(json.loads((FIXTURES / "open_meteo.json").read_text()))

    def fail(*args, **kwargs):
        raise RuntimeError("quality engine unavailable")

    monkeypatch.setattr("opendq.ingestion.runner.evaluate_dataset", fail)
    result = await run_source(repository, adapter)

    assert result.status == "SUCCESS"
    assert result.quality_error == "QUALITY_EVALUATION_ERROR"
    assert result.exit_code == 1


@pytest.mark.asyncio
async def test_run_all_attempts_both_sources_after_one_failure(repository) -> None:
    good = FixtureAdapter(json.loads((FIXTURES / "open_meteo.json").read_text()))
    good.source_slug = "good-source"
    good.dataset_slug = "good-dataset"
    bad = FixtureAdapter({}, fail=IngestionError(ErrorCode.SOURCE_UNAVAILABLE, "offline"))
    bad.source_slug = "bad-source"
    bad.dataset_slug = "bad-dataset"

    results = await run_all(repository, [bad, good])

    assert [result.status for result in results] == ["FAILED", "SUCCESS"]
    assert isinstance(results[0], IngestionResult)


@pytest.mark.asyncio
async def test_usgs_ingestion_uses_event_identity(repository) -> None:
    adapter = FixtureAdapter(json.loads((FIXTURES / "usgs_earthquakes.json").read_text()))
    adapter.source_slug = USGSAdapter.source_slug
    adapter.dataset_slug = USGSAdapter.dataset_slug
    adapter.source_name = USGSAdapter.source_name
    adapter.dataset_name = USGSAdapter.dataset_name
    adapter.description = USGSAdapter.description
    adapter.normalize = USGSAdapter.normalize_payload

    first = await run_source(repository, adapter)
    second = await run_source(repository, adapter)

    assert first.records_written == 2
    assert second.status == "NO_CHANGE"


def _usgs_payload(valid: int, rejected: int, field: str = "mag") -> dict[str, Any]:
    payload = json.loads((FIXTURES / "usgs_earthquakes.json").read_text())
    template = json.dumps(payload["features"][0])
    payload["features"] = [json.loads(template) for _ in range(valid + rejected)]
    for index, feature in enumerate(payload["features"]):
        feature["id"] = f"fixture-usgs-{index}"
        if index >= valid:
            feature["properties"][field] = None
    return payload


def _usgs_adapter(payload: dict[str, Any]) -> USGSAdapter:
    adapter = USGSAdapter(client=None, base_url="https://earthquake.usgs.test")

    async def fetch() -> dict[str, Any]:
        return payload

    adapter.fetch = fetch
    return adapter


@pytest.mark.asyncio
@pytest.mark.parametrize(("field", "reason"), [("mag", "magnitude_null"), ("place", "place_null")])
async def test_one_rejected_event_does_not_skip_checks_on_valid_events(
    repository, field: str, reason: str
) -> None:
    payload = _usgs_payload(valid=19, rejected=1, field=field)

    result = await run_source(repository, _usgs_adapter(payload))

    assert result.status == "PARTIAL"
    assert result.exit_code == 0
    assert (result.records_received, result.records_written, result.records_rejected) == (20, 19, 1)
    assert result.rejection_reasons == {reason: 1}
    assert result.as_dict()["rejection_reasons"] == {reason: 1}
    assert result.quality_status == "SUCCESS"
    assert result.drift_evaluation_run_id is not None
    with repository.connection.cursor() as cursor:
        cursor.execute(
            "SELECT metadata -> 'rejection_reasons' FROM ingestion_runs WHERE run_id = %s",
            (result.run_id,),
        )
        assert cursor.fetchone()[0] == {reason: 1}
        cursor.execute(
            """
            SELECT r.evaluated_records FROM quality_results r
            JOIN quality_rules rule ON rule.id = r.rule_id
            WHERE r.evaluation_run_id = %s AND rule.slug = 'magnitude-range'
            """,
            (result.quality_evaluation_run_id,),
        )
        assert cursor.fetchone()[0] == 19


@pytest.mark.asyncio
async def test_partial_run_is_the_latest_volume_the_quality_rules_see(repository) -> None:
    await run_source(repository, _usgs_adapter(_usgs_payload(valid=19, rejected=1)))

    dataset_id, slug = repository.dataset_by_slug("earthquake-events")
    context = repository.quality_context(dataset_id, slug, datetime.now(UTC))

    assert [(volume.status, volume.records_received) for volume in context.ingestion_volumes] == [
        ("PARTIAL", 20)
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("valid", "rejected", "options", "status"),
    [
        (9, 1, {}, "PARTIAL"),  # exactly 10% is allowed
        (27, 3, {}, "PARTIAL"),
        (8, 1, {}, "FAILED"),
        (19, 1, {"max_rejection_rate": 0.0}, "FAILED"),
        (1, 1, {"max_rejection_rate": 0.5}, "PARTIAL"),
        (0, 3, {"max_rejection_rate": 1.0}, "FAILED"),  # no valid rows remain
        (0, 0, {}, "NO_CHANGE"),  # an empty feed rejected nothing
    ],
)
async def test_rejection_rate_decides_whether_a_run_fails(
    repository, valid: int, rejected: int, options: dict[str, float], status: str
) -> None:
    result = await run_source(repository, _usgs_adapter(_usgs_payload(valid, rejected)), **options)

    assert result.status == status
    assert result.exit_code == (1 if status == "FAILED" else 0)


@pytest.mark.asyncio
async def test_run_over_the_rejection_limit_stores_evidence_but_no_rows(repository) -> None:
    result = await run_source(repository, _usgs_adapter(_usgs_payload(valid=3, rejected=2)))

    assert result.error_code == ErrorCode.CONTRACT_VIOLATION
    assert (result.records_received, result.records_written, result.records_rejected) == (5, 0, 2)
    assert result.rejection_reasons == {"magnitude_null": 2}
    assert result.quality_evaluation_run_id is None
    assert result.drift_evaluation_run_id is None
    with repository.connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT status, records_received, records_written, records_rejected, error_code,
                   metadata -> 'rejection_reasons', metadata -> 'max_rejection_rate'
            FROM ingestion_runs WHERE run_id = %s
            """,
            (result.run_id,),
        )
        assert cursor.fetchone() == (
            "FAILED",
            5,
            0,
            2,
            "CONTRACT_VIOLATION",
            {"magnitude_null": 2},
            0.1,
        )
        cursor.execute("SELECT count(*) FROM raw_observations")
        assert cursor.fetchone()[0] == 0


@pytest.mark.asyncio
async def test_run_all_applies_the_configured_rate_to_every_source(repository) -> None:
    adapter = _usgs_adapter(_usgs_payload(valid=19, rejected=1))

    results = await run_all(repository, [adapter], max_rejection_rate=0.01)

    assert [result.status for result in results] == ["FAILED"]
