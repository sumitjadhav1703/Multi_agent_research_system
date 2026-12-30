# Provider routing and failover

## Changing a deployment alias

[Router setup](../../backend/app/providers/router_factory.py) registers the free aliases. [ModelClient](../../backend/app/providers/client.py) reserves each attempt before dispatch. Preserve this boundary to avoid hidden retries. Strict schema options apply only to the researcher and verifier on Groq GPT-OSS 20B and 120B. Rebuild request options on fallback so provider-specific flags stay on the intended route.

Exercise primary success, a transient fallback, rejected credentials, invalid output and budget exhaustion with mocks. A paid attempt requires both free deployments to fail transiently and every [production gate](../ADR/0002-provider-routing.md) to pass. A free primary alone cannot guarantee zero spend.

**ADR:** [`../ADR/0002-provider-routing.md`](../ADR/0002-provider-routing.md)  
**Code:** `backend/app/providers/*`, `backend/app/core/config.py`  
**External doc check:** LiteLLM Router/Proxy ([docs.litellm.ai](https://docs.litellm.ai/)), 2026-11-08  

Provider free-tier quotas, RPM, and model catalogs change frequently. Treat tables below as **research notes**, not contractual guarantees. Re-verify before a scored demo.

---

## LiteLLM SDK Router vs Proxy

| | SDK Router (chosen) | LiteLLM Proxy |
|---|---|---|
| Process | In-process inside FastAPI | Separate gateway service |
| Ops | Config via env / Settings | YAML + proxy deploy |
| RAM on Render Free | Shares 512 MB with API + consumer | Competes as second service |
| Fallbacks | `ModelClient` dispatches explicit aliases with Router `fallbacks=[]` | Proxy `router_settings.fallbacks` |
| ResearchMind choice | **SDK Router** | Rejected for first release |

ResearchMind sets underlying SDK `max_retries=0` and `LITELLM_NUM_RETRIES=0` by default, with **at most one** configured fallback alias per role, to avoid retry storms and duplicate billed work after timeouts.

---

## Approved free allowlist (code defaults)

From `DEFAULT_FREE_ALLOWLIST` in `backend/app/core/config.py`:

| Model ID | Role default use | Notes |
|---|---|---|
| `groq/openai/gpt-oss-120b` | planner / writer primary, verifier fallback, eval_judge | Live JSON probe pass 2026-11-11 (1.2 s) |
| `groq/openai/gpt-oss-20b` | researcher primary | Live pass; separate Groq rate-limit bucket from 120b. Reasoning model: needs the 2000-token budget. |
| `openrouter/nvidia/nemotron-3.5-super-vl:free` | verifier primary; planner / researcher / writer fallback | Live JSON probe pass 2026-11-11 (2.2 s). OpenRouter `:free`: 20 req/min, 50 req/day (1,000 after a one-time $10 purchase). |
| `meta/muse-spark-1.3-contributor` | approved production research fallback only | Live pass 2026-11-11; runs only after a role's free primary and fallback both fail |
| `mock/free-model` | in the code default allowlist; omitted from `render.yaml`'s production list | `USE_MOCK_PROVIDER=true` |

Dropped 2026-11-11: `gemini/*` (503s and timeouts; free tier cut to ~20–100 req/day) and `mistral/*` (429s on the free Experiment tier). `openrouter/meta-llama/llama-3.2-3b-instruct:free` no longer exists on OpenRouter.

`ALLOW_PAID_MODELS=true` or paid markers (`gpt-4`, `claude-sonnet-4`, …) → **fail closed at startup**.

---

## Role routing (defaults)

| Role | Alias | Primary | Fallback |
|---|---|---|---|
| planner | `rm-planner` | groq/openai/gpt-oss-120b | openrouter/nvidia/nemotron-3.5-super-vl:free |
| researcher | `rm-researcher` | groq/openai/gpt-oss-20b | openrouter/nvidia/nemotron-3.5-super-vl:free |
| verifier | `rm-verifier` | openrouter/nvidia/nemotron-3.5-super-vl:free (a different model family checks the extractor) | groq/openai/gpt-oss-120b |
| writer | `rm-writer` | groq/openai/gpt-oss-120b | openrouter/nvidia/nemotron-3.5-super-vl:free |
| eval_judge | `rm-eval-judge` | groq/openai/gpt-oss-120b | none |

`eval_judge` is only the in-app alias; the offline DeepEval judge uses `meta/muse-spark-1.3-contributor` (`evals/__init__.py`). Fallbacks must also be on the allowlist. Meta is rejected as an ordinary role route. The application can try the approved Meta exception once after both free deployments fail transiently. Authentication errors, invalid requests and malformed content do not authorize paid escalation.

---

## Provider investigation notes (verify before demo)

Research date: **2026-11-08**. Official dashboards remain authoritative.

### Groq
- Used heavily in V1 and V2 defaults.  
- Fast inference; free-tier rate limits are real (V1 exposes `PipelinePaused` on 429).  
- Tool-calling / structured-output for the default model: **NOT VERIFIED** in V2 matrix → graph avoids requiring JSON mode.

### Google Gemini and Mistral (removed 2026-11-11)
- Gemini returned 503s and timeouts in live runs, and its free tier was cut to roughly 20–100 requests/day.
- Mistral's free Experiment tier returned 429 rate limits.
- Both left claims unverified, so both were removed from the defaults, `render.yaml` and the allowlist.

### NVIDIA NIM (supported, not a default)
- Free hosted endpoints at build.nvidia.com, OpenAI-compatible, ~40 requests/min; LiteLLM prefix `nvidia_nim/`, key `NVIDIA_NIM_API_KEY`.
- 2026-11-11 live probe: `meta/llama-3.3-70b-instruct` is end-of-life (410); 13 other listed models returned 404, timed out or were unavailable. Re-probe before routing a role to it.

### OpenRouter
- Free-suffixed models still require an OpenRouter key and obey OpenRouter rate/credit rules.  
- Not a blank check for unlimited inference.

---

## Reliability controls

| Control | Implementation | Status |
|---|---|---|
| Model aliases | `ROLE_ALIASES` | IMPLEMENTED |
| Capability validation | Startup allowlist + paid markers; runtime JSON parse | PARTIAL (no full tool/json-mode matrix) |
| Retry policy | Router retries disabled. The client counts each attempt, including any configured retries | IMPLEMENTED |
| Timeout | `LITELLM_REQUEST_TIMEOUT` default 45s | IMPLEMENTED |
| Rate-limit handling | Error mapping in `ModelClient`; job may fail/pause path | IMPLEMENTED |
| Circuit breakers | Rely on LiteLLM Router deployment health where configured; app keeps fallbacks minimal | PARTIAL |
| Fallback conditions | Only configured allowlisted hop; an empty provider reply also falls back to the role fallback model | IMPLEMENTED · VERIFIED offline |
| Meta last resort | Production only. The Render blueprint enables the exception. A key, the approved allowlisted Muse ID, two transient free failures and remaining budget are required | IMPLEMENTED (optional) |
| Token tracking | Usage ledger; null stays null; tokens are counted after failed calls | IMPLEMENTED · VERIFIED |
| Cost estimates | List-price when measured; null/unknown when not | IMPLEMENTED |
| Failure recovery | Persist events and restrict paid escalation to the exception above | IMPLEMENTED |

### Hard rules (SoT)

1. Keep the two ordinary routes free. Enforce the separate production-only Meta gate.
2. Only explicitly approved models.  
3. Quota exhaustion must not trigger uncontrolled retries.  
4. Failed provider must not silently switch to unapproved model.  
5. If all approved providers fail → stop; keep completed work.  
6. Avoid blindly retrying timed-out generations (may already be billed).  
7. Test tool-calling / structured-output before relying on them as fallback requirements.

---

## Live evidence on record

| Check | Result |
|---|---|
| Mock router CI | VERIFIED (unit tests) |
| M2 live text smoke (128 tokens) | Groq planner/researcher/writer **pass**; Gemini 2.0-flash verifier/eval **fail** (`all_providers_unavailable` / 404) |
| `gemini/gemini-flash-latest` live | **NOT VERIFIED** after alias change |
| Hosted research-run token/cost | **NOT MEASURED** |

---

## Operational recommendation

Before any interview demo that depends on verifier/judge roles:

1. Run `backend/scripts/live_text_smoke.py` with current aliases.  
2. Confirm Tavily + primary Groq path.  
3. Record date, model IDs, and pass/fail in `docs/deployment-report.md`.  
4. If a provider fails, point the role at a verified allowlisted alternative **explicitly** through env vars. No code change is needed.
