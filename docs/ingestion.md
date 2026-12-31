# Ingestion

The CLI is run from the repository root through the pipeline virtual environment:

```powershell
pipeline/.venv/Scripts/python.exe -m opendq migrate
pipeline/.venv/Scripts/python.exe -m opendq ingest open-meteo
pipeline/.venv/Scripts/python.exe -m opendq ingest usgs
pipeline/.venv/Scripts/python.exe -m opendq ingest all
```

Each run is inserted before source processing and always finalized with `SUCCESS`, `PARTIAL`, `FAILED`, or `NO_CHANGE`. `ingest all` attempts both adapters, prints one outcome per source, and exits non-zero if any source fails.

Open-Meteo uses a fixed Bangkok latitude/longitude and requests a compact hourly window. USGS uses the official all-day GeoJSON summary feed and stores the GeoJSON feature ID as the canonical event identity. Invalid records are rejected and counted by reason, such as `magnitude_null`, in the CLI output and in `ingestion_runs.metadata.rejection_reasons`. A record with several bad fields counts once, under the first one.

A run fails with `CONTRACT_VIOLATION` when more than 10% of its records are rejected, or when records were rejected and no valid one remains. It then stores and evaluates no rows, but keeps the counts by reason. Exactly 10% is allowed. Set `INGEST_MAX_REJECTION_RATE` to a fraction from 0 to 1 to change the limit; scheduled runs read it from the GitHub Actions variable of the same name. A run with fewer rejections is `PARTIAL`: its valid rows are stored and evaluated for quality and drift, and it exits zero. An empty response rejects nothing and stays `NO_CHANGE`.

Fetch and response failures are classified with a small explicit taxonomy.

