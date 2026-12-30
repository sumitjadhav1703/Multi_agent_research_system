# Execution budget migration 0003

**Operational boundary.** Confirm the [release safeguards](deployment-report.md) before database traffic, including readiness. Use `postgresql://` or `postgres://` for the PostgreSQL saver. A driver-qualified URL can work for SQLAlchemy while bypassing the durable checkpoint selection in [main.py](../backend/app/main.py). Liveness does not exercise either path.

The first database-backed request runs [the migration runner](../backend/app/db/migrate.py). It applies [0003](../backend/migrations/0003_execution_budget.sql) once after 0002. Do not run the raw SQL a second time. The version marker and the schema changes commit together.

| Column on research_jobs | Existing jobs | New jobs |
| --- | --- | --- |
| model_attempts | Sum of positive usage ledger calls per job, capped at the PostgreSQL integer maximum | 0 |
| elapsed_ms | 0 | 0 |
| active_since | NULL | NULL until leased |

Past ledger counts are a lower bound. Unknown or invalid negative entries cannot subtract from a job's usage. No previous record distinguishes time in review from processing time, so backdating active time from job creation would charge human review. The migration leaves the original ledger and artifacts intact. It updates only jobs with a positive count.

## Upgrade and failure handling

1. Before an authorized rollout, confirm a recovery point, drain active jobs, and keep one worker. Check for an already applied version or a partial manual schema change. If the three columns exist without a matching version, investigate the earlier attempt before proceeding.
2. Plan for a short maintenance window. PostgreSQL [ALTER TABLE](https://www.postgresql.org/docs/16/sql-altertable.html) takes an exclusive table lock for these changes. The transaction includes the ledger aggregation. A transaction-scoped [advisory lock](https://www.postgresql.org/docs/16/explicit-locking.html#ADVISORY-LOCKS) serializes migration runners. A five-second lock timeout bounds waiting for each lock. It does not bound the full transaction. On SQLite, the runner opens a transaction explicitly for DDL under [Python 3.13 legacy transaction control](https://docs.python.org/3.13/library/sqlite3.html#transaction-control-via-the-isolation-level-attribute).
3. If a statement fails, the transaction rolls back. Keep the failed version unmarked. Resolve the error or contention before retrying through the normal request-driven initialization path. No scheduled DB ping is needed.
4. After an authorized release, verify the 0003 marker, defaults and selected counts against the ledger. Check readiness and an approved recovery scenario once. These hosted checks were not performed here.

## Rollback after a successful upgrade

Keep all three columns and the version marker. The older application uses named columns and can read and insert rows with this schema. Stop the new worker before starting an older build. The old code does not maintain the new counters, so keep processing paused until rolling forward or reconciling any newly recorded usage. Dropping columns would discard reservations and elapsed time. A physical schema reversal requires a separately authorized recovery plan that preserves newer work.

## Offline reproduction

With Python 3.13, backend dependencies and local PostgreSQL server tools on PATH, run the following from the repository root.

```sh
USE_MOCK_PROVIDER=true DATABASE_URL= QUEUE_CONSUMER_ENABLED=false \
  REQUIRE_POSTGRES_TESTS=1 PYTHONPATH=. python -m unittest -v \
  backend.tests.test_postgres_durability \
  backend.tests.test_jobs_quota.QuotaJobTests.test_migrations_are_idempotent
```

The tests use a throwaway loopback cluster and a temporary SQLite file. They seed the 0002 schema, force a failure after backfill, check that the added columns and marker rolled back, race two upgrade attempts, exercise an older insert and verify that reapplication preserves post-upgrade counters.

### Evidence from a disposable server

At `d68c4f3` the [durability test](../backend/tests/test_postgres_durability.py) started PostgreSQL 16.2 on loopback. It upgraded synthetic 0002 data. Two positive ledger entries of 2 and 3 yielded 5 attempts. Missing or negative entries could not lower the total. A forced statement failure rolled back the marker and columns. Two concurrent upgrades then applied the change once.

After changing counters, the test restarted PostgreSQL with `pg_ctl` and reapplied migrations. It checked ownership, status, counters, the draft, event and ledger, plus a legacy insert with named columns. Separate checks exercised lease exclusion and checkpoint resume on a new connection. This covers a server restart and additive SQL compatibility. It does not establish production lock duration or exercise a full old-application rollback.
