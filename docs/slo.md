# Reliability SLIs and SLOs

OpenDQ separates execution reliability from the state of the data being evaluated. A successful pipeline run can legitimately produce a quality `FAIL` or a drift `DRIFT`; those outcomes are evidence about the data, not proof that the runtime failed.

## Measured window

The reliability surface measures the most recent 30 days of persisted history. The window is derived from `ingestion_runs.started_at`; an empty or incomplete history is reported as `INSUFFICIENT_HISTORY`, not converted into a percentage.

## Service-level indicators

| SLI | Evidence | Successful execution | Failure signal |
| --- | --- | --- | --- |
| Scheduled pipeline execution | `ingestion_runs` | `SUCCESS`, `NO_CHANGE`, or `PARTIAL` | `FAILED` |
| Quality evaluation execution | `quality_evaluation_runs` | `SUCCESS` | `FAILED` |
| Drift evaluation execution | `drift_evaluation_runs` | `SUCCESS` or `PARTIAL` | `FAILED` or `NO_BASELINE` |
| Latest successful source poll | `ingestion_runs.finished_at` | Latest `SUCCESS`, `NO_CHANGE`, or `PARTIAL` timestamp | Missing/stale timestamp |
| Incident reconciliation | Persisted incident/event state | Incident state transition completes | Runtime error or missing reconciliation |
| Public API availability | Release-time `GET /api/health` | HTTP 200 with database healthy | Non-200 or degraded response |

## Objectives

- Scheduled pipeline execution: target at least 99% successful executions over a sufficiently long measured window. The current application does not claim this objective has been met unless the displayed history supports the calculation.
- Freshness: evaluate against each dataset's existing quality thresholds. A `NO_CHANGE` poll is an execution success, not proof that upstream observations advanced; freshness failure is reported separately from pipeline execution.
- Public API: healthy during release validation; this is a point-in-time release gate, not a historical uptime claim.
- Incident reconciliation: completed evaluation runs should reconcile without runtime errors. Historical attainment is `INSUFFICIENT_HISTORY` until the required evidence is available.

## Interpretation rules

- `PASS`/`SUCCESS` means the persisted execution or evaluation completed according to its contract.
- A `PARTIAL` ingestion run rejected some rows but stayed within the rejection limit. It counts as successful, and the reliability page shows how many successful runs were partial.
- For quality and drift, `PARTIAL` means evaluation completed with bounded skips or mixed outcomes; it is not silently promoted to a clean pass.
- `FAIL`, `DRIFT`, and open incidents describe data or operational evidence and remain visible even when execution succeeded.
- No universal health score is calculated. Each state retains its domain meaning.
