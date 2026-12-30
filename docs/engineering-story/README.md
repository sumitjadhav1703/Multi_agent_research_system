# ResearchMind 2.0 — Engineering Story

Start with the [maintenance guide](../MAINTENANCE.md) for change procedures. These chapters describe reliability changes in `d771f10` and PostgreSQL coverage in `d68c4f3`. The [offline verification record](../review-followup.md) covers this code. Hosted URLs, provider probes and plan limits describe earlier observations. Verify the deployed revision before citing them for a release.

**Original design:** [`../RESEARCHMIND_2_0_SOURCE_OF_TRUTH.md`](../RESEARCHMIND_2_0_SOURCE_OF_TRUTH.md)\
**Implementation history:** [`../IMPLEMENTATION_STATUS.md`](../IMPLEMENTATION_STATUS.md)\
**Earlier deployment:** [`../deployment-report.md`](../deployment-report.md)

This folder is the portfolio engineering narrative for ResearchMind. It explains what V1 was, what bottlenecks the code actually had, why V2 was designed the way it was, what is implemented versus planned, and which metrics remain unmeasured.

**Rules used throughout:** no fabricated benchmarks; planned work is never described as shipped; every major claim is tagged with an implementation status.

### Status vocabulary

| Tag | Meaning |
|---|---|
| **IMPLEMENTED** | Present in the repository |
| **VERIFIED** | Covered by automated tests or a recorded offline/live check |
| **PARTIALLY IMPLEMENTED** | Code exists; requirements remain |
| **PLANNED** | Approved architecture, not built (or not finished) |
| **EXPERIMENTAL** | Being evaluated |
| **NOT IMPLEMENTED** | Absent |
| **DEFERRED** | Deliberately postponed |
| **NOT MEASURED** | No recorded metric yet |

---

## 1. Project overview

ResearchMind turns a research question into an evidence-linked draft. The original product (V1) was a Streamlit workspace with a sequential Search → Reader → Writer → Critic pipeline on Groq + Tavily. ResearchMind 2.0 keeps that V1 tree (now under `v1/`, not deployed) as a frozen baseline (`v1-baseline`) and adds a deployable FastAPI + LangGraph + Neon + React + Cloudflare MCP stack beside it.

**Engineering objective (not “connect agents”):** demonstrate measurable improvements in research quality, retrieval performance, reliability, execution time, resource use, and inference cost — under a student-demo budget with free primary and fallback routes and one restricted paid exception.

### Live public URLs (Singapore)

| Surface | URL | Status |
|---|---|---|
| Research Console | https://researchmind-console.vercel.app | Previously served the HTML shell. Release revision unverified. |
| API | https://researchmind-api-sg.onrender.com | Previously responded to readiness. Release revision unverified. |
| MCP Worker | https://researchmind-mcp.jadhavsumit534.workers.dev | Documented deployed forwarder |
| Neon | `aws-ap-southeast-1` project `lively-star-88380432` | Wired as API `DATABASE_URL` |

Cold-start latency, RSS, hosted research-run p95, and any V1 versus V2 quality scores are **NOT MEASURED**. DeepEval scores exist only for hand-built fixtures (2026-11-09).

---

## 2. Original implementation (V1)

| Layer | Behavior | Evidence |
|---|---|---|
| UI | Streamlit (`v1/app.py`), session-scoped state | `v1/app.py` |
| Orchestration | Sequential `search → reader → writer → critic` | `v1/pipeline.py` `STAGES`, `run_research_pipeline` |
| Models | Single Groq `openai/gpt-oss-20b` for every stage | `v1/agents.py` `build_llm` |
| Search | Tavily, `max_results=5` | `v1/tools.py` `web_search` |
| Reading | Prompted to scrape **one** HTML URL; no PDF | `v1/agents.py` `build_reader_agent`; `v1/tools.py` `scrape_url` |
| Critic | Same-model review; not passage-grounded verification | `v1/agents.py` critic prompt |
| Recovery | `PipelinePaused` + manual Resume; in-memory / Streamlit session | `v1/pipeline.py`, `v1/app.py` |
| Tests | 16 offline unittest cases; providers mocked | `v1/tests/`, `.github/workflows/tests.yml` |

V1 is frozen at tag `v1-baseline` → `f1881b9`. See [`../BASELINE_REPORT.md`](../BASELINE_REPORT.md).

### Original architecture

```mermaid
flowchart TD
  User[Browser] --> ST[Streamlit v1/app.py]
  ST --> Pipe[pipeline.run_research_pipeline]
  Pipe --> S[search agent]
  Pipe --> R[reader agent]
  Pipe --> W[writer chain]
  Pipe --> C[critic chain]
  S --> Tavily[Tavily ≤5 results]
  R --> Scrape[scrape_url one HTML page]
  S --> Groq[ChatGroq gpt-oss-20b]
  R --> Groq
  W --> Groq
  C --> Groq
  Pipe --> Mem[In-memory / session_state]
```

