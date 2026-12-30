# ADR 0003 — Bounded LangGraph evidence graph

- **Status:** Accepted for Milestone 2 implementation. Updated for the reliability release.
- **Date:** 2026-11-07
- **Related:** ADR 0001, ADR 0002, source-of-truth §5, implementation plan Milestone 2

## Decision

Implement the research workflow as one LangGraph `StateGraph` in `backend/app/graph/` with these bounds:

- Planner output is clamped to 3 subquestions.
- Fan-out uses `Send`, and each scheduling step emits at most 2 workers.
- Workers return isolated results. A merge node dedupes by canonical URL and content hash.
- Search and HTML fetch go through a port. The backend owns Tavily retrieval, HTML parsing and checked outbound connections. It runs independently of the frozen V1 tools.
- Retrieved text is untrusted data inside explicit delimiters. It cannot select tools. The worker tool set is the fixed search/fetch port.
- Claim status `supported` or `contradictory` is kept only when the evidence id resolves to a stored passage. `supported` also requires term overlap with that quote. Deterministic citation checks run again before human review.
- Evidence gaps can trigger one follow-up with a free source slot and remaining budget. Empty extraction leaves the claim list empty.
- Human review uses `interrupt`. Approve, reject, or one revise are accepted. A second revision request at the limit returns to review with a warning.
- The compiled graph uses `InMemorySaver` unless a Postgres checkpointer is supplied. Durable checkpoints are ADR 0004. `build_checkpointer("postgres")` fails closed until `open_postgres_checkpointer` holds the connection.
- The executor persists custom graph events incrementally. SSE readers can replay committed events while a provider call is still in progress.
- PDF bytes are not parsed. A PDF URL is recorded as snippet-only.
- Structured requests use strict schemas only on supported Groq deployments for extraction and verification. Validate output locally on every route.

## Consequences

- Control-flow ceilings are testable without a network or provider quota.
- A paused review survives restart with the PostgreSQL saver. Local in-memory checkpoints are lost on restart. A provider call interrupted mid-node can run again.
- Reports say "evidence assessed." They do not claim an absolute fact-check.

## Regression checks

The earlier Gemini routing and V1 fetch path have been retired. See [routing](0002-provider-routing.md) and [persistence](0004-queue-and-persistence.md). Before changing prompts, passage ranking or graph edges, run the [scripted controls](../review-followup.md) and [focused tests](../MAINTENANCE.md). Compare false support as well as total support. Verify that the review pause preserves the remaining budget.
