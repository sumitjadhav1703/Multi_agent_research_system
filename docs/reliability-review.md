# ResearchMind reliability review

**First-pass evidence.** Preserve the counts below for comparison. For a new change, use the [maintenance guide](MAINTENANCE.md), [current reference counts](TEST_INVENTORY.md) and [restart test](migration-0003.md). The initial dependency scan predates the [coordinated lock update](dependency-review.md).

This review covers the local changes since `4bd3524`. V1 stays frozen. The changes retain the existing single-worker architecture, guest quota, evidence workflow and human approval step. No hosted service was changed.

The [follow-up report](review-followup.md) records later evidence, streaming and dependency changes. The measurements below refer to the first pass.

## Findings and fixes

| Priority | Finding | Change and trade-off |
| --- | --- | --- |
| High | Periodic queue queries could keep Neon active even with the Cloudflare cron disabled. | The first database request shares one asynchronous initialization task. The queue waits for an explicit signal when empty. Pending leases and delayed jobs can still wake it. Cold requests can take longer. |
| High | Paused runs could keep a stream and status polling active. | The server sends a final snapshot and closes the stream at human review. The console stops polling, resumes on action and suspends work in hidden tabs. |
| High | Provider retries and fallback calls could go uncounted. | A transaction reserves each model attempt before dispatch. Migration `0003_execution_budget.sql` carries the count and active time across retries and review. Each attempt costs one extra write. A crash after reservation can conservatively count a call that never reached the provider. |
| High | An interrupted revision could replay a decision. A failed resume could erase the last saved draft. | Recovery checks the checkpoint and prior decisions first. Failed and cancelled work keeps existing artifacts. Review resumption rechecks capacity. Stale workers yield to lease recovery. |
| High | The paid route could be reached through ambiguous errors or configuration. | Only the configured production research roles may use the approved Meta ID, after both free routes fail transiently, with an explicit switch, key, allowlist entry and budget. Development live mode and diagnostics cannot spend on Meta. Mock tests simulate this route. |
| High | Report text lost evidence identifiers, and retrieved text could be confused with snippets. | Saved Markdown carries claim and passage IDs. The report endpoint links matching sources. Quoted text must be in the retained excerpt. Checks reject several numeric, unit and negation mismatches. They cannot establish factual truth. |
| Medium | Repeated URLs were fetched independently, and read endpoints loaded unrelated rows. | Workers share a request for each canonical URL within one graph invocation. Read endpoints load the artifact groups they need. No cross-user page cache was introduced. |
| Medium | Progress was delayed until finalization and oversized event payloads could become invalid JSON. | Progress is committed in batches after graph steps. Terminal events and the artifact snapshot commit together. Oversized payloads retain a valid compact envelope. Active streams use a local change signal and a periodic replay check. |
| Medium | Input and upstream failures could leak data or leave requests hanging. | Bounded input fields, validation error redaction, stricter Turnstile hostname matching, bounded reads, deadline propagation and Worker error handling reduce exposure. |
| Medium | Historical judge results could be mistaken for coverage of all questions. | The default deterministic harness uses the original 20 fixtures plus 25 synthetic controls. The historical judge data stays separate. CI now requires temporary PostgreSQL tests. |

## Database policy

Keep the Render health check on `/api/v1/health/live`. The root, docs and liveness routes do not initialize Postgres. Readiness explicitly checks storage and the configured consumer. A monitor repeatedly requesting readiness or any database route will still use compute.

The two-day default applies to completed or otherwise terminal runs by creation time and to paused reviews by last update. Active jobs are exempt. Expired data is hidden on reads, including usage and replay. Database-backed visits trigger cleanup in bounded batches. The next known expiry can shorten the usual one-hour check interval. Without traffic, physical deletion waits. A large backlog, a locked row or an outage can require further requests. No cron or keep-alive is needed.

## Local measurements

The comparison used the same Python environment and deterministic fixtures on the original checkout and the edited checkout. Each graph sample started a two-question run with identical search results and approved it using the in-memory checkpointer. One warm-up preceded ten samples per checkout. The query counts came from SQLAlchemy statement listeners on temporary SQLite databases.

| Measurement | Original | Edited |
| --- | ---: | ---: |
| Page fetches per run, all ten samples | 4 | 2 |
| Model calls per run, all ten samples | 4 | 4 |
| SQL statements for one authenticated sources read on an empty run | 7 | 3 |
| SQL statements in one idle second after settling, with a 50 ms test interval | 26 | 0 |

The mock graph median was 324 ms before and 225 ms after. The slowest samples were 859 ms and 2,715 ms respectively. Concurrent builds affected timing. These small samples do not establish a hosted speedup or estimate quota savings. The production idle interval formerly defaulted to 300 seconds, so the accelerated test only demonstrates the change in polling behavior.

## Remaining work

1. Review the [remaining dependency advisories](dependency-review.md) before release. The follow-up resolved the filelock findings. The frozen V1 audit separately reported ten entries across orjson, Pillow and Soup Sieve.
2. Review migration 0003 before deployment. It adds three columns and backfills known model counts from the ledger. Historical elapsed time is unavailable. Budget checks cannot make external calls exactly once. Recovery charges a crashed attempt through lease expiry. A blocked DNS lookup or provider SDK operation may outlast a cooperative timeout.
3. After an authorized rollout, verify a cold visit, a review pause, an approval after restart, and deletion on return. Inspect Neon compute history during a quiet period. Keep external monitors and Cloudflare schedules off database routes. No production traffic, provider credits or hosted database were used for this review.
4. Public page fetching still relies on in-process network controls. The project has no independent egress proxy. Guest quotas apply per issued identity. The existing demo does not guarantee a unique human per token.

## Verification record

| Area | Local check | Result |
| --- | --- | --- |
| Backend | `REQUIRE_POSTGRES_TESTS=1 python -m unittest discover -s backend/tests -v` | 246 passed. The local PostgreSQL cluster exercised lease locking and checkpoint persistence. |
| V1 and evals | `bash scripts/run_offline_suites.sh` with separate Python 3.13 interpreters and temporary database tools | 16 V1 tests passed. The standard environment passed 22 eval tests and skipped one optional constructor test. All 45 deterministic fixtures matched across 32 cases. |
| Optional judge dependency | `python -m unittest discover -s evals/tests -v` in a separate environment with `evals/requirements.txt` | All 23 passed, including the dry-run constructor. No judge scoring or live provider calls. |
| Python consistency | `python -m pip check`, `python -m compileall -q backend/app backend/scripts evals` | Passed. See remaining work for the separate advisory scan. |
| Console | `npm run lint`, `npm run typecheck`, `npm run build`, `npm audit --audit-level=low` | Passed. The audit reported zero findings. Local browser fixtures exercised the mobile menu, report and citation navigation. |
| MCP Worker | `npm run typecheck`, `npm test`, `npm audit --audit-level=low`, Wrangler dry-run packaging | 36 tests passed. Type checking and packaging passed. The audit reported zero findings. |
| Repository | `bash -n scripts/run_offline_suites.sh`, `git diff --check` | Passed. |
| Console tests | `npm test -- --testTimeout=20000` | All 56 passed in 14 files. Heavy concurrent builds caused timeouts at the default five seconds. The final run used a per-command timeout override. No repository-wide timeout changed. |
| Container | Local Docker build and `docker run --rm --network none` with mock providers and temporary SQLite | Passed. The workspace proxy required a build-only CA mount for pip in a temporary Dockerfile copy. The checked-in Dockerfile is unchanged. Liveness returned 200 without creating a database. Readiness returned 200, created storage and started the consumer. The migration and published evaluation summary were present. |
