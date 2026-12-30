# Deployment and infrastructure

The original deployment demonstrates the topology. Verify every new release independently.
**Live Singapore profile:** documented in [`../deployment-report.md`](../deployment-report.md)  
**Artifacts:** `Dockerfile`, `infra/docker-entrypoint.sh`, `render.yaml`, `vercel.json`, `mcp-server/wrangler.jsonc`, `.github/workflows/` (`tests.yml`, `deploy-mcp-worker.yml`, `keep-api-awake.yml`)  
**External doc check:** Render / Neon / Cloudflare / Vercel — 2026-11-08

---

## Target topology

```mermaid
flowchart TB
  User --> Vercel[Vercel Hobby sin1]
  User --> MCPClient[MCP clients]
  Vercel --> Render[Render Free Docker singapore]
  MCPClient --> CF[CF Workers]
  CF --> Render
  Render --> Neon[Neon aws-ap-southeast-1]
  Render --> LLMs[Free allowlisted providers]
  Render --> Tavily[Tavily]
```

| Surface | URL | Status |
|---|---|---|
| Console | https://researchmind-console.vercel.app | Live HTML shell documented |
| API | https://researchmind-api-sg.onrender.com | Live health/ready documented |
| MCP | https://researchmind-mcp.jadhavsumit534.workers.dev | Deployed forwarder documented |
| Neon | `lively-star-88380432` | Wired |

Oregon/US experiments were deleted (user request for Singapore).

---

## Render investigation

| Topic | Finding (docs 2026-11-08) | ResearchMind approach |
|---|---|---|
| Free Web Services | 0.1 CPU / 512 MB; sleep 15 min idle; ~1 min wake; 750 instance-hours/mo | Accepted for Profile A |
| Starter/Standard | Paid; no sleep | Upgrade only if measured |
| Docker | Supported | `Dockerfile` + entrypoint |
| Persistent disk | Not on Free | Neon only |
| Background workers | Separate service / paid concerns | **In-process** queue consumer |
| SSE | HTTP long-lived; sleep still applies | Durable events in Neon |
| Health checks | Supported | `/api/v1/health/live` |
| Ephemeral FS | Yes | No critical data on disk |
| `WEB_CONCURRENCY` | Must be 1 | Entrypoint refuses otherwise |
| Region | singapore | `render.yaml` (service `researchmind-api-sg`, `plan: free`, `autoDeployTrigger: commit`, `numInstances: 1`) |

Free Render Postgres expires ~30 days — **rejected** in favor of Neon.

### Job durability pattern — IMPLEMENTED

1. `POST` run inserts `research_jobs` + idempotency key; returns 202.  
2. The first database-backed request prepares the store and starts the consumer. It leases with `FOR UPDATE SKIP LOCKED`.
3. Heartbeats renew leases. A pending lease expiry can wake recovery. An empty queue waits without polling.
4. LangGraph checkpoints in Postgres.  
5. Events append for SSE replay.  
6. Restart mid-LLM → at-least-once (documented).  

Not used: in-memory queues, FastAPI BackgroundTasks as sole durability, temp FS for jobs.

---

## Neon investigation

| Topic | Free plan (docs 2026-11-08) |
|---|---|
| Compute | 100 CU-hours/project/month; scale to zero after 5 min |
| Storage | 1 GB/project; 20 GB account cap |
| Pooling | PgBouncer available; checkpointer may need direct URL — **NOT MEASURED** which string is used in prod beyond “DATABASE_URL set” |
| pgvector | Available in Neon generally; **not used** by ResearchMind first release |

Hitting CU-hours suspends compute until next period or upgrade — data not auto-deleted per Neon FAQ notes.

---

## Vercel investigation

| Topic | Notes |
|---|---|
| Hobby static SPA | `vercel.json` builds `frontend/` into `frontend/dist`; console served under `/app`, portfolio landing at `/` |
| Env | `VITE_API_BASE`, `VITE_TURNSTILE_SITE_KEY` only |
| SSE | Browser talks to **Render**, not through Vercel functions |
| CORS | API must allow exact console origin |
| Region | `sin1` per deployment-report; not set in `vercel.json` |

---

## Docker

| Item | Detail |
|---|---|
| Base | Python 3.13 slim |
| Deps | `backend/requirements.txt` only (no V1 code, no `requirements-fetch.txt`; fetch lives in `backend/app/research/fetch.py`) |
| User | uid 10001 |
| Start | `infra/docker-entrypoint.sh` → Uvicorn `backend.app.main:app` |
| Port | `$PORT` |
| Healthcheck | none in Dockerfile; Render uses `healthCheckPath: /api/v1/health/live` |
| CI | `docker` job runs `docker build .` (no push) |

---

## Platform comparison (selection rationale)

| Platform | Python+Docker | SSE | Free durable DB story | Selected? |
|---|---|---|---|---|
| Render + Neon | Yes | Yes | Neon ongoing free caps | **Yes** |
| Railway | Yes | Yes | Usage-based; not first pick | Alternative |
| Fly.io | Yes | Yes | More ops; not first pick | Alternative |
| Streamlit Cloud | V1 only (V1 is not currently deployed) | N/A | N/A | V1 baseline only |

Do not pick a host only because marketing says “free.” Render Free sleep and Neon CU-hours are real limits.

---

## Zero-cost prototype vs interview-demo minimum

| Profile | Config |
|---|---|
| **A — free-tier targets** | Render Free + Neon Free + Vercel Hobby + CF Free + free role models with a gated production Meta exception |
| **B — interview reliability** | Same topology with Turnstile and verified routes. Allow time for a cold start. |

Cold start, RSS, and hosted p95 remain **NOT MEASURED**.

---

## Deployment checklist

Use the [release procedure](../deployment-report.md) for approvals, rollback and version checks. A merge to `main` can deploy all three services. Record each version once and watch for duplicate Worker triggers.

Separate process health from storage health. `GET /api/v1/health/live` avoids database access. A first request to `/api/v1/health/ready` can apply [0003](../migration-0003.md), start queued work and clean expired data. Make the recovery decision before exposing the new version to traffic.

For an approved smoke test, establish the cost boundary before creating a guest run. Test duplicate submissions and quota exhaustion with synthetic identities offline. Keep credentials in the appropriate host dashboards.

## Deployment risks

| Risk | Mitigation |
|---|---|
| Render sleep | No scheduled keep-awake pings. Expect a cold start. Use liveness for process checks and readiness only when a database wake is intended. |
| Neon scale-to-zero + Render wake | Compounded latency — NOT MEASURED |
| Single Uvicorn worker | Simplicity; no HA |
| Free provider churn (OpenRouter/NVIDIA limits) | Recheck availability and billing before an authorized demo |
| SSRF residual | Risk register; no “secure egress” claim |
| Docs drift (M7 “not deployed” vs live URLs) | Prefer deployment-report + status gate header |
