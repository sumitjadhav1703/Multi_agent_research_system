<a id="top"></a>

<div align="center">

# ResearchMind

**Ask a public research question. Get an evidence-linked answer you can check.**

A bounded multi-agent research system: it plans sub-questions, searches the public web,
stores every source and passage, verifies claims against that evidence, and streams
progress live to a React console. A durable Postgres job queue, guest quotas, and a
thin MCP server sit around it.

[![CI](https://github.com/sumitjadhav1703/Multi_agent_research_system/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/sumitjadhav1703/Multi_agent_research_system/actions/workflows/tests.yml)
[![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![LangGraph](https://img.shields.io/badge/Orchestration-LangGraph-1C3C3C)](https://www.langchain.com/langgraph)
[![React](https://img.shields.io/badge/UI-React%2019%20%2B%20Vite-61DAFB?logo=react&logoColor=black)](https://react.dev/)
[![Postgres](https://img.shields.io/badge/DB-Neon%20Postgres-4169E1?logo=postgresql&logoColor=white)](https://neon.tech/)
[![License: MIT](https://img.shields.io/badge/License-MIT-22A06B)](LICENSE)

[**Live demo**](https://researchmind-console.vercel.app/)
· [Research Console](https://researchmind-console.vercel.app/app/)
· [API liveness](https://researchmind-api-sg.onrender.com/api/v1/health/live)
· [MCP server](https://researchmind-mcp.jadhavsumit534.workers.dev/)
· [Maintenance guide](docs/MAINTENANCE.md)
· [Engineering story](docs/engineering-story/README.md)

</div>

---

## Contents

- [Highlights](#highlights)
- [How a run works](#how-a-run-works)
- [Architecture](#architecture)
- [Live deployment](#live-deployment)
- [Repository layout](#repository-layout)
- [Getting started](#getting-started)
- [Configuration](#configuration)
- [API reference](#api-reference)
- [MCP server](#mcp-server)
- [Testing and CI](#testing-and-ci)
- [Evaluation](#evaluation)
- [Deployment](#deployment)
- [Security and limits](#security-and-limits)
- [Documentation](#documentation)
- [Contributing](#contributing)
- [License](#license)

---

## Highlights

| | |
| --- | --- |
| **Evidence first** | Each supported finding links to stored passages and source URLs. The verifier must quote a cited passage for a supported or contradictory verdict. Other claims stay insufficient. |
| **Bounded by design** | Hard caps on sub-questions (3), parallel workers (2), sources (6), searches (4), model calls (12) and wall-clock time. A run can't run away. |
| **Provider limits** | Each research role has a free primary and fallback. The production configuration permits one specific Meta model as a last resort. Local live calls cannot use it. |
| **Durable jobs** | Postgres holds jobs, events, quotas, evidence and LangGraph checkpoints. Runs survive restarts, and a crashed job's lease is recovered. |
| **Live progress** | REST for commands, Server-Sent Events for replayable progress. A refresh replays saved events. |
| **Human in the loop** | Every report pauses for review: approve, request one revision, or reject. |
| **Abuse limits** | One-use guest identities behind Cloudflare Turnstile, global active and daily caps, and SSRF-checked page fetching. |
| **MCP access** | A Cloudflare Worker exposes the same runs as MCP tools by forwarding to the API. It does not run its own research. |

---

## How a run works

```mermaid
flowchart LR
  V[validate] --> P[plan]
  P --> S[schedule]
  S -->|fan out ≤2| W[worker: search + fetch]
  W --> M[merge]
  M --> S
  S --> X[extract_claims]
  X --> R[verify]
  R --> G{evidence_gate}
  G -->|weak evidence, 1 retry| S
  G --> WR[write]
  WR --> C[validate_citations]
  C --> H{human_review}
  H -->|revise once| WR
  H --> D[complete]
  G -.-> F[fail]
```

1. **Plan.** The planner model splits the question into up to 3 sub-questions with search queries.
2. **Research.** Workers run in parallel (max 2). Each searches Tavily, fetches up to 2 pages through the SSRF-checked fetcher, and stores sources and passages.
3. **Extract and verify.** The researcher model pulls claims that cite passage IDs. The verifier compares each claim with its cited passages. The backend checks the quote, wording, amounts and negation. If extraction or verification fails, the console explains what happened and keeps the source excerpts available.
4. **Evidence gate.** If evidence is too thin, one follow-up search runs, but only when source slots are free and only for new URLs.
5. **Write.** The writer produces a cited report, and citations are checked against the evidence ledger.
6. **Review.** The run pauses as `review_required` until a person approves, revises once, or rejects.

Final statuses: `completed`, `failed`, `cancelled`, `expired` (wall-clock limit), `rejected`.

---

## Architecture

```mermaid
flowchart LR
  Landing["Static landing (/)"] --> Console["React console (/app)"]
  Console -->|REST + SSE| API["FastAPI on Render"]
  MCPClient[MCP client] --> Worker["Cloudflare MCP Worker"]
  Worker -->|guest bearer| API
  API --> Queue["In-process queue consumer"]
  Queue --> Graph["LangGraph research graph"]
  API --> DB[("Neon Postgres")]
  Queue --> DB
  Graph --> Router["LiteLLM Router (free allowlist)"]
  Graph --> Web["Tavily search + SSRF-checked fetch"]
```

- One Uvicorn worker runs one queue consumer. Submissions, reviews and cancellations signal it. The consumer sleeps indefinitely on an empty queue. Only a pending lease or delayed job needs a timed wake.
- **Postgres is the source of truth** for jobs, events, idempotency keys, quotas, evidence and checkpoints. Nothing important lives only in memory.
- Keep provider keys on the server. The browser holds a guest token for the current session.
- The first database-backed request starts asynchronous initialization. Concurrent requests share that work. After a failure, later requests retry with a 5–60 second backoff. The process, docs and liveness endpoint can run without a database connection.

---

## Live deployment

| Surface | Host | URL |
| --- | --- | --- |
| Landing + Research Console | Vercel | https://researchmind-console.vercel.app (`/` landing, `/app` console) |
| API | Render Free, Singapore | https://researchmind-api-sg.onrender.com |
| MCP server | Cloudflare Workers | https://researchmind-mcp.jadhavsumit534.workers.dev |
| Database | Neon Postgres, `aws-ap-southeast-1` | Private (`DATABASE_URL` on Render) |

```bash
curl -fsS https://researchmind-api-sg.onrender.com/api/v1/health/live
```

> Use `/api/v1/health/live` for process health checks. Readiness can initialize Postgres, apply migrations, clean up expired data and start queued work. Check the [rollout safeguards](docs/deployment-report.md) before requesting readiness on a hosted instance. Leave scheduled pings disabled. The first database request after inactivity can take longer.

**Using the demo** consumes a guest entitlement and provider quota. Submit only public, non-sensitive questions. For release testing, follow the [cost and approval checks](docs/deployment-report.md) before starting a run. The production configuration permits a paid last resort.

---

## Repository layout

```text
backend/                FastAPI API (Python 3.13)
  app/api/v1/           HTTP routes: guest, runs, SSE stream, reads, usage, health
  app/graph/            LangGraph nodes, builder, runner, prompts, limits
  app/research/         Evidence ledger, Tavily retrieval, safe page fetch
  app/providers/        LiteLLM Router, model client, mock provider
  app/jobs/             Queue consumer, leases, quotas, persistence, retention
  app/security/         SSRF egress helper
  app/db/               SQLAlchemy models, engine, migration runner
  migrations/           SQL migrations (first database request)
  tests/                Offline unit and integration tests
frontend/               React + Vite Research Console (served at /app)
  landing/              Static landing page (served at /)
mcp-server/             Cloudflare Worker MCP server
evals/                  Offline golden dataset, deterministic checks, DeepEval judge
docs/                   ADRs, engineering story, eval results, status, risks
infra/                  Docker entrypoint
scripts/                Offline test matrix
v1/                     Frozen V1 Streamlit app (not deployed)
.github/workflows/      CI, MCP deploy, manual liveness check
Dockerfile · render.yaml · vercel.json · .env.example
```

---

## Getting started

**Prerequisites:** Python 3.13 (3.15 can't build LiteLLM's native deps yet), Node.js 24, npm. Postgres and Docker are optional: SQLite works locally.

### 1. Backend

```bash
git clone https://github.com/sumitjadhav1703/Multi_agent_research_system.git
cd Multi_agent_research_system

python3.13 -m venv .venv && source .venv/bin/activate
pip install -r backend/requirements.txt
test -e .env || cp .env.example .env   # keep existing local settings private
```

For local API development, verify the shell and local `.env` both point to local storage. Start each service from the repository root in a separate terminal. Use these settings in `.env`.

```bash
USE_MOCK_PROVIDER=true
META_LAST_RESORT_ENABLED=false
DATABASE_URL=sqlite:///./local.db
QUEUE_CONSUMER_ENABLED=true
```

```bash
PYTHONPATH=. uvicorn backend.app.main:app --reload --port 8000
```

Check the local process and database from another terminal.

```bash
curl -fsS http://127.0.0.1:8000/api/v1/health/live
curl -fsS http://127.0.0.1:8000/api/v1/health/ready
```

> The mock provider checks the plumbing (API, queue, SSE, quotas). It can't produce a real research plan, so a mock run ends as `failed`. For real runs, add provider keys and `TAVILY_API_KEY` and set `USE_MOCK_PROVIDER=false`.
>
> Guest sign-up needs `TURNSTILE_SECRET_KEY`. With no secret, the API rejects every guest. For local testing, use Cloudflare's published always-pass test secret `1x0000000000000000000000000000000AA`.

### 2. Frontend

```bash
cd frontend
npm ci
npm run dev        # landing: http://127.0.0.1:5173/  console: http://127.0.0.1:5173/app/
```

Leave `VITE_API_BASE` empty to use the Vite proxy to `127.0.0.1:8000`. See `frontend/.env.example`.

### 3. MCP server (optional)

```bash
cd mcp-server
npm ci
npm test
npm run dev        # set RESEARCHMIND_API_BASE in .dev.vars (see .dev.vars.example) to use a local API
```

---

## Configuration

All backend settings are environment variables, read by `backend/app/core/config.py`. The full annotated list is in [`.env.example`](.env.example).

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | Use `postgresql://` or `postgres://` for durable checkpoints. A driver-qualified SQLAlchemy URL misses the saver selection. Use `sqlite:///…` only for local work. |
| `USE_MOCK_PROVIDER` | `true` for offline and CI, `false` for real models |
| `ALLOW_PAID_MODELS` | Must stay `false`. Configuring Meta as an ordinary role model fails validation. |
| `FREE_MODEL_ALLOWLIST` | Comma-separated LiteLLM model ids every role model must match |
| `PLANNER_* / RESEARCH_* / VERIFIER_* / WRITER_*_MODEL` | Primary and fallback model per role |
| `GROQ_API_KEY`, `OPENROUTER_API_KEY` | Free provider keys (Groq primaries; OpenRouter Nemotron verifier and fallbacks). `NVIDIA_NIM_API_KEY` is optional (supported, not a default). |
| `LLAMA_API_KEY` (or `META_API_KEY`) | Meta Muse paid last resort |
| `TAVILY_API_KEY` | Web search |
| `META_LAST_RESORT_ENABLED` | Off locally. Production requires explicit opt-in, a key, the approved allowlisted Muse model, two transient free-route failures and remaining budget. Auth errors, invalid output, diagnostics and the evaluation role cannot trigger it. |
| `TURNSTILE_SECRET_KEY` | Verifies guest sign-up |
| `CORS_ORIGINS` | Exact console origins, comma-separated. These hosts are also the only accepted Turnstile hostnames. |
| `GLOBAL_MAX_ACTIVE_RUNS` / `GLOBAL_DAILY_RUN_CAP` | Demo load caps |
| `MAX_MODEL_CALLS_PER_RUN` / `MAX_RUN_WALL_CLOCK_SECONDS` | Per-run budgets (model calls are capped at 12 regardless) |
| `QUEUE_POLL_SECONDS` / `QUEUE_IDLE_POLL_SECONDS` | Timing for pending work and database error retries. An empty queue performs no periodic SQL. |
| `DATA_RETENTION_DAYS` | Hide expired runs after two days by default. Database-backed visits trigger batched cleanup at the next known expiry or when the check interval elapses. Active jobs are exempt. |

Frontend (public, build time): `VITE_API_BASE` (API origin) and `VITE_TURNSTILE_SITE_KEY`. Never put a secret in a `VITE_` variable.

---

## API reference

Base path `/api/v1`. Everything except health and guest sign-up needs `Authorization: Bearer <guest_token>`.

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health/live` | Process is up (no DB call) |
| `GET` | `/health/ready` | Checks storage and the consumer when enabled. Returns 503 if unavailable. |
| `POST` | `/guest-identities` | Exchange a Turnstile token for a guest token |
| `POST` | `/research-runs` | Supply `Idempotency-Key`. A new run and a matching replay both return `202`. A replay reuses the original run. A different topic with the same key conflicts. |
| `GET` | `/research-runs/{id}` | Run snapshot: status, budgets, usage |
| `GET` | `/research-runs/{id}/events` | Saved events (replay) |
| `GET` | `/research-runs/{id}/events/stream` | Live SSE stream, with `Last-Event-ID` resume |
| `POST` | `/research-runs/{id}/approve` · `/revise` · `/reject` | Review a paused run |
| `POST` | `/research-runs/{id}/cancel` | Cancel a run |
| `GET` | `/research-runs/{id}/report` | Latest draft or approved report, possibly null |
| `GET` | `/research-runs/{id}/sources` | Source records. Use claim evidence for passages. |
| `GET` | `/research-runs/{id}/claims/{claim_id}/evidence` | Evidence behind one claim |
| `GET` | `/me/usage` | Quota meters and usage ledger totals |
| `GET` | `/evaluation/summary` | Published offline evaluation snapshot |

Interactive docs: `/docs` on any running API.

---

## MCP server

The Worker at `https://researchmind-mcp.jadhavsumit534.workers.dev/mcp` exposes six tools. Each forwards to the API with the caller's guest bearer token.

| Tool | Does |
| --- | --- |
| `create_research_run` | Start a run |
| `get_research_run` | Status and snapshot |
| `get_research_report` | Latest draft or approved report, possibly null |
| `list_research_sources` | Sources for a run |
| `get_claim_evidence` | Evidence for a claim |
| `get_evaluation_summary` | Published eval snapshot |

Details: [`mcp-server/README.md`](mcp-server/README.md).

---

## Testing and CI

From the root, with backend dependencies installed, use a separate environment for V1. Install both Node projects with `npm ci` as shown above. Put `initdb`, `pg_ctl` and `createdb` on `PATH` for the required PostgreSQL checks. Leave `DATABASE_URL` unset and provider keys out of the test shell.

```bash
python3.13 -m venv v1/.venv
v1/.venv/bin/python -m pip install -r v1/requirements.txt
RUN_NODE_SUITES=1 REQUIRE_POSTGRES_TESTS=1 bash scripts/run_offline_suites.sh
```

The [test inventory](docs/TEST_INVENTORY.md) has individual commands, PostgreSQL prerequisites and expected results. For graph changes also run `.venv/bin/python -m evals.graph_quality`.

[GitHub Actions](.github/workflows/tests.yml) runs six jobs on every push and PR: `v1`, `backend` (with `pip check`), `evals`, `mcp`, `docker` (image build) and `frontend`.

Use `scripts/run_offline_suites.sh` with the two Python environments and `RUN_NODE_SUITES=1` to include the frontend and Worker. See the [reliability review](docs/reliability-review.md) and [follow-up checks](docs/review-followup.md).

CI requires PostgreSQL server tools and starts a temporary local cluster for locking and checkpoint recovery tests. Set `REQUIRE_POSTGRES_TESTS=1` to enforce this locally. These tests do not use Neon.

---

## Evaluation

The default deterministic check exercises 45 synthetic runs across all 32 questions. The historical judge results below use the original 20 fixtures covering seven questions. They do not measure live research quality.

| Check | Result |
| --- | --- |
| Historical fixture checks | 20/20 matched |
| Faithfulness (mean) | 0.925 (n=20) |
| Answer relevancy (mean) | 0.700 (n=20) |
| Contextual precision (mean) | 0.833 (n=18) |
| Contextual recall (mean) | 0.667 (n=18) |
| Judge | DeepEval with `meta/muse-spark-1.3-contributor`, 80 scores, 0 errors |
| V1 vs V2 comparison | Not measured |

```bash
PYTHONPATH=. python -m evals.cli deterministic
RM_EVAL_JUDGE=1 PYTHONPATH=. python -m evals.cli judge --confirm-offline   # needs evals/requirements.txt and a judge key
```

[`docs/evals/published-summary.json`](docs/evals/published-summary.json) is the only source for these numbers. The console Evaluation page, the API and the MCP tool all read it. Write-up: [`docs/evals/RESULTS.md`](docs/evals/RESULTS.md).

---

## Deployment

| Target | How it deploys | Config |
| --- | --- | --- |
| **API** (Render) | Auto-deploys on push to `main`. Docker image, one worker, migrations run on the first database request. | [`render.yaml`](render.yaml), [`Dockerfile`](Dockerfile), [`infra/docker-entrypoint.sh`](infra/docker-entrypoint.sh) |
| **Console** (Vercel) | Auto-deploys on push to `main`. Vite builds `/app` and copies the landing page to `/`. | [`vercel.json`](vercel.json) |
| **MCP server** (Cloudflare) | The Action runs on `main` pushes changing `mcp-server/**` or the deploy workflow itself. Manual dispatch is also possible. | [`deploy-mcp-worker.yml`](.github/workflows/deploy-mcp-worker.yml), [`wrangler.jsonc`](mcp-server/wrangler.jsonc) |

Keep credentials out of Git. Both Vite variables are public in the browser bundle.

| Where | Configuration |
| --- | --- |
| Render | `DATABASE_URL`, provider keys, `TAVILY_API_KEY`, `TURNSTILE_SECRET_KEY`, `CORS_ORIGINS` |
| Vercel | `VITE_API_BASE`, `VITE_TURNSTILE_SITE_KEY` |
| GitHub Actions | `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` |

Keep `WEB_CONCURRENCY=1`: each Uvicorn worker would start its own queue consumer, so the entrypoint refuses any other value.

More: [`docs/deployment-report.md`](docs/deployment-report.md).

---

## Security and limits

| Topic | Position |
| --- | --- |
| Quotas | One run per guest identity. Global active and daily caps are enforced in Postgres with conditional updates. |
| Providers | Role models must be on the free allowlist. Each retry and fallback consumes an attempt. Production can use the separately gated Meta route. |
| Secrets | Server-side only. Log fields are redacted. |
| Turnstile | Guest sign-up requires it. The response's hostname must match `CORS_ORIGINS`. |
| SSRF | Page fetches resolve DNS, block private addresses, and connect to the checked IP with an overall read deadline. **Not fully closed:** there is no separate egress proxy (risk R04). |
| Data | Public topics only. Expired jobs become inaccessible before physical deletion. No scheduled cleanup wakes Postgres. |
| Hosting | Free tiers. Cold starts happen, and there is no SLA. |

Open risks and known issues are tracked in [`docs/RISK_REGISTER.md`](docs/RISK_REGISTER.md) and [`docs/BUG_INVENTORY.md`](docs/BUG_INVENTORY.md).

---

## Documentation

| Doc | What it covers |
| --- | --- |
| [Maintenance guide](docs/MAINTENANCE.md) | Release changes, code and test map, safe troubleshooting and future edits |
| [`AGENTS.md`](AGENTS.md) | Full guide for working on this repo (start here) |
| [`docs/engineering-story/`](docs/engineering-story/README.md) | Design narrative: pipeline, retrieval, streaming, cost, security, evaluation |
| [`docs/ADR/`](docs/ADR/) | Architecture decision records |
| [`docs/RISK_REGISTER.md`](docs/RISK_REGISTER.md) · [`docs/BUG_INVENTORY.md`](docs/BUG_INVENTORY.md) | Open risks and bugs |
| [`docs/TEST_INVENTORY.md`](docs/TEST_INVENTORY.md) | What each test suite covers |
| [`docs/deployment-report.md`](docs/deployment-report.md) | Hosts and deploy checks |
| [`docs/IMPLEMENTATION_STATUS.md`](docs/IMPLEMENTATION_STATUS.md) | Milestone history |
| [`docs/RESEARCHMIND_2_0_SOURCE_OF_TRUTH.md`](docs/RESEARCHMIND_2_0_SOURCE_OF_TRUTH.md) | Original 2.0 spec |
| [`v1/README.md`](v1/README.md) | The frozen V1 Streamlit app |

---

## Contributing

1. Branch from `main` and use Python 3.13.
2. Never commit `.env` or any secret.
3. Run the relevant suites (see [Testing and CI](#testing-and-ci)) before opening a PR; CI must be green.
4. When behaviour changes, update the docs that describe it, with real command output and not assumed results.

Issues: https://github.com/sumitjadhav1703/Multi_agent_research_system/issues

---

## License

[MIT](LICENSE)

<div align="center">

[Back to top](#top)

</div>
