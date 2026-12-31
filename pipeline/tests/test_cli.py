import asyncio
from contextlib import nullcontext
from uuid import uuid4

import pytest
from opendq.__main__ import _ingest, build_parser, exit_code_for_results
from opendq.config import Settings
from opendq.ingestion.results import IngestionResult


def test_cli_treats_no_change_as_success() -> None:
    result = IngestionResult("open-meteo", "NO_CHANGE", uuid4())

    assert exit_code_for_results([result]) == 0


def test_cli_reports_failure_with_nonzero_exit_code() -> None:
    results = [
        IngestionResult("open-meteo", "SUCCESS", uuid4()),
        IngestionResult("usgs-earthquakes", "FAILED", uuid4(), error_code="SOURCE_TIMEOUT"),
    ]

    assert exit_code_for_results(results) != 0


def test_cli_exposes_quality_evaluation_for_all_datasets() -> None:
    args = build_parser().parse_args(["quality", "evaluate", "all"])

    assert args.command == "quality"
    assert args.quality_command == "evaluate"
    assert args.dataset == "all"


def test_cli_exposes_read_only_incident_and_lineage_commands() -> None:
    incident = build_parser().parse_args(["incident", "list", "--status", "open"])
    lineage = build_parser().parse_args(["lineage", "impact", "open-meteo"])

    assert (incident.command, incident.incident_command, incident.status) == (
        "incident",
        "list",
        "open",
    )
    assert (lineage.command, lineage.lineage_command, lineage.dataset) == (
        "lineage",
        "impact",
        "open-meteo",
    )


def test_cli_exposes_trusted_lineage_seed() -> None:
    args = build_parser().parse_args(["lineage", "seed"])

    assert (args.command, args.lineage_command) == ("lineage", "seed")


def test_cli_exposes_drift_and_rca_commands() -> None:
    drift = build_parser().parse_args(["drift", "evaluate", "open-meteo"])
    baseline = build_parser().parse_args(["drift", "baseline", "create", "usgs"])
    rca = build_parser().parse_args(["rca", "show", "incident-id"])

    assert (drift.command, drift.drift_command, drift.dataset) == (
        "drift",
        "evaluate",
        "open-meteo",
    )
    assert (baseline.command, baseline.drift_command, baseline.baseline_command) == (
        "drift",
        "baseline",
        "create",
    )
    assert (rca.command, rca.rca_command, rca.incident_id) == ("rca", "show", "incident-id")


def test_migration_cli_requires_explicit_legacy_adoption_flag() -> None:
    normal = build_parser().parse_args(["migrate"])
    manual = build_parser().parse_args(["migrate", "--adopt-legacy-checksums"])

    assert normal.command == "migrate"
    assert normal.adopt_legacy_checksums is False
    assert manual.adopt_legacy_checksums is True
    assert normal.no_schema_change is False
    no_schema = build_parser().parse_args(["migrate", "--no-schema-change"])
    assert no_schema.no_schema_change is True
    assert no_schema.adopt_legacy_checksums is False


def test_migration_cli_prevents_combining_schema_change_modes() -> None:
    with pytest.raises(SystemExit) as exc_info:
        build_parser().parse_args(["migrate", "--no-schema-change", "--adopt-legacy-checksums"])
    assert exc_info.value.code == 2


def test_cli_treats_a_tolerated_partial_run_as_success() -> None:
    result = IngestionResult("usgs-earthquakes", "PARTIAL", uuid4(), records_rejected=1)

    assert exit_code_for_results([result]) == 0


@pytest.mark.parametrize("source", ["all", "usgs"])
def test_cli_passes_the_configured_rejection_rate(monkeypatch, source: str) -> None:
    seen: list[float] = []

    async def record_one(repository, adapter, *, max_rejection_rate):
        seen.append(max_rejection_rate)
        return IngestionResult(adapter.source_slug, "SUCCESS", uuid4())

    async def record_all(repository, adapters, *, max_rejection_rate):
        return [
            await record_one(repository, adapter, max_rejection_rate=max_rejection_rate)
            for adapter in adapters
        ]

    monkeypatch.setenv("DATABASE_URL", "postgresql://test:test@localhost/test")
    monkeypatch.setenv("INGEST_MAX_REJECTION_RATE", "0.25")
    monkeypatch.setattr("opendq.__main__.psycopg.connect", lambda url: nullcontext())
    monkeypatch.setattr("opendq.__main__.run_source", record_one)
    monkeypatch.setattr("opendq.__main__.run_all", record_all)

    assert asyncio.run(_ingest(Settings.from_env(), source)) == 0
    assert set(seen) == {0.25}
