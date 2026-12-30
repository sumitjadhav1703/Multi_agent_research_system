# Benchmarking and performance methodology

**Rule:** record actual numbers only. Until measured, status is **NOT MEASURED**.

**Environments of interest:**

| Env | Role |
|---|---|
| Local Python 3.13 + mock provider | Offline functional |
| Local throwaway Postgres | SKIP LOCKED / checkpoint |
| Render Free singapore + Neon ap-southeast-1 | Hosted demo |
| V1 Streamlit path | Baseline comparison |

---

## Reproducibility checklist

For every benchmark row eventually filled:

- Date (Asia/Calcutta or explicit offset)  
- Git commit SHA  
- Hardware / host plan (e.g., Render Free 0.1 CPU / 512 MB)  
- Model IDs + provider  
- `USE_MOCK_PROVIDER`  
- Dataset version / question ids  
- Number of runs  
- Measurement method (wall clock, server timestamps, browser)  
- Limitations (cold start included? search live?)  

Keep questions, source snapshots, and model configs constant across V1 vs V2 comparisons.

---

## Metric catalog

### Retrieval

| Metric | How to measure | Status |
|---|---|---|
| Search latency | Server timestamps around Tavily | NOT MEASURED |
| Relevant sources count | Human labels @K | NOT MEASURED |
| Duplicate source ratio | Canonical URL collisions / total | NOT MEASURED |
| Extraction success | fetch_status ok / attempted | NOT MEASURED (live) |
| Precision / Recall / MRR / NDCG | Labeled set | NOT MEASURED |

### Agent execution

| Metric | Status |
|---|---|
| Planner / worker / verify / write latency | NOT MEASURED |
| Parallel vs sequential wall time | NOT MEASURED |
| Tool-call count / iterations | Instrumentable from events; NOT MEASURED aggregate |
| Verification time | NOT MEASURED |

### Model infrastructure

| Metric | Status |
|---|---|
| Provider latency | NOT MEASURED |
| Fallback frequency | NOT MEASURED (logs possible) |
| Token in/out | Ledger fields; hosted aggregate NOT MEASURED |
| Estimated cost USD | List-price when tokens/search measured; null/unknown otherwise |
| Provider failure rate | NOT MEASURED |

### Complete workflow

| Metric | Status |
|---|---|
| Total research duration | NOT MEASURED |
| p50 / p95 | NOT MEASURED |
| Completion rate | NOT MEASURED |
| Partial-result recovery | VERIFIED in unit tests; hosted NOT MEASURED |
| API request count per run | NOT MEASURED |

### Infrastructure

| Metric | Status |
|---|---|
| Memory / CPU on Render | NOT MEASURED |
| Worker concurrency effectiveness | Bound=2; NOT MEASURED |
| DB query latency (Neon) | NOT MEASURED |
| SSE reconnect behavior hosted | NOT MEASURED |
| Cold start | Official ~1 min after 15 min idle; **local measurement NOT MEASURED** |

---

## Comparison matrix (to fill later)

| System | Description | Quality | Latency | Cost | Status |
|---|---|---|---|---|---|
| V1 four-stage | Sequential Streamlit | NOT MEASURED | NOT MEASURED | NOT MEASURED | Baseline code frozen |
| Multi-source V2 | ≤6 sources | NOT MEASURED | NOT MEASURED | NOT MEASURED | Code IMPLEMENTED |
| Parallel V2 | ≤2 workers | NOT MEASURED | NOT MEASURED | NOT MEASURED | Code IMPLEMENTED |
| Evidence-verified V2 | Claims + citations | NOT MEASURED | NOT MEASURED | NOT MEASURED | Code IMPLEMENTED |

---

## Offline checks at `d68c4f3`

| Signal | Evidence |
|---|---|
| V1 unittest | 16 tests (CI `v1` job) |
| V2 backend unittest | 257 tests including disposable PostgreSQL, mock provider (CI `backend` job) |
| Frontend vitest | 59 tests + production build (CI `frontend` job) |
| MCP vitest | 36 tests (CI `mcp` job) |
| Eval unit tests | 25 passed, optional DeepEval constructor skipped in the backend environment |
| Eval fixtures | 45 deterministic fixtures covering 32 cases. Historic judge input remains 20 fixtures. |

The [first comparison](../reliability-review.md) recorded 26 → 0 SQLite statements over one settled idle second with a 50 ms test interval. Two workers fetching identical pages made 4 → 2 fetches. An authenticated source read used 7 → 3 SQL statements. The accelerated interval cannot predict Neon savings.

The [follow-up](../review-followup.md) ran 15 scripted topics three times after warm-up for each revision. Median graph time rose from 44.75 to 51.40 ms. Simulated searches fell from 23 to 20 and model attempts from 76 to 67 per set. This isolates validation overhead and excludes storage, streaming and network latency. Hosted speed and cost remain unknown.

---

## Suggested first measurement protocol (do not invent results)

1. Separate process wake, database initialization and research time. Liveness alone leaves the database asleep.
2. Use mocked providers locally. A live request requires prior approval and consumes quota.
3. Record timestamps: 202 response, first SSE event, terminal event.  
4. Separate cold and warm samples. Report sample counts and medians. Use larger samples for tail estimates.
5. Export usage_ledger tokens if present; list-price cost when measurable, else leave cost null/unknown.  
6. Write results into `docs/evals/` or append this file with commit SHA — never overwrite with guesses.
