# Maintaining ResearchMind

Use the [change record](IMPLEMENTATION_STATUS.md) to see what changed in [PR #20](https://github.com/sumitjadhav1703/Multi_agent_research_system/pull/20). Use the [setup guide](../README.md#getting-started) for a fresh checkout. The procedures below describe the release branch. Check the deployed revision separately before diagnosing a hosted issue.

## Where to make a change

Backend paths start at [backend/app](../backend/app/). The test column names modules under [backend/tests](../backend/tests/) unless a different directory is given.

| Change | Start here | Preserve and verify |
| --- | --- | --- |
| Startup, readiness or a cold database | `main.py`, `api/v1/deps.py` and `health.py` | Liveness never opens storage. Concurrent requests share initialization. Exercise failure and retry in `test_lifespan_resilience` and `test_health_api`. |
| Guest access or run creation | `jobs/turnstile.py`, `jobs/quota.py` and `api/v1/runs.py` | Check ownership, expiry, duplicate keys, conflicts, refunds and daily limits with `test_jobs_quota` and `test_retention`. |
| Lease, recovery or budgets | `jobs/consumer.py`, `lease.py`, `executor.py` and `persist.py` | Keep one consumer. Count attempts across retries and active time across review. Exercise lease loss, restart and resume with `test_postgres_durability` and `test_incremental_review`. |
| Schema or expiry | `db/models.py`, `db/migrate.py`, [SQL migrations](../backend/migrations/) and `jobs/retention.py` | Add a new numbered migration. Preserve existing markers. Test old rows, rollback and reapply. Check visibility separately from later deletion. See [0003](migration-0003.md). |
| Provider, model or retry policy | `core/config.py`, `providers/client.py` and `router_factory.py` | Check [.env.example](../.env.example) and [Render](../render.yaml) together. Exercise transient and permanent failures and exhausted budgets with `test_model_client`, `test_config` and `test_router_factory`. |
| Planning, verification or review | `graph/builder.py`, `nodes.py`, `model_io.py` and `prompts.py` | Follow each edge through the review interrupt. Check empty claims, conflicting evidence, bad JSON and revision limits with `test_graph_workflow`, `test_citations` and the [scripted controls](review-followup.md). |
| Search or page fetch | `research/retrieval.py`, `evidence.py`, `fetch.py` and `security/egress_fetch.py` | Keep source, request and time limits. Run `test_retrieval` and `test_egress_fetch`. Do not send live search requests during local checks. |
| Progress, reconnect or console | `api/v1/stream.py`, `snapshot.py` and [frontend/src](../frontend/src/) | Preserve event order, replay and safe display. Run `test_sse_stream`, `test_incremental_review` and frontend tests, types, lint and build. |
| Worker tools | [Worker source](../mcp-server/src/) and `api/v1/mcp_reads.py` | Keep the API responsible for authorization and quota. Run `test_mcp_reads` and [Worker checks](../mcp-server/README.md#local-checks). |

## Example change across layers

For a new warning shown after reconnect, start with a failing test in `test_incremental_review.py`. Follow the event from the graph through `jobs/persist.py` to its stored event. Add only the stable code to `_WARNING_CODES` in [snapshot.py](../backend/app/api/v1/snapshot.py). Keep page text, URLs and raw provider errors out of public warnings.

Check `ArtifactSnapshot.warnings` in [types.ts](../frontend/src/api/types.ts) and the `WARNING_TEXT` mapping in [runView.ts](../frontend/src/domain/runView.ts). Verify one message after replay, no leaked text, and safe handling of an older snapshot without warnings. Run the two affected suites before the full [test matrix](TEST_INVENTORY.md).

## Troubleshooting without spending quota

- **Live responds but readiness fails.** Check the configured database scheme, initialization state and consumer first. A later storage request can retry after backoff. Avoid scheduled pings.
- **Progress stalls.** Compare the last event ID with saved sequence numbers in a local test. Check for a review pause, an expired lease or a disconnected client before submitting again. Replay the same create key and topic if the original response was lost.
- **No claims appear.** Check extraction warnings, source coverage and quote matching. Empty extraction is a valid outcome. Compare [failure cases](evals/failure-analysis.md) before adjusting prompts.
- **A run disappears.** Check guest ownership and age first. Reads can hide expired data while rows still exist. Do not run manual cleanup to debug visibility.
- **Unexpected model usage.** Compare reservations with the usage ledger. A crash can leave a reserved attempt. Avoid retrying live calls to diagnose accounting.

## Which documents to update

1. Update the [README](../README.md) for user-facing behavior and [AGENTS.md](../AGENTS.md) for project conventions. Add a short entry to the [change record](IMPLEMENTATION_STATUS.md) with the revision, behavior, affected files, evidence and unresolved work.
2. Record changes to [architecture](ADR/0001-approved-architecture.md), [routing](ADR/0002-provider-routing.md), [graph](ADR/0003-langgraph-evidence-graph.md), [persistence](ADR/0004-queue-and-persistence.md) or [MCP](ADR/0006-cloudflare-mcp.md) in the relevant decision record. Keep dated decisions readable. Update the matching [engineering chapter](engineering-story/README.md).
3. Update [test expectations](TEST_INVENTORY.md), [dataset guidance](evals/DATASET_CARD.md) and [results](evals/RESULTS.md) only with reproducible evidence. Preserve the published judge snapshot until an authorized evaluation replaces it.
4. Track remaining [bugs](BUG_INVENTORY.md), [risks](RISK_REGISTER.md) and [dependencies](dependency-review.md). For releases, record migration checks, rollback targets and the [deployment decision](deployment-report.md). Green CI alone cannot authorize a merge.

The [original design](RESEARCHMIND_2_0_SOURCE_OF_TRUTH.md), [V1 baseline](BASELINE_REPORT.md), [bug bash](BUG_BASH_LOG.md), [repair plan](repair-plan.md) and [initial reliability review](reliability-review.md) explain earlier trade-offs. Preserve their measurements when adding new ones.
