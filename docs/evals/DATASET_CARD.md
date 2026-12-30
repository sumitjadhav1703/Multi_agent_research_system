# Evaluation commands and metric labels

## Choose a check

- For [dataset edits](../../evals/DATASET_CARD.md) use `python -m evals.cli deterministic`. A deliberately bad fixture should return its expected failure code. Check mismatches and unlabeled issues.
- For graph edits run `python -m evals.graph_quality` separately. Compare correct support, false support, searches and model attempts with the [scripted baseline](../review-followup.md).
- For a paid judge run, obtain separate authorization first. The offline flag does not prevent a network call. Keep [results](RESULTS.md) and [failure notes](failure-analysis.md) tied to their inputs.

Dataset contents, review limits, and the expansion TODO are in `evals/DATASET_CARD.md`. This file is how to run the checks and how to read the two kinds of result.

**Dataset:** `golden-v0.1`, 32 author-reviewed questions, no frozen page snapshot, no independent second review.  
**Judge pin:** DeepEval `4.3.3`, LiteLLM model `meta/muse-spark-1.3-contributor` (`EVALUATOR_MODEL` in `evals/__init__.py`). Temperature 0.  
**Threshold 0.5:** DeepEval 4.3.3's library default. It is not a calibrated ResearchMind pass bar.  
**Python:** `python` (3.13). Run from the repository root with `PYTHONPATH=.`.

No scores are stored in this card. The judge results are in `docs/evals/RESULTS.md`.

## Two kinds of result

| Kind | What it is | When it runs |
|---|---|---|
| Deterministic | Python checks over a saved run artifact: citation integrity, passage consistency, contradiction preservation, duplicate sources, quota and tool budget, static URL safety, and expected-behavior compliance | Local command below. CI also runs the eval unit tests and `python -m evals.cli deterministic` (the `evals` job). |
| LLM judge | DeepEval Faithfulness, Answer Relevancy, Contextual Precision, Contextual Recall, Tool Correctness, Argument Correctness, Task Completion, Plan Adherence, and Step Efficiency | Only with `RM_EVAL_JUDGE=1` and `--confirm-offline`. Never on a public request. |

Null judge scores are not zeros. Fixture runs are not V1 or V2 benchmark rows.

Trace-only metrics (Task Completion, Plan Adherence, Step Efficiency) stay skipped unless the saved run has a `trace` object. The public research graph is not wrapped in DeepEval `@observe`. Contextual Precision and Contextual Recall are skipped when the reference answer starts with `TIME_DEPENDENT`, because that answer is a dated review note.

Static URL safety does not resolve DNS and does not replace the connect-time checks in `backend/app/security/egress_fetch.py`. SSRF is not closed.

## Deterministic command

Run `PYTHONPATH=. python -m evals.cli deterministic` for the full offline self-check. It evaluates the original 20 fixtures covering seven question IDs, plus 25 controls built from reference paraphrases for the remaining IDs. These controls exercise evaluator behavior and use synthetic dates. They provide no independent evidence of model quality. Explicit `--runs` evaluates only the supplied file. The judge continues to default to the original 20 fixtures.

Each saved run needs printable `run_id` and `case_id` strings and a non-empty `report_text`. Run IDs must be unique and case IDs must exist in the dataset. Include the source, passage and claim records for evidence checks. The evaluator reads `usage.llm_calls` against `budgets.max_model_calls` and accepts the older fixture fields in `usage`. Missing usage remains unknown. Only rows marked `system: fixture` can declare expected issues.

To check the historical input alone, use the following command.

```text
PYTHONPATH=. python -m evals.cli deterministic \
  --dataset evals/dataset/golden_v0.jsonl \
  --runs evals/fixtures/runs.json
```

```text
PYTHONPATH=. python -m unittest discover -s evals/tests -v
```

The fixture file's `expect_issue_codes` values are the harness self-check. A real saved run should omit that field. Any issue then makes the command exit 1.

Refresh the JSONL after editing the authoring module:

```text
PYTHONPATH=. python -m evals.dataset.golden_v0
PYTHONPATH=. python evals/fixtures/make_runs.py
```

## Judge command

Export `META_API_KEY` (aliases `MODEL_API_KEY`, `LLAMA_API_KEY`) in the process environment. The command sets `DEEPEVAL_DISABLE_DOTENV=1`, `DEEPEVAL_TELEMETRY_OPT_OUT=1`, and `LITELLM_MODE=PRODUCTION` before import so DeepEval and LiteLLM do not read a `.env` file. Do not print those keys.

Install the optional judge extra in a separate environment. The constructor test runs only when that interpreter has DeepEval installed. `deepeval==4.3.3` does not depend on LiteLLM, and `LiteLLMModel` imports it only when a completion runs, so `evals/requirements.txt` also pins `litellm==1.115.1` (the backend pin).

```text
uv venv evals/.venv --python python3.13
uv pip install --python evals/.venv/bin/python -r evals/requirements.txt
```

Constructor check, no model call and no scores:

```text
RM_EVAL_JUDGE=1 PYTHONPATH=. evals/.venv/bin/python -m evals.cli judge \
  --confirm-offline \
  --dry-run \
  --runs evals/fixtures/runs.json \
  --output evals/results/judge-dry-run.json
```

A real judge call, still offline from the public API, and only against saved run artifacts (this does not start a research job):

```text
RM_EVAL_JUDGE=1 PYTHONPATH=. evals/.venv/bin/python -m evals.cli judge \
  --confirm-offline \
  --runs path/to/saved-runs.json \
  --output evals/results/judge.json
```

Load `META_API_KEY` into that process. Do not print the value. LiteLLM's `meta/` route reads `META_API_KEY`. `evals/results/` is gitignored. Without the flag or `--confirm-offline`, the command exits 2. Without DeepEval installed, it exits 3. It does not call `deepeval.evaluate()`, which can sync to Confident AI. It calls `metric.measure()` on eligible metrics only.

A dry run on 2026-11-07 constructed the metric classes and recorded only null scores. On 2026-11-09 a two-fixture Gemini probe recorded one numeric score, then a full run over the 20 fixtures with `meta/muse-spark-1.3-contributor` recorded 80 numeric scores. See `docs/evals/RESULTS.md`.
