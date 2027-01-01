import assert from "node:assert/strict";
import test from "node:test";
import postgres from "postgres";

// Run by hand against a migrated, empty, disposable database:
//   OPENDQ_TEST_DATABASE_URL=postgresql://…@127.0.0.1:5432/opendq_web_test npx tsx --test tests/reliability.integration.ts
const fixture = process.env.OPENDQ_TEST_DATABASE_URL;
assert.ok(fixture, "Set OPENDQ_TEST_DATABASE_URL to a disposable PostgreSQL database");
const target = new URL(fixture);
assert.equal(target.hostname, "127.0.0.1");
assert.equal(target.pathname, "/opendq_web_test");
assert.equal(target.search, "");
process.env.DATABASE_URL = fixture;

test("the reliability query counts partial ingestion runs as successful", async () => {
  const { getPool } = await import("../lib/db");
  const { getReliability } = await import("../lib/reliability");
  const control = postgres(fixture, { max: 1, connect_timeout: 2 });
  const [existing] = await control`SELECT count(*)::int AS count FROM sources`;
  assert.equal(existing.count, 0, "The database must be empty");
  try {
    const [source] = await control`INSERT INTO sources(slug, name, base_url)
      VALUES ('fixture', 'Fixture', 'https://example.test') RETURNING id`;
    const [dataset] = await control`INSERT INTO datasets(source_id, slug, name, schema_version)
      VALUES (${source.id}, 'fixture', 'Fixture', '1') RETURNING id`;
    // Hours ago: the partial run is the newest usable one, and a failure came after it.
    for (const [status, hoursAgo] of [["SUCCESS", 4], ["NO_CHANGE", 3], ["PARTIAL", 2], ["FAILED", 1]] as const) {
      await control`INSERT INTO ingestion_runs(run_id, source_id, dataset_id, status, started_at, finished_at)
        VALUES (gen_random_uuid(), ${source.id}, ${dataset.id}, ${status},
          date_trunc('second', now()) - ${hoursAgo} * interval '1 hour',
          date_trunc('second', now()) - ${hoursAgo} * interval '1 hour')`;
    }
    const [partial] = await control`SELECT finished_at FROM ingestion_runs WHERE status = 'PARTIAL'`;

    const { pipeline } = (await getReliability()).execution;

    assert.equal(pipeline.runCount, 4);
    assert.equal(pipeline.successfulExecutions, 3);
    assert.equal(pipeline.partialExecutions, 1);
    assert.equal(pipeline.failedExecutions, 1);
    assert.equal(pipeline.successRate, 75);
    assert.equal(pipeline.latestSuccessfulIngestionAt, partial.finished_at.toISOString());
  } finally {
    await control`TRUNCATE sources CASCADE`;
    await control.end();
    await getPool().end();
  }
});
