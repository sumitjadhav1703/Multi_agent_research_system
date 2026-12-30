# Observability and operations

## Diagnosing startup and latency

Start with the process response. If storage access is authorized, distinguish initialization backoff, a database error and an unavailable consumer. Check [health.py](../../backend/app/api/v1/health.py) and [startup](../../backend/app/main.py) together. Avoid periodic readiness requests.

For a latency report record the revision, environment, cold or warm state, request start, first persisted event, first client event and terminal time. Compare review wait separately from active time. Omit bearer tokens, topics and evidence text. Before enabling a tracing exporter, review [dependency exposure](../dependency-review.md).

**Code:** `backend/app/observability/*` — PARTIALLY IMPLEMENTED · VERIFIED offline (`test_observability.py`)\
**Deploy default:** `OTEL_TRACES_EXPORTER=none` in `render.yaml`  
**Principle:** app must work without paid APM.

---

## What exists

| Signal | Implementation | Status |
|---|---|---|
| Structured JSON logs | logging helpers | IMPLEMENTED |
| Trace / span helpers | OpenTelemetry API usage | IMPLEMENTED |
| Redaction | Strip secrets / sensitive patterns | IMPLEMENTED · VERIFIED |
| Middleware | Request correlation hooks | IMPLEMENTED |
| Research / job ids | Present on job rows & events | IMPLEMENTED |
| Token usage | `usage_ledger` | IMPLEMENTED |
| Retry / failure classes | Provider error mapping | IMPLEMENTED |
| Live OTLP collector | — | NOT VERIFIED / export off |
| Paid monitoring SaaS | — | NOT REQUIRED |

---

## Proposed trace shape

```text
research.run
  ├── planner
  ├── search
  ├── worker.1
  ├── worker.2
  ├── source.extract
  ├── evidence.extract
  ├── claim.verify
  ├── report.generate
  └── evaluation          # offline only; not on public path
```

Spans should carry run id, node name, provider/model alias when known, latency, and error class — **not** full prompts, API keys, or entire HTML bodies.

---

## Operations playbook (demo)

| Symptom | Check |
|---|---|
| Console “Unable to connect” | API awake? CORS origin exact? Turnstile keys? |
| ready returns 503 (`not_ready`, database `starting` or `unavailable`) | `DATABASE_URL` / Neon awake (scale-to-zero); next database-backed request retries initialization after backoff |
| 429 / provider errors | Free-tier RPM; fallback allowlist; do not enable paid |
| Quota errors | Expected after one guest run |
| Stale SSE | REST reconcile; Last-Event-ID; job terminal state |
| Duplicate model charges after restart | Known at-least-once; inspect attempts |

---

## Lightweight monitoring options

1. Render + Neon dashboards (free tier history limited).  
2. Structured logs drained optionally later.  
3. Use `/api/v1/health/live` to check process liveness without touching Neon. Readiness checks may wake the database. No scheduled keep-awake requests are configured.
4. OTLP only when an endpoint is configured deliberately.

Do not conflate observability spans with DeepEval quality scores.

---

## Known gaps

- No measured hosted trace backend  
- No alerting SLO  
- Heartbeat/SSE metrics not aggregated  
- Worker edge logs separate from API logs  

Status remains **demo-operable**, not “production observability complete.”
