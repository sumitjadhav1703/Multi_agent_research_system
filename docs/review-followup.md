# ResearchMind reliability and evidence review

Both supplied reviews describe revision `4bd3524`. This record combines the review findings and builds on the [first reliability pass](reliability-review.md), consolidated in `d771f10`. The [release record](IMPLEMENTATION_STATUS.md) includes subsequent restart coverage. Its 246 passing backend tests and other checks provide the local baseline. The original published judge scores are frozen.

## Implementation plan and gates

1. Inspect the migration, database model and dependency lock. Gate on legacy upgrades, disposable PostgreSQL transactions, rollback strategy, Python 3.13 dependency resolution and known advisory review. Keep V1 isolated.
2. Check the event path from graph nodes through the runner, executor, commit, SSE replay and console. Gate on reading a start event during a blocked model call, overlapping workers, monotonic replay, one copy after revision and lease-safe cancellation. Check citations and job recovery before changing the evidence workflow.
3. Establish a separate 15-case scripted baseline. Persist safe warning codes and trace counts, then test menu filtering and bounded context. Recheck JSON handling, role prompts, quote validation, extraction failures, the single follow-up and report assembly in order. Compare fixtures after each change. A new false positive blocks acceptance.
4. Run the offline suites, local PostgreSQL, browser checks, lint, builds, package audits and container verification. Record observed outcomes separately from live hypotheses.

Only existing caps and basic Tavily requests are allowed. Extra credits, more calls, larger context caps, live topics, hosted streaming checks, real providers, deployment and publishing require separate approval. Use no timer to keep the database awake. No fine-tuning or additional infrastructure.

## Implementation results

The follow-up covers V2 in this working tree. The [first pass](reliability-review.md) describes the original reliability changes and benchmark. Code inspection and local fixtures establish the results below. The review used local code and fixtures. No hosted providers or production databases were contacted.

### Database, cost and recovery

- The first database-backed request shares asynchronous initialization with concurrent requests. A process restart, documentation request or liveness check alone leaves storage idle. The Worker has no cron and the GitHub workflow is manual only. The queue waits indefinitely when empty. A pending job or unexpired lease can still need a timed recovery check.
- Expired runs are hidden from reads. The default is two days from creation for terminal jobs and two days from last update for paused reviews. Active jobs are exempt. A real database visit triggers bounded cleanup when due. Large backlogs or locked rows may need more visits. Physical deletion has no fixed deadline during idle periods.
- Migration 0003 preserves previous positive usage counts and serializes concurrent upgrades. A local PostgreSQL cluster and SQLite exercised rollback and reapplication. Review the [migration steps and rollback instructions](migration-0003.md) before any authorized release.
- The production Meta exception still requires two transient free-route failures, the approved model, explicit configuration, credentials and remaining budget. The local live path cannot spend on Meta. Fake routes test the policy. No new models, subscriptions or quotas were added.
- The [dependency review](dependency-review.md) records the coordinated update and the five unresolved backend advisories. The Python audit remains open.

### Progress, persistence and review

| Area | What changed | Local check |
| --- | --- | --- |
| Live progress | The queue records `run.running` with each lease. The runner consumes custom events during a node. Source events are emitted as each page is materialized. | [Loopback API and graph tests](../backend/tests/test_incremental_review.py) observed the planner event during a blocked model call and the first source during a blocked second fetch. |
| Saved citations | Saved Markdown keeps claim and passage IDs, numbers the linked sources and lists their URLs. Source URLs come from the stored passage mapping and must pass the public URL syntax check. | The API test reads the persisted report after approval. Browser fixtures check external links and passage navigation. |
| Replay and revisions | Stable event keys separate graph steps and parallel payloads. The database assigns sequence numbers. An insert collision reloads the lease and cursor once. Terminal events commit with the final job state. | The loopback test revises and approves, checks one copy per event and reconnects with Last-Event-ID. [Quota tests](../backend/tests/test_jobs_quota.py) simulate a stale progress cursor. |
| Deadlines and cancellation | A deadline at a saved interrupt or finished graph no longer replaces the result with expiration. Pending work can still expire. Lost leases and cancellation prevent later dispatch at cooperative boundaries. | Tests cover interruption, completion, expired budgets, lease loss and cancellation after a provider call. In-flight I/O may finish before a stop takes effect. |
| Failed resume | Recovery counts consumed review decisions and retains the previous draft on failure. A failure before provider work can refund an entitlement. | Quota and durability tests cover failure before and after dispatch, preservation of a stored draft, checkpoint reopening and locking. A crash during an external request can still cause a repeated call. |
| Console | Parallel work stays active until all workers finish. Review and terminal streams close. A healthy stream carries state changes, with polling reserved for disconnections. | Console tests cover overlapping workers, hidden tabs, cursor resume and review actions. |
| Failure visibility | Saved warning codes distinguish model failure, empty extraction, rejected support and fallback. The snapshot accepts only known codes. Tracing records counts, timings and sanitized finish reasons. | Tests reject unknown warning text, drop truncated responses and distinguish a failed assessment from insufficient evidence. |

### Evidence checks