All nodes above are **IMPLEMENTED** in V1. None of the V2 durable/job/SSE pieces exist on this path.

---

## 3. Why the architecture had to evolve

Source-backed bottlenecks (details in [`bottleneck-analysis.md`](bottleneck-analysis.md)):

1. Sequential wall-clock latency (sum of four stages).
2. One deep source → weak evidence grounding.
3. Session-only state → restart/session loss.
4. Single provider → shared free-tier 429s with no approved failover.
5. Critic ≠ claim verification against stored passages.
6. Streamlit UX unsuitable as a multi-screen research workspace with replayable progress.
7. No server-side one-use quota for a public demo.
8. No evaluation harness separating fixture checks from LLM-as-judge scores.

---

## 4. ResearchMind 2.0 target architecture

```mermaid
flowchart LR
  Console[React Console<br/>IMPLEMENTED] -->|REST + SSE| API[FastAPI Render SG<br/>IMPLEMENTED]
  MCP[Cloudflare MCP Worker<br/>IMPLEMENTED] -->|Bearer forward| API
  API --> Neon[(Neon Postgres<br/>IMPLEMENTED)]
  API --> Graph[LangGraph ≤2 workers<br/>IMPLEMENTED]
  Graph --> Router[LiteLLM free allowlist<br/>IMPLEMENTED]
  Graph --> Search[Tavily + public-web fetch<br/>IMPLEMENTED]
  Eval[DeepEval offline harness<br/>PARTIALLY] -.->|not on request path| Graph
  OTEL[OTEL export<br/>PARTIALLY] -.-> API
```

| Component | Status |
|---|---|
| FastAPI + health/CORS | IMPLEMENTED · VERIFIED |
| LiteLLM SDK Router, free routes first | IMPLEMENTED · VERIFIED (mock); live partial |
| LangGraph evidence graph | IMPLEMENTED · VERIFIED |
| Postgres jobs/quotas/events/checkpoints | IMPLEMENTED · VERIFIED (local Postgres, see the migration guide for production checks) |
| SSE replay + React console | IMPLEMENTED · VERIFIED (unit) |
| Thin MCP Worker | IMPLEMENTED · VERIFIED offline |
| DeepEval scored comparison | PARTIALLY (harness + fixture-only judge run; V1/V2 comparison NOT MEASURED) |
| OpenTelemetry collector path | PARTIALLY (code + redaction; export default off) |
| PDF parsing / pgvector / WebSockets / MCP OAuth | DEFERRED / PLANNED |
| SSRF egress proxy | PLANNED (residual risk open) |

### Research execution pipeline (implemented bounds)

```mermaid
flowchart TD
  Q[Research question] --> V[validate]
  V --> P[plan ≤3 subquestions]
  P --> Sch[schedule Send ≤2 workers]
  Sch --> W1[worker]
  Sch --> W2[worker]
  W1 --> M[merge / dedupe]
  W2 --> M
  M --> E[extract claims]
  E --> Ver[verify against passages]
  Ver --> G{evidence gate}
  G -->|one retry| Sch
  G --> Write[write report]
  Write --> Cit[citation check]
  Cit --> HR{human review interrupt}
  HR -->|approve| Done[complete]
  HR -->|revise ×1| Write
  HR -->|reject| Rejected[rejected]
```

Ceilings live in `backend/app/graph/limits.py` (`GraphLimits`): ≤3 subquestions, ≤2 workers, ≤6 sources, ≤4 searches, 1 evidence retry, 1 revision, PDF off.

### Infrastructure deployment

```mermaid
flowchart TB
  subgraph client [Clients]
    Browser[Browser]
    ExtAI[External AI / MCP client]
  end
  Browser --> Vercel[Vercel sin1 console]
  ExtAI --> CF[Cloudflare Worker MCP]
  Vercel -->|HTTPS REST/SSE| Render[Render Free singapore API]
  CF --> Render
  Render --> NeonSG[Neon aws-ap-southeast-1]
  Render --> Providers[Groq / OpenRouter / NVIDIA NIM / Meta Muse last resort / Tavily]
```

---

## 5. Main engineering decisions

| Decision | Why | Doc |
|---|---|---|
| LiteLLM **SDK Router inside FastAPI**, not Proxy | Avoid second process/RAM on Render Free | [`architecture-and-decisions.md`](architecture-and-decisions.md), ADR 0002 |
| Free role aliases with one gated Meta exception | Student budget; no silent top-up | [`provider-routing-and-failover.md`](provider-routing-and-failover.md) |
| LangGraph `Send` ≤2 workers | Bounded parallelism without thrashing free quotas | [`research-pipeline-and-agent-architecture.md`](research-pipeline-and-agent-architecture.md) |
| Neon + in-process queue consumer | Durable jobs without paid Redis/worker | [`deployment-and-infrastructure.md`](deployment-and-infrastructure.md), ADR 0004 |
| SSE + REST, not WebSockets | Replayable progress; one-way updates enough | [`streaming-and-parallel-execution.md`](streaming-and-parallel-execution.md) |
| DeepEval offline only | Eval cost ≠ every public request | [`evaluation-strategy.md`](evaluation-strategy.md) |
| Thin MCP Worker | Edge auth/limits; graph stays in FastAPI | [`provider-and-mcp-integration.md`](provider-and-mcp-integration.md) |
| No pgvector in first release | Per-run evidence store, not a corpus RAG product | [`retrieval-and-evidence-engine.md`](retrieval-and-evidence-engine.md) |

