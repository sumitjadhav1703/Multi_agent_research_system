# ADR 0002 — LiteLLM SDK Router and free-only role aliases

- **Status:** Accepted for Milestone 1  
- **Date:** 2026-11-07  
- **Related:** ADR 0001, source-of-truth §3

## Decision

Use the **LiteLLM Python SDK `Router` inside FastAPI** (not a separate LiteLLM Proxy) with:

- Role aliases: `rm-planner`, `rm-researcher`, `rm-verifier`, `rm-writer`, `rm-eval-judge`
- Config-only model IDs via environment variables
- Strict `FREE_MODEL_ALLOWLIST` plus paid-marker denylist for **role primary/fallback** deployments
- `ALLOW_PAID_MODELS` must remain false (startup fails closed if true)
- `num_retries=0` on the Router by default; at most one configured **free** fallback hop per role
- The only paid exception is `meta/muse-spark-1.3-contributor`. Its allowlist entry never makes it eligible as a role primary or fallback.

- `USE_MOCK_PROVIDER=true` for CI / offline tests

**Current enforcement.** Meta remains in the configured allowlist for compatibility but cannot be selected as an ordinary primary or fallback. Only the approved Muse model is eligible for a paid production call after transient failures on both free deployments. The exception also requires explicit enablement, credentials and remaining budget. Every attempt, including a retry, consumes a slot.

## Consequences

- Provider/model changes do not require graph/node edits.
- CI never consumes provider quotas.
- Live tool-calling / structured-output capability per provider remains **unverified** until credentials are available; illustrative free model IDs in defaults must pass capability tests before a public demo relies on them.
- Meta Muse Spark Contributor last-resort is the lowest-cost Spark chat tier; Contributor mode may allow Meta to train on prompts/completions. It is engineering last-hop resilience, not a marketed paid product tier.

## Changes since acceptance

An empty reply may move to the free fallback. Empty or invalid responses, authentication failures, unsupported capabilities and invalid requests do not qualify for paid escalation. Only production graph roles can use the exception. Local operation, diagnostics and `eval_judge` are excluded. The [offline judge](../evals/DATASET_CARD.md) has its own billing controls.

[Render](../../render.yaml) enables the last resort. Local defaults disable it. No caller can request a free-only guarantee for one run. For new models, inspect [settings](../../backend/app/core/config.py) and [dispatch](../../backend/app/providers/client.py), then test both fallback paths, failure categories, strict output compatibility and attempt exhaustion. See the [test map](../MAINTENANCE.md).

**Update (2026-11-11):** Gemini and Mistral were removed after live runs: Gemini returned 503s and timeouts, Mistral returned 429s, and claims went unverified. The replacement routes at that point were as follows. Check the configuration files for later changes.
- Groq `gpt-oss-120b` for planner and writer, and `gpt-oss-20b` for researcher.
- OpenRouter `nvidia/nemotron-3.5-super-vl:free` for verifier, so a different model family checks the claims.
- OpenRouter Nemotron as the free fallback for planner, researcher and writer. NVIDIA NIM is supported (`nvidia_nim/`) but not a default: its models 404'd or timed out in live probes.
- Meta Muse as the owner-approved paid last resort, now enabled (`META_LAST_RESORT_ENABLED=true`).