1. Record operational counts for selected passages, proposed and kept claims, verdicts and token deltas. Keep provider and page text out of warning codes.
2. Remove common navigation and form elements. Keep line boundaries, filter menu-like text and retain an adjacent antecedent when it fits verbatim. Keep at most two distinct pages per normalized host. Each batched passage includes its subquestion.
3. Reject a truncated outer response, a missing role list, or a provider length stop. Only compatible Groq GPT-OSS research and verifier deployments receive strict schema options and low reasoning effort. See [Groq structured outputs](https://console.groq.com/docs/structured-outputs) and [reasoning controls](https://console.groq.com/docs/reasoning). The injected router test verifies that these options do not leak to another deployment. Actual endpoint acceptance is unmeasured.
4. Give the planner the UTC date. Require a contiguous supporting or conflicting quote of at least 20 normalized characters in the claim's cited passage. Reject inconsistent verdict rows and check wording, order, units, amounts, negation and direction. The checks are conservative. They can reject valid paraphrases and cannot prove truth.
5. A valid empty extraction leaves the claims list empty. Older auto-generated excerpt claims remain ineligible for promotion. Unusable extraction or verification results trigger an explicit warning and skip unnecessary search and writing when there is no assessed result.
6. Reserve one source slot when a follow-up is affordable after the planned searches. Reuse the unmet subquestion and a fixed qualifier. Do not forward raw retrieved text or model rationales as search instructions. The six-source fixture reaches the fourth search exactly once.
7. Let the writer organize supported findings. Rebuild their bodies and citations from the matched claims to prevent swapped facts. A provisional answer remains visibly unverified. For model outages the report explains the missing assessment.
8. Compare every step using the same 15 scripted topics. The harness checks false support per topic, so an improvement on one case cannot hide a new error elsewhere.

### Measured results

Run `python -m evals.graph_quality` in the backend environment. To compare two runs, save the first JSON output and pass its path to the next run with `--baseline`. The [fixtures](../evals/graph_quality.py) use ten answerable questions, two of which inject a broken model response, and five negative controls. The mock verifier deliberately endorses unsupported candidates. These are tests of the application safeguards.

| Cumulative change | Correctly supported | Falsely supported | Simulated searches | Model attempts |
| --- | ---: | ---: | ---: | ---: |
| Before follow-up | 5 | 2 | 23 | 76 |
| Progress and warnings | 5 | 2 | 23 | 76 |
| Passage selection | 7 | 2 | 21 | 72 |
| JSON validation | 7 | 2 | 21 | 70 |
| Quote and claim checks | 8 | 0 | 22 | 72 |
| Stop on model failure | 8 | 0 | 20 | 67 |
| Source reservation | 8 | 0 | 20 | 67 |
| Report assembly and final regression checks | 8 | 0 | 20 | 67 |

All 15 final runs reached review. Eight of 14 proposed claims were supported. The five negative cases covered negation, wrong quantity, invented quote, unrelated facts and wrong units. The first pass incorrectly supported the invented quote and unrelated fact. The two intentional outages left no supported claim. Extraction and verification failure flags now come from graph state.

The total fell by three simulated searches and nine model attempts. No provider credits were consumed. A separate comparison ran the old and new code sequentially in the same Python environment without concurrent builds. Each had one warm-up and three repetitions of the 15 controls. Median graph time increased from 44.75 ms to 51.40 ms. The slowest sample changed from 352.45 ms to 335.01 ms. The counts above repeated in all three trials. The graph timings exclude real provider latency, persistence and SSE. The additional validation has a local cost and no end-to-end speedup is established. The strongest performance evidence is the reduced request count and the demonstrated delivery of progress before slow operations finish. Persisting progress during active runs costs additional database writes.

### Remaining work before a release

Keep the single worker. Check the open advisories and migration recovery point. Under separate deployment authorization, verify a real cold start, a paused review after restart, SSE delivery through the hosting proxy and cleanup on an actual return visit. Check Neon usage in an idle window. Do not schedule readiness probes. Live search quality and model reliability are unmeasured. Independent network isolation remains an open risk in the [risk register](RISK_REGISTER.md).

## Verification record

| Scope | Command or procedure | Result |
| --- | --- | --- |
| Python 3.13 matrix | `REQUIRE_POSTGRES_TESTS=1 PYTHON=$PWD/.venv/bin/python V1_PYTHON=$PWD/v1/.venv/bin/python bash scripts/run_offline_suites.sh` with local PostgreSQL server tools on PATH | 16 frozen V1 and 257 backend tests passed. The evaluator passed 25 of 26 and skipped the optional DeepEval constructor. All 45 deterministic fixtures across 32 cases matched. |
| Optional evaluator | `python -m unittest discover -s evals/tests -v` in the separate judge environment with telemetry and dotenv disabled | 25 passed including the dry-run constructor. The graph test requires the backend packages and ran in the main matrix. No scoring took place. |
| Graph controls | `python -m evals.graph_quality` for a fresh run. The original comparison used `--baseline` with a separate pre-change JSON file outside Git. | 15 reached review, no new false support. See the comparisons above. |
| API image | Docker build with a temporary local wheel mount and networking disabled, then a network-disabled container with SQLite and mock providers | Liveness returned 200 without creating a database. Readiness returned 200 with all three migration records and a live consumer. The published evaluation file was present. The checked-in Dockerfile was unchanged. |
| Console | `npm run lint`, `npm run typecheck`, `npm test -- --testTimeout=20000`, `npm run build`, `npm audit --audit-level=low` | All 59 tests passed. Lint, types and build passed. Zero audit findings. A command-only timeout accommodated the shared environment. |
| Browser | Chromium and Playwright using the built console and local fixture responses at 390 and 1280 pixels | Incomplete assessment warning, numbered source link, evidence navigation and page width passed at both sizes. |
| Worker | `npm run typecheck`, `npm test`, `npm audit --audit-level=low`, `wrangler deploy --dry-run` with temporary writable config | 36 tests passed. Types and packaging passed. Zero audit findings. Nothing was uploaded. |
| Maintenance | `python -m pip check`, `uv pip check` in the optional environment, `python -m compileall -q backend/app backend/scripts evals`, `bash -n scripts/run_offline_suites.sh`, `git diff --check` | Passed. The separate [Python advisory scan](dependency-review.md) returned findings. |
