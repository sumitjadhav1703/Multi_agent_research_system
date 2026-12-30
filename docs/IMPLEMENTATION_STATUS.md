# ResearchMind 2.0 — Implementation Status

## Reliability release change record

| Revision | Change and reason | Verification |
| --- | --- | --- |
| [d771f10](https://github.com/sumitjadhav1703/Multi_agent_research_system/commit/d771f10cbae24b2e6ee7214232cf2dfb951747b9) | Replaced idle database polling with request-driven startup and cleanup. Persisted execution budgets, tightened fallback rules, streamed in-progress events and improved evidence checks, console recovery and Worker reads. | [Review evidence](review-followup.md), [dependency findings](dependency-review.md) and [file-by-file diff](https://github.com/sumitjadhav1703/Multi_agent_research_system/compare/4bd3524...d771f10) |
| [d68c4f3](https://github.com/sumitjadhav1703/Multi_agent_research_system/commit/d68c4f35f07e6933f970070afd5fc757de5ab483) | Extended the existing [PostgreSQL test](../backend/tests/test_postgres_durability.py) to restart the server and verify legacy drafts, events, usage and counters. No runtime change. | [Push](https://github.com/sumitjadhav1703/Multi_agent_research_system/actions/runs/52587912131) and [PR](https://github.com/sumitjadhav1703/Multi_agent_research_system/actions/runs/52587976846) each passed six jobs. See [test counts](TEST_INVENTORY.md). |
| Documentation follow-up | Added the [maintenance guide](MAINTENANCE.md), corrected setup instructions and separated historical evidence from release procedures. | Check the current [draft PR results](https://github.com/sumitjadhav1703/Multi_agent_research_system/pull/20/checks) before release. |

**Release decision at preflight** — Hold for dependency review, recovery safeguards and explicit approval. See the [deployment plan](deployment-report.md). No production timings or deployed versions were verified for these commits.

## Current repository behavior

The changes below describe the code in this checkout. Hosted behavior still needs verification after deployment.

- The first database-backed request initializes storage, migrations, checkpoints and the consumer. Liveness and documentation requests leave the database asleep. Concurrent requests share initialization. After an error the next eligible request retries with backoff.
- An empty queue waits for work without polling. Pending leases and delayed jobs can schedule a recovery wake. The Worker has no scheduled ping.
- With retention enabled, API reads exclude terminal jobs created more than two days ago and reviews idle longer than two days by default. Active jobs are exempt. Cleanup runs in bounded batches on database-backed requests, so physical deletion may happen later.
- Each provider attempt counts against the run budget. Only a production research role can make a paid Meta call after both free routes fail transiently, subject to the explicit switch, key, approved ID and remaining budget. The offline judge has separate controls.
- The deterministic check now exercises all 32 golden cases with 45 synthetic fixtures. The published judge results still refer to the historical 20 fixtures. See [evaluation guidance](evals/DATASET_CARD.md).
- The [follow-up review](review-followup.md) covers incremental progress during slow calls, the migration, dependency findings and 15 additional scripted graph cases. New runs leave the claim list empty when extraction produces no claims. The historical excerpt seeding described below applies to earlier versions only.

## Historical handoff from 2026-11-10
**Git:** `main` is the deployed Singapore stack; audit hardening is on `fix/audit-hardening` — clone from `https://github.com/sumitjadhav1703/Multi_agent_research_system.git`  
**Gate at handoff:** **First-release SoT gaps closed or residual-documented; whole-project offline matrix green; live Singapore smoke + bug bash recorded.** Neon `aws-ap-southeast-1`, Render `singapore` API, Vercel console `sin1`, MCP Worker live. Retention env set on Render. Not “production-ready.”

> **Reading guide (2026-11-10):** the follow-ups and milestone sections below are dated records of what was true when written (test counts, file names, "no public URL", `tools.py`, `requirements-fetch.txt`, 2026-11-07 eval note). Where a later change superseded a statement, a "(superseded ...)" note says so. For current behavior see the summary above, [`README.md`](../README.md), [`deployment-report.md`](deployment-report.md), and [`TEST_INVENTORY.md`](TEST_INVENTORY.md).

### Follow-up: audit hardening (2026-11-10, fix/audit-hardening)

- **State at handoff:** backend no longer imports root `tools.py`; scraping is `backend/app/research/fetch.py` (overall read deadline). `backend/requirements-fetch.txt` deleted; bs4/soupsieve/tavily-python are in `backend/requirements.txt`; langchain is not in the API image. V1 moved unchanged into `v1/` (run tests with `cd v1 && python -m unittest discover -s tests`), tested in CI job `v1`.
- `gemini/gemini-2.0-flash` and `mock/free-model` removed from the default/production allowlist. Meta last resort only with `META_LAST_RESORT_ENABLED=true` + key + allowlisted model.
- Graph: round-robin passages (follow-up evidence read), retry needs a free source slot, empty content falls back, wall-clock enforced between steps (`expired` / `wall_clock`), revise at limit returns to review.
- Jobs: review resume resets attempts, conditional cancel/review UPDATEs, periodic recovery, background DB-init retry, consumer wake + `QUEUE_IDLE_POLL_SECONDS=300`, lost lease stops graph, SSE off event loop (15 min cap), Turnstile without `remoteip` plus hostname check. Migration `0002` (usage_ledger identity index, duplicate indexes dropped).
- `/health/ready` returns only `status`, `database`, `use_mock_provider`. Eval summary single source `docs/evals/published-summary.json`. `render.yaml`: `autoDeployTrigger: commit`, service `researchmind-api-sg`, duplicate static console removed; Docker `HEALTHCHECK` removed.
- Keep-awake is the Cloudflare Worker cron `*/10` in `mcp-server`; `keep-api-awake.yml` is manual only.
- Frontend: Tailwind removed, EvaluationPage lazy-loaded (main chunk 848 to 485 KB), revise button hidden after one revision, `src_*` citations route to `?source=`.
- Suites: V1 16, backend 224, evals 15, frontend 47, MCP 31. R04 SSRF stays OPEN (no egress proxy). See [`BUG_INVENTORY.md`](BUG_INVENTORY.md).

### Follow-up: wipe-ready handoff (2026-11-10, evening)

- **Git:** `main` is the resume surface. Local `.env` is **not** in git — recreate secrets from Render / Vercel / Neon / Cloudflare after clone.
- **Shipped since delta:** Live drawer horizontal-overflow CSS; Report export markdown + print document CSS; list-price cost estimate (`backend/app/cost_estimate.py` → ledger + `/me/usage` + Usage UI); Usage page ledger meters; CI/Vercel typecheck fix for `ReportPage.test.ts` (`793f792`); debug instrumentation removed (`409ce58`).
- **Deploy:** Vercel production READY for typecheck-fix commit; API/console/MCP continue on Singapore URLs via git auto-deploy.
- **Cleanup:** remote `cursor/fix-empty-report-answer-8a03` deleted (already merged via PR #14/#15; tip was duplicate patch of `66d911d`).
- **Still open:** BI-P1-6 providers, BI-P2-7/8/16/18/19, R04/R10/R12, MCP OAuth.

### Follow-up: post-merge delta bug check (2026-11-10)

- **Scope:** Offline + discovery gates; LangGraph edge re-verify; audit provisional/passage/Meta/eval upstream only; fix clear new P0/P1 only.
- **Offline:** `RUN_NODE_SUITES=1 bash scripts/run_offline_suites.sh` — V1 16; backend 179 OK (1 skipped); evals 14; frontend vitest 36; MCP 29. Discovery p1/p2 + graph workflow 25 OK; frontend discovery 3 OK.
- **Graph:** Connected after provisional/passage changes; no new orphan/dead-end; no new graph P0/P1.
- **New fix:** BI-P1-20 Evaluation chart honesty (judge means ≠ fixture runs) + EvalSnapshotPanel error/skipped labels. Regression `EvaluationPage.discovery.test.tsx`.
- **Live smoke:** API live/ready 200; console `/` `/app` 200; MCP unauth 401. No Turnstile consume.
- **Still open:** BI-P1-6, BI-P2-7/8/16/18/19, R04/R10/R12, MCP OAuth. Register: [`docs/BUG_INVENTORY.md`](BUG_INVENTORY.md).

### Follow-up: bug fix wave (2026-11-09, late)

- **Fixed P1:** BI-P1-1 wall-clock, BI-P1-2 event ids / `review.resumed`, BI-P1-3 SSE retry, BI-P1-4 retention terminals only, BI-P1-5 active slot excludes `review_required`.
- **Fixed P2:** search_calls on failure, job status `rejected`, prompt delimiters, guest clearToken, stop_reason banner, Turnstile reset, idempotency while starting, MCP wrangler API base → SG.
- **Residuals left open:** BI-P1-6 providers, BI-P2-7/8 retry+lease race, BI-P2-16 forwarded-ips, BI-P2-18 ready/consumer, BI-P2-19 allowlist oracle, R04/R10/R12, MCP OAuth.
- **Offline after fixes:** `RUN_NODE_SUITES=1 bash scripts/run_offline_suites.sh` — V1 16; backend 154 OK (1 skipped); evals 14; deterministic 20/20; frontend vitest 36; MCP 29. Discovery tests promoted to hard gates.
- **Live:** health live/ready 200; later commits on `main` redeployed via git (Vercel/Render/MCP Actions). Register: [`docs/BUG_INVENTORY.md`](BUG_INVENTORY.md).

### Follow-up: find-only bug audit (2026-11-09, evening)

- **Scope:** Inventory only (later fixed in the wave above).
- **Register:** [`docs/BUG_INVENTORY.md`](BUG_INVENTORY.md).

### Follow-up: remaining-SoT + whole-project test plan (2026-11-09)

- **SSRF:** in-process egress-style IP dial in `backend/app/security/egress_fetch.py`; R04 remains **partial** (no separate egress proxy).
- **Lifespan wake resilience:** DB/checkpointer/retention/consumer failures no longer kill Uvicorn; `/health/live` stays up; `/health/ready` follows DB. Tests in `backend/tests/test_lifespan_resilience.py`.
- **Retention on Render:** `DATA_RETENTION_*` env vars applied to `researchmind-api-sg` (deploy `dep-dbocmqrm8hqs7386s740` live).
- **Capability matrix:** `backend/scripts/live_capability_matrix.py` run 2026-11-09 — all roles failed with `all_providers_unavailable`; raw Gemini → HTTP **503**. Documented, not pretended green.
- **DeepEval:** Meta Muse Spark contributor full fixture judge published (20 runs / 80 scores / 0 errors; faithfulness 0.925, answer relevancy 0.700). Surfaced on README, landing hero footer, Evaluation page, and Evidence empty-state snapshot. Not a V1/V2 comparison.
- **Offline matrix:** `scripts/run_offline_suites.sh` — V1 16 OK; backend 142 OK (1 skipped Postgres durability); evals 14 OK; deterministic 20/20. Frontend vitest 18/18, build OK, eslint OK after `globals` install. MCP vitest 29/29.
- **Bug bash:** `docs/BUG_BASH_LOG.md` — no open P0; Gemini 503 is external P1 ops.
- **Security review:** PASS WITH CONDITIONS (R04 partial, Free sleep, no MCP OAuth). Markdown image allowlist fixed post-review.
- **Test inventory:** `docs/TEST_INVENTORY.md` + `scripts/run_offline_suites.sh`.

### Follow-up: 2-day data retention

- **IMPLEMENTED:** `backend/app/jobs/retention.py` purges research jobs older than `DATA_RETENTION_DAYS` (default **2**). Orphan guest identities are removed only after `expires_at` (preserves unexpired Turnstile tokens). Periodic retention runs inside `QueueConsumer`; a best-effort pass may also run in the background DB-init task (never on the critical path that blocks `/docs`). Failed purge passes still advance the consumer schedule so retries are not every poll tick.
- **Does not delete** `quota_guard`. Postgres LangGraph checkpoint cleanup is best-effort by `thread_id`.
- **Env on Render:** set 2026-11-09 (`DATA_RETENTION_ENABLED=true`, days=2, interval=3600, batch=100).

### Follow-up: API cold-start / `/docs` hang (2026-11-08)

- **Symptom:** `https://researchmind-api-sg.onrender.com/docs` (and all routes) timed out with **0 bytes** for 90–180s. TLS to the Render edge succeeded; no app logs were emitted until a manual redeploy.
- **Dissection (not a classic git-bisect app crash):** Last successful cold start was `56b2f4d` / retention merge era; startup completed in logs. After Free spin-down (~15 min idle), wake requests hung at the edge with **no container logs**. Manual `trigger_deploy` brought the service back; `/docs` and `/openapi.json` returned **200**.
- **Root hardenings (two layers):**
  1. **Do not block Uvicorn bind on Neon.** FastAPI lifespan yields after non-DB setup; migrations, checkpointer, lease recovery, optional retention pass, and queue consumer run in a background `asyncio` task (`to_thread` for sync SQLAlchemy). `/docs`, `/`, and `/health/live` stay up while `database: starting` (ready → 503). Postgres `connect_timeout=10`, checkpointer `wait_for` 30s, `HEAD /` + `HEAD /health/live` accepted.
  2. **Reduce Free spin-down.** `.github/workflows/keep-api-awake.yml` pings `/api/v1/health/live` every ~10 minutes (plus `workflow_dispatch`). Demo keep-alive, not an SLA; GitHub cron can drift. (2026-11-10: GitHub cron was throttled to every few hours; the workflow is now manual only and a Cloudflare Worker cron `*/10` pings the same path.)
- **Tests:** `backend/tests/test_startup_hang_guards.py` (deferred init + docs-while-starting) plus `backend/tests/test_lifespan_resilience.py`.
- **Not claimed:** zero cold starts forever on Render Free; measured wake latency after this change until redeploy + idle interval.

### Follow-up: provisional answer + Meta offline judge (2026-11-09)

- **Bug:** weak/empty evidence produced only “Insufficient evidence / No evidence-backed claim could be assessed,” dropping any writer narrative (`assemble_report` kept only supported findings).
- **Fix:** writer may emit `kind: caveat`; `assemble_report` keeps sanitized provisional answers and always pairs them with a gap warning; unsupported findings can be salvaged as caveat text. Console banner mentions provisional text when present.
- **Eval:** offline DeepEval `EVALUATOR_MODEL=meta/muse-spark-1.3-contributor` via Meta Model API (`META_API_KEY` / aliases). Full fixture judge **20 runs, 80 numeric scores, 0 errors** published to `docs/evals/published-summary.json`, API, and Evaluation console. Deterministic self-check **20/20**. Not a V1/V2 comparison table.
- **Tests:** backend suite + evals + frontend green on this branch. Mock graph smoke for the PostgreSQL-queue topic produced caveat+gap.
- **Surfaces:** README Evaluation section; landing hero footer stats; Evaluation console page; Evidence empty-state `EvalSnapshotPanel`.

### Follow-up: Meta Muse Spark last-resort (2026-11-09)

- **(Superseded 2026-11-10: last resort now runs only when `META_LAST_RESORT_ENABLED=true`, a Meta key is set, and `META_LAST_RESORT_MODEL` is on `FREE_MODEL_ALLOWLIST`; a key alone no longer enables it.)**
- **Behavior:** After each role’s free primary + one free fallback are exhausted (timeout / rate-limit / unavailable), `ModelClient` may call `META_LAST_RESORT_MODEL` (default `meta/muse-spark-1.3-contributor`) once when a Meta key is present and last-resort is not disabled (superseded, see above).
- Not a role primary/fallback (superseded: it must now also be on `FREE_MODEL_ALLOWLIST` to run); `ALLOW_PAID_MODELS` stays false for the free path.
- **Keys:** `META_API_KEY` (aliases `MODEL_API_KEY` / `LLAMA_API_KEY`). Env: `META_LAST_RESORT_ENABLED`, `META_LAST_RESORT_MODEL`.
- **Surfaces:** ADR 0002, SoT provider resilience row, README known limits. No landing “paid Meta” marketing.
- **Deploy:** set `META_API_KEY` on Render for last-resort (same key as offline eval).
- **Tests:** backend offline suite **159 OK** (2 skipped Postgres durability) after last-resort unit + graph recovery coverage.

### Follow-up: empty Report answer + View less (2026-11-09)

- **Bug:** completed runs with many sources could still show a useless provisional (“No verified claims…”) plus gap-only markdown. Passage IDs were `ev_{subquestion}_{offset}` only, so multi-source hits under one subquestion collided and merge kept ~two passages. Meta-refusal caveats were kept; writer fallback left `sections=[]`. The insufficient banner treated any “unverified” gap wording as a provisional answer. View more/less was a generic underlined Inter link.
- **Fix:** unique `ev_{subquestion}_{source_hash}_{offset}` passage IDs; refuse meta-refusal provisionals and synthesize a claim-based caveat only for unsupported claims; ground retained writer `gap` text against the claim ledger; banner matches `## Provisional answer` only; View more/less is a display-font pill with chevron; notices stay in-flow so they do not cover Claims.
- **Tests:** backend + frontend offline suites green on this branch.

### Follow-up: fusion empty Answer with sources (2026-11-09)

- **Bug (screenshot):** “What are the main barriers to practical fusion energy?” completed with **Sources 6**, title **Verified Claim Ledger Report**, body only “could not be formed… No unsupported claim texts were available” / “No claim ledger rows…”. Writer never saw passages; extractor returned zero claims; `assemble_report` synthesized from empty claims and used the ledger-style report title as the question.
- **Fix:** `synthesize_provisional_body` / `provisional_caveat_section` fall back to stored passage excerpts under the real topic; `claims_from_passages` seeds insufficient claims when the extractor returns none; `write_node` passes passages + forces `title=topic`; `citation_node` / `assemble_report` / `finalize_ledger` take `topic=` so the Answer panel always shows research notes when passages exist.
- **Runtime evidence:** empty-claims + 6 fusion passages assemble/finalize now title the topic and include “Plasma confinement…” excerpts; extract→write→citation mock pipeline seeds auto-claims and surfaces them in the provisional body.
- **Tests:** `test_empty_claims_with_passages_surface_excerpts_under_topic`; full backend offline suite **168 OK** (2 skipped).

### Remaining (honest residual — not blocking this publish)

| Item | Status |
|---|---|
| Merge + redeploy this branch (API / Vercel / Worker if needed) | Ops — PR open |
| Live Gemini / free-provider matrix green | External P1 — providers were 503 / unavailable when last measured |
| Turnstile keys on guest demo path | Required for public guest research; env-ops |
| SSRF R04 closed with egress proxy | Partial — in-process dial only |
| MCP OAuth | Deferred (ADR 0006) |
| V1 vs V2 DeepEval comparison table | Optional; user declined as mandatory |
| Dataset freeze / second review / expand toward 50 | Open research hygiene (`evals/DATASET_CARD.md`) |
| PDF parsing | Still open from earlier milestones |
| “Production-ready” / SLA / paid upgrade | Explicitly not claimed |

---

## Model attribution (honest)

| Role | Required | Actual this session |
|---|---|---|
| Parent orchestrator | Claude Opus 5.5 High | Cursor Auto/Composer (user-executed plan after Gate 0) |
| backend-implementer | Claude Sonnet 5 | **Unavailable** (weekly usage). M0–M1 implemented by parent. **M2, M3, and the M3 security follow-up were implemented by Grok 4.7**, explicitly authorized because Sonnet 5 weekly usage was exhausted |
| frontend-implementer | Claude Sonnet 5 | **Unavailable.** **Milestone 4 was implemented by Grok 4.7**, explicitly authorized by the user. Not Sonnet 5. |
| test-engineer | Claude Sonnet 5 | **Unavailable.** **Milestone 5 evaluation half was implemented by Grok 4.7**, explicitly authorized by the user. Not Sonnet 5. |
| M5 observability | Claude Sonnet 5 | **Unavailable.** **Implemented by Grok 4.7**, explicitly authorized. Not Sonnet 5. |
| M6 remote MCP | Claude Sonnet 5 | **Unavailable.** **Implemented by Grok 4.7**, explicitly authorized. Not Sonnet 5. |
| M7 deployment artifacts | Claude Sonnet 5 | **Unavailable.** **Implemented by Grok 4.7**, explicitly authorized. Not Sonnet 5. |
| Scope | M0 through M7 artifacts | Public deploy was not performed |

Do not claim Opus 5.5 High or Sonnet 5 ran for M0, M1, M2, M3, the M3 security follow-up, M4, the M5 evaluation half, M5 observability, M6, or M7.

---

## Gate / milestone board

| Milestone | Status | Evidence |
|---|---|---|
| Gate 0 audit | Complete (prior) | Baseline docs present |
| M0 V1 freeze | **Pass** | Tag `v1-baseline`; V1 offline still green (16 tests as of 2026-11-09) |
| M1 LiteLLM + FastAPI foundation | **Pass (offline)** | Live capability matrix blocked by Gemini 503 / provider unavailability on 2026-11-09 |
| M2 LangGraph evidence graph | **Pass (offline + parent accept this gate)** | Included in backend 142-test suite |
| M3 PostgreSQL, jobs, quotas | **Pass (security follow-up + lifespan resilience)** | Neon `database: ok` on live ready; retention env on Render |
| M4 React console and SSE | **Pass (offline + live shell)** | Vitest 18/18; build OK; live `/` and `/app` HTTP 200 |
| M5 evaluation half | **Partial** | Deterministic OK. (Superseded 2026-11-09: full fixture judge published, 20 runs / 80 scores; no V1/V2 comparison) |
| M5 observability | **Pass (offline)** | Suite included; OTLP to live collector still not pointed |
| M6 remote MCP | **Pass (deployed + auth smoke)** | Worker live; unauth → 401; vitest 29/29 at that time (31 on 2026-11-10); MCP OAuth still deferred (ADR 0006) |
| M7 deploy + polish | **Pass (public URLs + measured wake)** | SG stack live; wake TTFB ~0.34s after deploy; residuals documented |

---

## Milestone 0

- **Tag:** `v1-baseline` → `f1881b91ac6b28e476c9ae7533dbae91ce26e3cf`
- **Command:** `/tmp/rm_v1_venv/bin/python -m unittest discover -s tests -v` → Ran 13, OK
- **Live provider baseline:** Not measured (no credentials exercised)

---

## Milestone 1

### Assigned task

Backend foundation: FastAPI package boundary, typed settings, LiteLLM SDK Router role aliases, free-only allowlist, mock provider, capability/failover unit tests. Preserve V1 Streamlit.

### Owned files (created/updated)

- `backend/app/main.py`
- `backend/app/core/config.py`
- `backend/app/providers/*` (client, router_factory, mock_router, errors, usage)
- `backend/app/api/v1/health.py`
- `backend/tests/*`
- `backend/requirements.in`, `backend/requirements.txt`
- `.env.example`
- `.github/workflows/tests.yml`
- `docs/ADR/0002-provider-routing.md`

### Decisions

- Package layout `backend/app/...` beside untouched V1 modules
- Mock router for CI; real LiteLLM Router only when `USE_MOCK_PROVIDER=false`
- Fail closed on `ALLOW_PAID_MODELS=true` and non-allowlisted / paid-marker models
- Prefer Python **3.13** for backend (3.15 fails LiteLLM native builds locally)

### Tests run

```text
# V2 backend (Python 3.13.14 venv)
USE_MOCK_PROVIDER=true PYTHONPATH=. python -m unittest discover -s backend/tests -v
Ran 23 tests in 0.119s — OK

# V1 regression
python -m unittest discover -s tests -v
Ran 13 tests in 0.694s — OK
```

**Pass counts:** backend 23/23, V1 13/13, total 36/36 offline.

### Migrations / env vars

No DB migrations (M3). New env vars documented in `.env.example` (allowlist, role models, mock flag, optional Gemini/Mistral/OpenRouter keys).

### Known limitations / unverified

- Live Groq/Gemini/Mistral tool-calling and structured-output capability **not** exercised against real APIs
- Default free model IDs are illustrative until capability matrix is measured
- LiteLLM Proxy not deployed (intentional)
- No research-run API, LangGraph, Postgres, React, MCP yet (later milestones)

### Parent review decision

**Provisional pass on offline acceptance criteria.** Live provider matrix remained open at the M1 handoff. M2 was assigned later the same day; the current gate is M2.

---

## Milestone 2

### Assigned task

Bounded LangGraph evidence-first research: planner (≤3), fan-out (≤2), V1-backed search/fetch, evidence ledger, claim verification, deterministic citation checks, one evidence retry, human review pause (approve / one revise / reject), graph events, in-memory checkpoint hook. No Milestone 3 Postgres, queue, or SSE endpoint.

### Owned files

- `backend/app/graph/**`
- `backend/app/research/**`
- `backend/app/schemas/research.py` and `backend/app/schemas/__init__.py`
- `backend/tests/test_graph_workflow.py`, `test_citations.py`, `test_retrieval.py`, `graph_fakes.py`
- `backend/scripts/live_text_smoke.py`
- `backend/requirements.in`, `backend/requirements.txt` (langgraph pin only; M1 pins kept)
- `docs/ADR/0003-langgraph-evidence-graph.md`
- `docs/IMPLEMENTATION_STATUS.md`

M1 provider modules were not rewritten.

### Decisions

- LangGraph `StateGraph` + `Send`, at most two workers per wave. See ADR 0003.
- Checkpointer is `InMemorySaver`. `build_checkpointer("postgres")` raises `NotImplementedError` until M3.
- Retrieved pages are data. Workers call a fixed search/fetch port; they do not let page text choose tools.
- A claim can be `supported` only after a stored passage quote overlaps it and the citation checks pass. Wording is "evidence assessed," not fact-checked.
- PDF parsing is off. PDF URLs keep the search snippet and say so.
- Provider JSON mode is not required. Completions are parsed as JSON and rejected when invalid.
- Model cost: list-price estimate when prompt/completion tokens and/or search calls are measured (`backend/app/cost_estimate.py`); otherwise `estimated_cost_usd` stays null / UI **unknown**. Unknown token usage is not coerced to zero; never invent `$0`.

### Tests run

```text
# V2 backend, Python 3.13.14 (venv)
USE_MOCK_PROVIDER=true PYTHONPATH=. python -m unittest discover -s backend/tests -v
Ran 47 tests in 0.431s — OK

# V1 regression (/tmp/rm_v1_venv)
/tmp/rm_v1_venv/bin/python -m unittest discover -s tests -v
Ran 13 tests in 0.633s — OK
```

**Pass counts:** backend 47/47 (23 previous M1 tests plus 24 new M2 tests), V1 13/13. No failures. No assertions weakened.

M2 tests cover worker-wave cap, planner truncation, invalid topic, provider timeout, malformed planner output, one evidence retry, search failure (not approvable), contradictions, prompt-injection fixtures, invented citations, one revision then a refused second revise, reject, and the Postgres checkpointer refusal.

### Live text smoke

Command (stdout only; stderr discarded; no secret values printed):

```text
PYTHONPATH=. python backend/scripts/live_text_smoke.py
```

`.env` is present, gitignored, and was not staged. `USE_MOCK_PROVIDER` in that file is false. The script forced a live router. Key presence only: groq, gemini, mistral, openrouter, and tavily were all set. Tavily was not called.

`max_tokens=128` text completion:

| Role | Alias | Model | Result | Error class |
|---|---|---|---|---|
| planner | rm-planner | groq/openai/gpt-oss-20b | pass | |
| researcher | rm-researcher | groq/openai/gpt-oss-20b | pass | |
| verifier | rm-verifier | gemini/gemini-2.0-flash | fail | all_providers_unavailable |
| writer | rm-writer | groq/openai/gpt-oss-20b | pass | |
| eval_judge | rm-eval-judge | gemini/gemini-2.0-flash | fail | all_providers_unavailable |

A 16-token probe of the Groq model returned empty `content` with `finish=length` and reasoning text only, which `ModelClient` classifies as `unsupported_capability`. That probe is not the recorded smoke. At 128 tokens the same Groq model returned content.

A direct Router call for the Gemini roles raised `NotFoundError` with HTTP 404. The ModelClient maps that to `all_providers_unavailable`. The verifier's Mistral fallback did not produce a completion. Model IDs were not changed.

### Migrations / env vars

No database migrations. No new environment variable names. Graph bounds are code constants in `GraphLimits`, clamped to the source-of-truth ceilings.

### Known limitations

- Checkpoints and human-review resume exist only inside the process that compiled the graph. Restart loses them.
- An interrupted search or model call can run again. This is not exactly-once.
- SSRF protection is still V1's DNS check before `requests`, not connection-time enforcement.
- No PDF parser, no research-run HTTP API, no SSE endpoint, no Postgres job queue.
- `owner_id` is stored and not yet an authorization check.
- Live Gemini `gemini-2.0-flash` did not complete. Milestone 3 changes the default alias; see the M3 section. Do not treat that as a new live pass.

The checkpoint, run API, queue, and ownership bullets above describe the Milestone 2 handoff. Milestone 3 supersedes them. PDF parsing remains open. The security follow-up pins the urllib3 lookup; SSRF is still not closed.

## Blockers for M4

1. Parent/user acceptance of the M3 gate
2. Re-run a live completion for `gemini/gemini-flash-latest` before a public verifier/eval role depends on it
3. Do not start the React console until that review

---

## Milestone 3

### Assigned task

PostgreSQL-ready identity, jobs, events, evidence rows, usage ledger, idempotency, LangGraph checkpoints, one lifespan queue consumer, guest tokens, Turnstile verification hook, atomic one-use and global caps, ownership, and the run HTTP commands. Do not start Milestone 4.

### Owned files

- `backend/migrations/0001_identity_jobs_quota.sql`
- `backend/app/db/**`
- `backend/app/jobs/**`
- `backend/app/api/v1/**` (health extended; guest, runs, usage added)
- `backend/app/core/config.py` (quota, database, Turnstile, and Gemini alias defaults)
- `backend/app/main.py`
- `backend/app/graph/checkpointer.py` and a small `peek` / `continue_from_checkpoint` on the existing runner
- `backend/tests/test_jobs_quota.py`, `backend/tests/test_postgres_durability.py`
- `backend/requirements.in`, `backend/requirements.txt`
- `.env.example` (names and placeholder values only)
- `docs/ADR/0004-queue-and-persistence.md`
- `docs/IMPLEMENTATION_STATUS.md`

Graph node logic was not rewritten. The M2 test that expected `NotImplementedError` now expects the Postgres saver to fail closed until a connection is opened.

### Decisions

- ADR 0004. The filename `0003-queue-and-persistence.md` was already taken by the evidence-graph ADR.
- App SQL is applied from versioned files. LangGraph's own `AsyncPostgresSaver.setup()` migrates checkpoint tables. The worker uses sync `PostgresSaver` because the graph runner calls `invoke`.
- SQLite is the default test database. It enforces the one-use update and unique idempotency key. It does not implement `FOR UPDATE SKIP LOCKED`. A throwaway local Postgres cluster, started with `initdb` inside the test, covers skip-locked leases and checkpoint restart. The developer `DATABASE_URL` is not used and was not printed.
- `QUEUE_CONSUMER_ENABLED` defaults to true. The lifespan starts the single consumer only when that flag is true and a database is configured. Tests set the flag false and blank `DATABASE_URL`.
- Guest tokens are returned once. The database stores `sha256` only. Turnstile fails closed unless a secret is configured or a test double is injected.
- Refunds happen only when a job fails before `provider_work_started` is committed. Cancel consumes the one-use entitlement. Estimated cost stays null.
- (M3 state; removed from the allowlist 2026-11-10.) `gemini/gemini-2.0-flash` stays on the allowlist. New defaults use `gemini/gemini-flash-latest`. No live Gemini call was made in this milestone.

### Tests run

```text
# V2 backend, Python 3.13.14 (venv)
USE_MOCK_PROVIDER=true PYTHONPATH=. python -m unittest discover -s backend/tests -v
Ran 65 tests in 1.885s — OK

# V1 regression (/tmp/rm_v1_venv)
/tmp/rm_v1_venv/bin/python -m unittest discover -s tests -v
Ran 13 tests in 0.652s — OK
```

**Pass counts:** backend 65/65, V1 13/13. No failures. No assertions weakened. The 65 includes the previous M2 tests, 16 new SQLite quota/API tests, and 2 Postgres tests (`SKIP LOCKED` leased two different jobs; a review pause resumed through a new `PostgresSaver` connection after `AsyncPostgresSaver.setup()`).

### Migrations / env names

- Migration: `backend/migrations/0001_identity_jobs_quota.sql`
- Checkpoint migrations: created at runtime by `AsyncPostgresSaver.setup()`, not checked in
- New env names: `DATABASE_URL`, `QUEUE_CONSUMER_ENABLED`, `QUEUE_POLL_SECONDS`, `JOB_LEASE_SECONDS`, `JOB_HEARTBEAT_SECONDS`, `JOB_MAX_ATTEMPTS`, `GLOBAL_MAX_ACTIVE_RUNS`, `GLOBAL_DAILY_RUN_CAP`, `MAX_MODEL_CALLS_PER_RUN`, `MAX_RUN_WALL_CLOCK_SECONDS`, `TURNSTILE_SECRET_KEY`, `TURNSTILE_VERIFY_URL`, `GUEST_TOKEN_TTL_HOURS`, `WORKER_ID`

### Known limitations

- SQLite cannot prove `FOR UPDATE SKIP LOCKED`. That behavior was measured only on a local throwaway Postgres, not on Neon.
- Graph checkpoints are durable only for a Postgres `DATABASE_URL`. SQLite persists jobs and events and keeps the graph saver in memory.
- A model call in flight when the process dies can run again.
- One guest token is not one human. Clearing the token and passing Turnstile again can create another identity.
- `GET /api/v1/research-runs/{id}/events` still returns JSON. Milestone 4 adds `GET /api/v1/research-runs/{id}/events/stream` for SSE replay and does not replace this route.
- `gemini/gemini-flash-latest` was not called. A deployment whose `.env` still sets `gemini/gemini-2.0-flash` will still receive HTTP 404 for those roles.
- The queue is one thread in the API process. It is not horizontal scaling.

### Parent review decision

Independent security review (M3 security quota review, local agent transcript, not in repo) returned **PASS WITH CONDITIONS**. The follow-up below addresses those conditions. M5 was not started.

---

## M3 security follow-up

Grok 4.7, authorized. Not Sonnet 5. `.env` was not read.

### Verdict

PASS WITH CONDITIONS stands as the review result. The conditions below are what this change did with them. SSRF is still open.

### Fixed

- Daily-cap refund uses `UPDATE quota_guard SET daily_count = daily_count - 1 WHERE id = 1 AND daily_window = :today AND daily_count > 0` in the same transaction as the entitlement refund. Four parallel decrements from a count of 2 stop at 0.
- `finalize_job` returns without writing unless `lease_owner` is exactly this worker. A null lease is not owned. `QueueConsumer.start` raises if another consumer thread is already alive in-process.
- Unset or blank `WORKER_ID` is `hostname-pid-random` (max 80 characters). A fixed `WORKER_ID` is still accepted when set.
- Null `expires_at` is expired. `POST /api/v1/guest-identities` sends `Cache-Control: no-store`.
- `TURNSTILE_VERIFY_URL` must be `https://challenges.cloudflare.com/turnstile/v0/siteverify`. An explicit port 443 is normalized to that URL. Any other host fails closed. Test doubles can still pass `allow_unpinned_url=True`.

### SSRF — left open

(Historical; V2 now uses `backend/app/research/fetch.py` and `egress_fetch.py`.) `tools.scrape_url` pins the global IPs from `validate_public_url` onto `socket.getaddrinfo` for that one urllib3 connection, including each manual redirect hop. V1 `test_connect_time_lookup_keeps_the_validated_address` sees `93.184.216.34` at connect time when a later lookup would return `127.0.0.1`.

This does **not** close SSRF. The pin is not an egress proxy. It does not cover connectors that skip `socket.getaddrinfo`, and it does not drop traffic to a public address. The required follow-up is a trusted egress proxy that dials only the checked IP and blocks private, loopback, link-local, and metadata ranges. Detail is in `docs/RISK_REGISTER.md` (R04).

### Still open from the review

- `gemini/gemini-flash-latest` was not live-called.
- `FOR UPDATE SKIP LOCKED` was measured on a throwaway local Postgres, not Neon.
- One guest token is not one human.
- A model call in flight when the process dies can run again.
- A deployment that still sets `WORKER_ID=api-1` shares that lease owner across processes. Leave it unset.

### Tests run

```text
# V2 backend, Python 3.13.14 (venv), after the follow-up
USE_MOCK_PROVIDER=true PYTHONPATH=. python -m unittest discover -s backend/tests -v
Ran 73 tests in 2.322s — OK

# V1 regression (/tmp/rm_v1_venv)
PYTHONPATH=. /tmp/rm_v1_venv/bin/python -m unittest discover -s tests -v
Ran 14 tests in 1.036s — OK
```

**Pass counts:** backend 73/73, V1 14/14. No failures. No assertions weakened. The 73 includes the previous backend tests, two SSE tests already in the tree, and the security tests added here. Both Postgres durability tests passed in this run (`SKIP LOCKED`, checkpoint reopen). A sandbox run that could not start `pg_ctl` is not the recorded result.

### Files

- `tools.py` — connect-time DNS pin for urllib3
- `backend/app/jobs/quota.py` — conditional daily decrement; null expiry rejected
- `backend/app/jobs/persist.py` — lease owner must match
- `backend/app/jobs/consumer.py` — refuse a second in-process consumer
- `backend/app/jobs/turnstile.py` — Cloudflare siteverify pin
- `backend/app/core/config.py` — unique worker id default; verify URL validator
- `backend/app/api/v1/guest.py` — `Cache-Control: no-store`
- `backend/app/research/retrieval.py` — comment only
- `.env.example` — `WORKER_ID` left unset
- `docs/RISK_REGISTER.md`, `docs/ADR/0004-queue-and-persistence.md`, this file
- Tests: `tests/test_tools.py`, `backend/tests/test_jobs_quota.py`, `backend/tests/test_config.py`

No migration. No new environment variable names. `frontend/**` was not edited in the security follow-up. `backend/app/api/v1/runs.py` was not edited.

---

## Milestone 4

### Assigned task

React + TypeScript + Vite Research Console, six screens, REST commands, and fetch-based SSE with `Last-Event-ID`. Grok 4.7, user-authorized. Not Sonnet 5. `.env` was not read.

### Owned files

- `frontend/**` (new SPA)
- `backend/app/api/v1/stream.py` (SSE only)
- `backend/tests/test_sse_stream.py`
- `backend/app/main.py` (router include only)
- `.github/workflows/tests.yml` (frontend job)
- `.gitignore` (`node_modules/`, `frontend/dist/`)
- `docs/IMPLEMENTATION_STATUS.md`

Jobs, quota, migrations, and the graph were not rewritten. The JSON events route is unchanged.

### Decisions

- Stream path is `GET /api/v1/research-runs/{run_id}/events/stream`. Bearer token and `Last-Event-ID` are headers. A token in the query string is ignored and does not authenticate.
- Each SSE `id` is the persisted `sequence_id`. A `snapshot` event is built on connect from `research_reports`, `research_sources`, `evidence_passages`, `research_claims`, and `usage_ledger`. It has no id, so it does not move the cursor. Null usage counters stay null. `estimated_cost_usd` is a list-price string when measurable, else unknown in the UI.
- The console reconciles with `GET /research-runs/{id}` after refresh, visibility return, and channel drop. It does not treat a dead channel as a live run.
- Markdown is passed through `react-markdown` without raw HTML. `<` is neutralized first. Citation ids become links to the evidence screen. Other URLs are text unless they are a stored source URL.
- Evaluation has no scores. Every metric is "not measured". There is no guest benchmark button. (Superseded 2026-11-09: the Evaluation page renders `docs/evals/published-summary.json`, which now holds offline fixture judge scores.)
- Server budgets are read-only. The start form cannot raise them.
- Guest token lives in `sessionStorage`. It is not put in the URL or the bundle.
- Local Vite proxies `/api` to `http://127.0.0.1:8000`. FastAPI did not send CORS at M4 (superseded: `CORS_ORIGINS` allowlist added in M7).

### Env names (client)

- `VITE_API_BASE` — empty uses same-origin `/api`. Set an absolute origin only when that origin is allowed by the API.
- `VITE_TURNSTILE_SITE_KEY` — public site key. Empty shows a verification-token field. The server still accepts or rejects it.

No provider keys, database URLs, or `TURNSTILE_SECRET_KEY` are client settings.

### Tests run

```text
# Frontend, Node 24
cd frontend && npm run lint && npm run typecheck && npm test && npm run build
eslint — pass
tsc --noEmit — pass
vitest run — 4 files, 16/16 pass
vite build — pass (dist/assets/index-DaVdvYvS.js 776.88 kB, gzip 235.38 kB; chunk-size warning)

# V2 backend, Python 3.13.14 (venv), this sandbox
USE_MOCK_PROVIDER=true PYTHONPATH=. python -m unittest discover -s backend/tests -v
Ran 71 tests in 1.996s — OK (skipped=1)
```

The skip is `PostgresDurabilityTests`: `initdb` failed in this sandbox (`CalledProcessError`). The M3 security follow-up recorded those two Postgres tests as passing when `pg_ctl` could start. This run did not weaken assertions. The 71 include the two new SSE tests and the security follow-up tests.

Browser check against `http://127.0.0.1:5173/` with no API on port 8000: desktop and a 390px viewport showed the cold-start banner, the verification form, and the mobile menu. A full research run was not clicked through because the API was down.

### Known limitations

- No separate REST routes for report, sources, or claims. The report and evidence screens use the SSE snapshot, with a truncated review-event draft only when the snapshot has no markdown.
- Publication date, passage relevance, and worker provider are unknown unless a stored field or event actually contains them.
- Cross-origin deployment needs CORS. It is not configured. Milestone 7 still owns that.
- The production JS chunk is large because Recharts and Markdown ship in one bundle.
- Playwright end-to-end against a live run was not run.
- DeepEval was not started in Milestone 4. The offline harness starts in the Milestone 5 evaluation half below.

---

## Milestone 5 — evaluation half

### Assigned task

Offline golden set, deterministic evaluators, and a DeepEval harness that cannot run on the public request path. Grok 4.7, user-authorized. Not Sonnet 5. `.env` was not read. Frontend, job queue, and backend application code were not edited.

### Owned files

- `evals/**` — dataset, fixture runs, deterministic checks, judge harness, tests
- `docs/evals/DATASET_CARD.md`, `docs/evals/RESULTS.md`, `docs/evals/failure-analysis.md`
- `docs/IMPLEMENTATION_STATUS.md`
- `.gitignore` — `evals/results/` and `.deepeval/`

`evals/requirements.txt` pins `deepeval==4.3.3` and is not installed by CI or `backend/requirements.txt`.

### Decisions

- Dataset `golden-v0.1` has 32 author-reviewed questions, including multi-hop, contradictory, stale, current, insufficient-evidence, and prompt-injection cases. Passages are paraphrases. `snapshot_status` is `not_frozen`. `independent_second_review` is false. Expansion toward 50, frozen snapshots, and a second review are still open (`evals/DATASET_CARD.md`).
- Deterministic checks and LLM-judge metrics are separate. Judge rows use `kind: llm_judge`. Null scores are not zeros. Threshold 0.5 is DeepEval 4.3.3's library default, not a calibrated bar.
- The judge command requires `RM_EVAL_JUDGE=1` and `--confirm-offline`. It sets `DEEPEVAL_DISABLE_DOTENV=1`, `DEEPEVAL_TELEMETRY_OPT_OUT=1`, and `LITELLM_MODE=PRODUCTION` before import. It uses `deepeval.models.LiteLLMModel` with `gemini/gemini-flash-latest` at M5 (superseded 2026-11-09: the published run used `meta/muse-spark-1.3-contributor`) and calls `metric.measure` only when `--dry-run` is absent. It does not call `deepeval.evaluate()`.
- Task Completion, Plan Adherence, and Step Efficiency stay skipped unless a saved run carries a trace. The public graph is not wrapped in DeepEval tracing. Contextual Precision and Contextual Recall are skipped for `TIME_DEPENDENT` reference answers.
- Fixture artifacts use `system: fixture`. They are not V1, V2-A, or V2-B outputs.
- Static URL checks do not resolve DNS and do not close SSRF.

### Tests run

```text
# Deterministic fixture self-check, Python 3.13.14 (venv)
PYTHONPATH=. python -m evals.cli deterministic
dataset=32 runs=20 fixture_mismatches=0 unlabeled_issues=0
exit 0

# Eval unit tests, same interpreter. DeepEval is not installed in this venv.
PYTHONPATH=. python -m unittest discover -s evals/tests -v
Ran 14 tests in 1.969s — OK
```

The 14 include a dry run that loaded DeepEval 4.3.3 from `/tmp/deepeval_inspect` and constructed `LiteLLMModel` plus the nine metric classes. Every score in that report was null. A sentinel `.env` was not copied into the output. No live judge completion was made. V1 and backend suites were not re-run because this half did not change their code.

### Known limitations

- No V1 versus V2-A versus V2-B comparison and no judge scores. `docs/evals/RESULTS.md` records that explicitly.
- Office-holder notes are dated 2026-11-07 and must be re-checked before any scored run.
- DeepEval is not in the project virtualenv. A controlled judge run needs `uv pip install --python python -r evals/requirements.txt` plus an exported Gemini or Google key. That install was not done here.
- Quota and URL checks score saved artifacts and URL strings. They do not execute the PostgreSQL quota gate or `tools.validate_public_url`.
- GitHub Actions did not run `evals/tests` at M5 (superseded: CI job `evals` now runs them plus `python -m evals.cli deterministic`; the judge is still never run in CI).

This half stopped before Milestone 6. The remote MCP work is recorded below.

---

## Milestone 5 — observability

### Assigned task

Structured JSON logs and OpenTelemetry spans for request, quota, job, graph node, search/fetch, provider call, database operation, and report persistence. Record role alias, fallback, token usage, timing, configured retries, and error class. Redact secrets, authorization headers, prompts, and source text. The evaluation half above is unchanged. Grok 4.7, user-authorized. Not Sonnet 5. `.env` was not read.

### Owned files

- `backend/app/observability/**` (new)
- Light hooks: `backend/app/main.py`, `backend/app/api/v1/runs.py`, `backend/app/jobs/consumer.py`, `backend/app/jobs/quota.py`, `backend/app/jobs/persist.py`, `backend/app/graph/builder.py`, `backend/app/graph/runner.py`, `backend/app/research/retrieval.py`, `backend/app/research/evidence.py`, `backend/app/providers/client.py`, `backend/app/db/engine.py`
- `backend/tests/test_observability.py`
- `backend/requirements.in`, `backend/requirements.txt`
- `.env.example`
- `docs/IMPLEMENTATION_STATUS.md` (this section and the board row only)

`frontend/**` and `evals/**` were not edited. No migration.

### Decisions

- Telemetry events go to the `researchmind.telemetry` logger as one JSON object per line. Other loggers are unchanged. Tracebacks are not formatted into that line. This is runtime telemetry, separate from DeepEval scores.
- Default trace export is a no-op. `OTEL_TRACES_EXPORTER=console` prints redacted spans. `OTEL_EXPORTER_OTLP_ENDPOINT` plus `OTEL_TRACES_EXPORTER=otlp` (or the endpoint alone) attaches the OTLP HTTP exporter. `OTEL_SDK_DISABLED=true` forces no export. An `otlp` choice with an empty endpoint does not fall through to localhost.
- `OTEL_EXPORTER_OTLP_HEADERS` is left for the exporter. This code does not log the endpoint or those headers.
- Missing token counts and an unobserved retry count stay the string `unknown`. A provider-reported zero stays zero. `retries_configured` is the LiteLLM setting, not a measured attempt count.
- A LangGraph review pause is `status=paused`. It is not recorded as a failed span.
- Database spans record the SQL verb and dialect name only. Bound parameters and statement text are not attributes. Those lines are DEBUG.
- A provider or tool call that dies before its checkpoint can run again, so the same logical call can emit more than one span.

### Env names

- `OTEL_SDK_DISABLED`
- `OTEL_SERVICE_NAME` (default `researchmind`)
- `OTEL_TRACES_EXPORTER` (`none`, `console`, or `otlp`)
- `OTEL_EXPORTER_OTLP_ENDPOINT` (optional)
- `OTEL_EXPORTER_OTLP_HEADERS` (optional, exporter-owned, not logged)
- `LOG_LEVEL` (default `INFO`)

### Tests run

```text
USE_MOCK_PROVIDER=true PYTHONPATH=. python -m unittest discover -s backend/tests -v
Ran 85 tests in 2.129s — OK
```

**Pass count:** backend 85/85, skipped 0, failed 0. The 12 new tests are in `backend/tests/test_observability.py`. Both Postgres durability tests passed in this run (`SKIP LOCKED`, checkpoint reopen). V1 was not re-run. Eval tests were not re-run. No assertion was weakened. Telemetry lines from this run did not contain the bearer token, provider key shapes, or the lab page sentence.

### Known limitations

- OTLP export was not pointed at a live collector. Console export was not started during the suite. Tests capture spans with an in-memory exporter.
- Actual provider retry counts stay unknown unless a response exposes an integer retry field. This run did not see one.
- Quota spans include the stored identity id and run id. They do not include the bearer token or the topic text.
- Milestone 6 was not started in that session. The remote MCP work is recorded below.

---

## Milestone 6 — remote MCP

### Assigned task

Thin Cloudflare Worker at `mcp-server/` with Streamable HTTP MCP. Six tools forward to FastAPI. No LangGraph in the Worker. No deploy. Grok 4.7, user-authorized. Not Sonnet 5. `.env` was not read.

### Owned files

- `mcp-server/**` (Worker, tests, Wrangler config, README, generated `worker-configuration.d.ts`)
- `backend/app/api/v1/snapshot.py` (snapshot moved out of the SSE module)
- `backend/app/api/v1/stream.py` (calls the shared snapshot)
- `backend/app/api/v1/mcp_reads.py` (report, sources, claim evidence, evaluation summary)
- `backend/app/main.py` (router registration)
- `backend/tests/test_mcp_reads.py`
- `docs/ADR/0006-cloudflare-mcp.md`
- `docs/IMPLEMENTATION_STATUS.md`
- `.gitignore` (`.dev.vars`, `.wrangler/`)

No migration. Frontend and `evals/**` were not edited. No new backend environment variable.

### Decisions

- Stateless `createMcpHandler` from `agents` 0.33.0 and `McpServer` from `@modelcontextprotocol/server` 2.4.0. Route `/mcp`. See ADR 0006.
- Auth is the existing guest bearer (RFC 6750), forwarded to FastAPI. FastAPI still enforces expiry, ownership, one-use, and global caps. OAuth discovery is not shipped. A second identity would not own the Postgres entitlement.
- Worker secret names: **none**. The only configuration name is the Wrangler var `RESEARCHMIND_API_BASE`.
- Read routes project stored rows. `GET /api/v1/evaluation/summary` returned a 2026-11-07 note that judge scores were not measured (superseded: it now returns `docs/evals/published-summary.json`, copied into the API image, with the 2026-11-09 offline fixture judge scores; a built-in fallback is used only if the file is missing). It does not run DeepEval.
- Create is not retried inside the Worker. The same `idempotency_key` is how a timed-out start is reused.
- Edge caps are per isolate: 3 creates and 20 reads per 60 seconds per token hash. They are not the durable quota.

### Tests run

```text
# Worker, Node v24.14.0, from mcp-server/
npm test
Test Files  3 passed (3)
Tests  29 passed (29)

npm run typecheck
tsc --noEmit — exit 0

npx wrangler deploy --dry-run --outdir .wrangler/dry-run
wrangler 4.158.0
Total Upload: 1250.66 KiB / gzip: 217.63 KiB
Binding: env.RESEARCHMIND_API_BASE ("http://127.0.0.1:8000")
--dry-run: exiting now.
```

Wrangler was not on `PATH`. The project dev dependency is 4.158.0. The dry run did not upload a Worker.

```text
# Backend, Python 3.13 venv, throwaway Postgres available
USE_MOCK_PROVIDER=true PYTHONPATH=. python -m unittest discover -s backend/tests -v
Ran 88 tests in 2.284s — OK
```

**Pass count:** Worker 29/29, failed 0. Backend 88/88, skipped 0, failed 0. The 3 new API tests are in `backend/tests/test_mcp_reads.py`. Both Postgres durability tests passed in this run. V1 was not re-run. Eval tests were not re-run. No assertion was weakened. MCP Inspector was not run.

### Known limitations

- No public MCP URL at M6 (superseded: Worker live at https://researchmind-mcp.jadhavsumit534.workers.dev).
- Clients that only support OAuth login cannot connect. Clients that can set a bearer header can.
- Edge limits reset with the isolate and are not global. Two isolates can both forward a create. Postgres still applies the one-use and global gates.
- A client that changes `idempotency_key` after a timeout can hit `quota_consumed` if the first POST committed. The Worker does not roll a job back.
- `get_evaluation_summary` is an authenticated read of the checked-in published summary (offline fixture scores). It is not a V1/V2 quality comparison.
- `npm audit --omit=dev` reported 0 production vulnerabilities. The full tree, including Wrangler, reported 3 (1 moderate, 2 critical). `npm audit fix --force` was not run.
- MCP Inspector steps are in `mcp-server/README.md` and were not executed.

---

## Milestone 7 — deployment artifacts

### Assigned task

Production-style student demo deployability: Docker backend, Render blueprint, static frontend config, CORS allowlist, MCP deploy attempt, and an honest deployment report. Grok 4.7, user-authorized. Not Sonnet 5. `.env` was not read. No commit and no push.

### Owned files

- `Dockerfile`, `.dockerignore`, `.python-version`
- `infra/docker-entrypoint.sh`
- `render.yaml`, `vercel.json`
- `backend/requirements-fetch.txt`
- `backend/app/core/config.py`, `backend/app/main.py` (CORS only)
- `backend/tests/test_cors.py`
- `.env.example`, `frontend/.env.example` (`CORS_ORIGINS` / `VITE_API_BASE` comments)
- `mcp-server/README.md` (deploy blocker)
- `README.md`, `docs/deployment-report.md`, `docs/IMPLEMENTATION_STATUS.md`

No migration. Graph, evals, and the research routes were not rewritten. No new secret.

### Decisions

- Health stays at `GET /api/v1/health/live` and `GET /api/v1/health/ready`. Render's health check uses the live path.
- Uvicorn target is `backend.app.main:app`, not `backend.main:app`. `WEB_CONCURRENCY` must be `1` or the entrypoint exits.
- `CORS_ORIGINS` is an exact origin list. Empty means no CORS middleware. `*` is rejected. `allow_credentials` is false. Allowed methods are GET, POST, and OPTIONS. Allowed request headers include `Authorization`, `Content-Type`, `Accept`, `Last-Event-ID`, and `Idempotency-Key`.
- `render.yaml` is one free Docker web service plus one static site. No `databases:` block. `DATABASE_URL` is `sync: false` for Neon. `autoDeployTrigger` was `"off"` (now `commit`; service `researchmind-api-sg`, static console removed 2026-11-10).
- `vercel.json` is the other static host. Use one console, then put that origin in `CORS_ORIGINS`.
- (Historical; file deleted 2026-11-10.) `backend/requirements-fetch.txt` was installed with `pip --no-deps` so `langchain==1.4.7` does not replace `langgraph==1.1.10`.
- Region `oregon` and plan `free` were the M7 blueprint values (superseded: region is `singapore`, service `researchmind-api-sg`).

### Tests and checks

```text
USE_MOCK_PROVIDER=true DATABASE_URL= QUEUE_CONSUMER_ENABLED=false TURNSTILE_SECRET_KEY= \
  PYTHONPATH=. python -m unittest discover -s backend/tests
Ran 95 tests in 2.293s — OK
```

**Pass count:** backend 95/95, skipped 0, failed 0. Seven tests are in `backend/tests/test_cors.py`. Both Postgres durability tests passed in this run. V1 was not re-run. Eval tests were not re-run. Frontend was not re-run. No assertion was weakened.

`render.yaml` validated against `https://render.com/schema/render.yaml.json` on 2026-11-07: 0 schema errors. `python3 -m json.tool vercel.json` succeeded.

`CI=1 npx wrangler whoami` (Wrangler 4.158.0) exited 1: not logged in, token expired, non-interactive. Deploy was not attempted.

Docker Desktop is not installed (`/usr/local/bin/docker` points at a missing app). Render, Vercel, and Neon CLIs are not on `PATH`. No public URL was created.

### Env names

New API name: `CORS_ORIGINS`. Frontend names unchanged: `VITE_API_BASE`, `VITE_TURNSTILE_SITE_KEY`. Worker name unchanged: `RESEARCHMIND_API_BASE`. Secret names are listed in `docs/deployment-report.md` and were not given values in git.

### Known limitations

- No Docker build, no image size, no container RSS, no local or Render cold-start number.
- No hosted health, SSE, quota, or restart check.
- Neon pooled versus direct `DATABASE_URL` was not retested for the LangGraph checkpointer.
- The container trusts `X-Forwarded-*` from any connecting peer (`--forwarded-allow-ips='*'`).
- Fetch packages are installed without their dependency solver. Import of `tools.py` was checked in a side directory against the existing API environment, not inside an image.
- A model call in flight during a restart can still be repeated.

### Parent review decision

Not accepted. The milestone's public-URL gate is unmet. Artifacts and the manual checklist are in `docs/deployment-report.md`.

