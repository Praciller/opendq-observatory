"""Age of the newest elapsed observation and of the poll that delivered the data."""

from __future__ import annotations

from datetime import datetime

from opendq.quality.models import (
    QualityContext,
    QualityResult,
    QualityRuleDefinition,
    QualityStatus,
)
from opendq.quality.rules.common import result, skipped


def _age_minutes(evaluated_at: datetime, moment: datetime | None) -> float | None:
    if moment is None:
        return None
    return round((evaluated_at - moment).total_seconds() / 60, 2)


def evaluate_freshness(context: QualityContext, rule: QualityRuleDefinition) -> QualityResult:
    """Fail when either the newest elapsed observation or the last fetch is too old.

    Rows later than the evaluation are forecasts. They stay in storage after polling stops,
    so they are reported but never count as evidence of freshness.
    """
    if not context.observations:
        return skipped(context, rule, "NO_OBSERVATIONS")
    maximum_age = float(rule.config["max_age_minutes"])
    evaluated_at = context.evaluated_at
    times = [observation.observed_at for observation in context.observations]
    latest_observation = max((time for time in times if time <= evaluated_at), default=None)
    latest_forecast = max((time for time in times if time > evaluated_at), default=None)
    observed_age = _age_minutes(evaluated_at, latest_observation)
    fetch_age = _age_minutes(evaluated_at, context.last_fetched_at)

    reasons = []
    if observed_age is not None and observed_age > maximum_age:
        reasons.append("OBSERVATION_TOO_OLD")
    if fetch_age is not None and fetch_age > maximum_age:
        reasons.append("FETCH_TOO_OLD")
    if observed_age is None and fetch_age is None:
        reasons.append("FETCH_TIME_UNKNOWN")

    def iso(moment: datetime | None) -> str | None:
        return moment.isoformat() if moment else None

    return result(
        context,
        rule,
        QualityStatus.FAIL if reasons else QualityStatus.PASS,
        observed_value={
            "latest_observation_at": iso(latest_observation),
            "observed_age_minutes": observed_age,
            "latest_forecast_at": iso(latest_forecast),
            "last_fetched_at": iso(context.last_fetched_at),
            "fetch_age_minutes": fetch_age,
        },
        expected_value={"maximum_age_minutes": maximum_age},
        affected_records=1 if reasons else 0,
        details={"evaluated_at": evaluated_at.isoformat(), "reasons": reasons},
    )
