# ADR 0001 — Approved ResearchMind 2.0 Architecture

- **Status:** Accepted and implemented, with the amendments below
- **Date:** 2026-11-07  
- **Deciders:** Project owner (approved source-of-truth plan); Gate 0 audit records acceptance into this repository  
- **Original plan:** [`docs/RESEARCHMIND_2_0_SOURCE_OF_TRUTH.md`](../RESEARCHMIND_2_0_SOURCE_OF_TRUTH.md)
- **Execution status:** [`docs/IMPLEMENTATION_STATUS.md`](../IMPLEMENTATION_STATUS.md)

---

## Context

The live repository at commit `f1881b9` is **ResearchMind V1**: a Streamlit + LangChain/Groq sequential pipeline (Search → Read → Write → Critic) with Tavily search, bounded HTML scrape, in-memory resume, mocked offline tests, and a Streamlit Community Cloud deploy.

The approved V2 blueprint requires a production-style student demo with durable jobs, multi-provider routing, evidence-linked research, React UI, evaluation, remote MCP, and public deployability — without claiming production SLAs or inventing metrics.

Gate 0 confirmed: **no application V2 implementation exists yet**. Kit documents and agent definitions were copied into the repo for orchestration; V1 source remains intact.

---

## Decision

Adopt the architecture in `docs/RESEARCHMIND_2_0_SOURCE_OF_TRUTH.md` without simplifying away required components:

1. **Preserve V1** as baseline (Streamlit path remains runnable) until V2 milestones pass their gates.  
2. **Backend:** FastAPI + LangGraph (max two parallel research workers) + LiteLLM **SDK Router** (no separate Proxy until measured need).  
3. **Persistence:** Neon PostgreSQL for jobs, events, quotas/idempotency, evidence, and LangGraph checkpoints (`langgraph-checkpoint-postgres` / `AsyncPostgresSaver`).  
4. **Execution model:** One Render Web Service, `WEB_CONCURRENCY=1`, one bounded Postgres queue consumer initialized on first storage access (`FOR UPDATE SKIP LOCKED`), no FastAPI `BackgroundTasks` as durable work; no Redis/pgvector in v1 of V2.
5. **Quotas:** Atomic one-run per account/issued guest identity; global concurrency/daily caps; durable per-run budgets. See ADR 0002 for the approved production exception.
6. **Frontend:** React + TypeScript + Vite Research Console; REST commands + fetch-based SSE with replay; no WebSockets/webhooks in first release.  
7. **Evaluation:** DeepEval for controlled benchmarks only, paired with deterministic citation/SSRF/quota checks.  
8. **MCP:** Thin authenticated Cloudflare Worker (Streamable HTTP) forwarding to FastAPI; no duplicated graph logic.  
9. **Deploy topology:** Render (API) + Neon + Vercel (SPA) + Cloudflare (MCP). Public URL is definition-of-done.
10. **Honesty:** No claims of exactly-once LLM execution or “production-ready”; document limits.

---

## Consequences

### Positive

- Clear milestone sequence and non-negotiable stack choices for subagents.  
- V1 remains a measurable baseline and fallback UX.  
- Security/cost controls are designed before public V2 traffic.

### Negative / costs

- Larger delivery surface than polishing Streamlit alone.  
- Free-tier provider and hosting limits will constrain concurrency and may require documented partial failures.  
- Parent must enforce file ownership and ≤2 write subagents to avoid integration thrash.

### Follow-on decisions

The original Gate 0 approved architecture. Implementation history and the distinct production approval gate are in the [change record](../IMPLEMENTATION_STATUS.md).

- [0002](0002-provider-routing.md) defines the free role routes and production exception.
- [0003](0003-langgraph-evidence-graph.md) bounds retrieval and review.
- [0004](0004-queue-and-persistence.md) owns leases, durable execution and replay. See [streaming](../engineering-story/streaming-and-parallel-execution.md) for the client protocol.
- [0006](0006-cloudflare-mcp.md) keeps the Worker stateless. Hosting choices are in the [deployment record](../deployment-report.md). The originally reserved 0005 was never published.

Use the [maintenance guide](../MAINTENANCE.md) to find code and regression tests for each decision.