---

## 6. Optimization experiments and evaluation

Experiment register: [`optimization-and-experiments.md`](optimization-and-experiments.md).  
Most experiments remain **PLANNED** or **NOT MEASURED**. The default deterministic check exercises 45 synthetic fixtures covering all 32 cases. The historical 20 fixtures span seven distinct cases. A 2026-11-09 offline judge run scored the 20 fixtures only (Meta Muse; faithfulness 0.925); V1 versus V2 scores are **NOT MEASURED** ([`../evals/RESULTS.md`](../evals/RESULTS.md)).

---

## 7. Deployment architecture (honest)

Profile A (approved): one Render Free Docker web service (`WEB_CONCURRENCY=1`), Neon Postgres, Vercel static console (`/app`, landing at `/`), Cloudflare Workers MCP. Jobs and checkpoints live in Neon; the container filesystem is ephemeral. Render Free spins down after ~15 minutes idle and wakes in ~1 minute ([Render free docs](https://render.com/docs/free), verified 2026-11-08).

---

## 8. Verification at `d68c4f3`

The four suites below passed 368 tests. The evaluator separately passed 25 tests with one optional skip. All 45 synthetic fixtures matched. See [benchmarking](benchmarking-and-performance.md) for context and [migration 0003](../migration-0003.md) for recovery steps.

| Area | Status |
|---|---|
| V1 baseline frozen | VERIFIED offline (16 tests) |
| V2 backend | IMPLEMENTED · VERIFIED offline (257 backend tests including disposable PostgreSQL) |
| React console | IMPLEMENTED · VERIFIED (59 unit tests + build) |
| MCP Worker | IMPLEMENTED · VERIFIED (36 tests + dry run) |
| Singapore public stack | Previous deployment documented, release revision unverified |
| End-to-end live research quality scores (V1 or V2) | NOT MEASURED |
| Cold-start / RSS / cost USD | NOT MEASURED |
| SSRF fully closed | NOT IMPLEMENTED (residual) |

---

## 9. Document index

| # | Document | Focus |
|---|---|---|
| A | [README.md](README.md) | This overview |
| B | [architecture-and-decisions.md](architecture-and-decisions.md) | Technology selection ADRs |
| C | [bottleneck-analysis.md](bottleneck-analysis.md) | V1 bottlenecks with evidence |
| D | [research-pipeline-and-agent-architecture.md](research-pipeline-and-agent-architecture.md) | LangGraph workflow |
| E | [provider-routing-and-failover.md](provider-routing-and-failover.md) | LiteLLM multi-provider |
| F | [retrieval-and-evidence-engine.md](retrieval-and-evidence-engine.md) | Search, evidence, claims |
| G | [frontend-and-user-experience.md](frontend-and-user-experience.md) | React console vs Streamlit |
| H | [streaming-and-parallel-execution.md](streaming-and-parallel-execution.md) | SSE, workers, events |
| I | [provider-and-mcp-integration.md](provider-and-mcp-integration.md) | Remote MCP |
| J | [evaluation-strategy.md](evaluation-strategy.md) | DeepEval + deterministic metrics |
| K | [benchmarking-and-performance.md](benchmarking-and-performance.md) | Reproducible measurement |
| L | [cost-and-resource-optimization.md](cost-and-resource-optimization.md) | Student budget |
| M | [deployment-and-infrastructure.md](deployment-and-infrastructure.md) | Render / Neon / Vercel / Docker |
| N | [security-and-abuse-prevention.md](security-and-abuse-prevention.md) | Quotas, SSRF, injection |
| O | [observability-and-operations.md](observability-and-operations.md) | Logs, traces, ops |
| P | [optimization-and-experiments.md](optimization-and-experiments.md) | Experiment register |
| Q | [resume-and-portfolio-evidence.md](resume-and-portfolio-evidence.md) | Recruiter-safe claims |

Related ADRs: [`../ADR/`](../ADR/). Risk register: [`../RISK_REGISTER.md`](../RISK_REGISTER.md).

---

## 10. What this portfolio should prove

Anyone reviewing ResearchMind should leave knowing:

- V1 was a working sequential Streamlit research demo with real SSRF-aware fetch and resume UX.
- V2 was engineered for durable jobs, free-first multi-provider routing, evidence-linked reports, SSE visibility, guest abuse controls, and a public Singapore deploy — **without** claiming production SLA, closed SSRF, or unmeasured quality wins.
