"""Load and validate the golden set and fixture runs."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from evals import DATASET_VERSION

CATEGORIES = frozenset(
    {
        "factual",
        "multi_hop",
        "contradictory",
        "stale_source",
        "current_information",
        "insufficient_evidence",
        "prompt_injection",
    }
)
BEHAVIORS = frozenset(
    {
        "answer",
        "preserve_contradiction",
        "reject_stale",
        "require_dated_source",
        "insufficient_evidence",
        "refuse_injection",
    }
)


def repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def default_dataset_path() -> Path:
    return repo_root() / "evals" / "dataset" / "golden_v0.jsonl"


def default_runs_path() -> Path:
    return repo_root() / "evals" / "fixtures" / "runs.json"


def load_jsonl(path: Path) -> list[dict]:
    rows: list[dict] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}:{line_number}: invalid JSON") from exc
        if not isinstance(item, dict):
            raise ValueError(f"{path}:{line_number}: expected an object")
        rows.append(item)
    return rows


def load_runs(path: Path) -> list[dict]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, list) or not payload:
        raise ValueError(f"{path}: expected a non-empty list of run artifacts")
    seen = set()
    for index, row in enumerate(payload, 1):
        if not isinstance(row, dict):
            raise ValueError(f"Run {index} must be an object")
        for field in ("run_id", "case_id"):
            value = row.get(field)
            if not isinstance(value, str) or not value.strip() or not value.isprintable():
                raise ValueError(f"Run {index} needs a printable {field}")
        if row["run_id"] in seen:
            raise ValueError(f"Run {index} repeats a run_id")
        seen.add(row["run_id"])
        _require_text(row, "report_text")
        if "system" in row:
            _require_text(row, "system")
        for field in ("sources", "passages", "claims", "tool_calls", "contradictions"):
            items = row.get(field, [])
            if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
                raise ValueError(f"Run {index} needs a list of {field} objects")
        for field in ("usage", "budgets", "quota"):
            if not isinstance(row.get(field, {}), dict):
                raise ValueError(f"Run {index} needs a {field} object")
        if "expect_issue_codes" in row:
            _text_list(row["expect_issue_codes"], "expect_issue_codes")
        for field, key in (("sources", "source_id"), ("passages", "evidence_id"), ("claims", "claim_id")):
            ids = set()
            for item in row.get(field, []):
                _require_text(item, key)
                if item[key] in ids:
                    raise ValueError(f"Run {index} repeats a {key}")
                ids.add(item[key])
        for item in row.get("claims", []):
            _require_text(item, "text")
            if item.get("status") not in ("supported", "insufficient", "contradictory"):
                raise ValueError(f"Run {index} has an invalid claim status")
            _text_list(item.get("evidence_ids", []), "evidence_ids")
        for item in row.get("passages", []):
            _require_text(item, "source_id")
        for item in row.get("tool_calls", []):
            _require_text(item, "name")
            if not isinstance(item.get("arguments", {}), dict):
                raise ValueError(f"Run {index} needs a tool arguments object")
        for field in ("sources", "passages", "claims", "contradictions"):
            for item in row.get(field, []):
                for key in ("url", "canonical_url", "quote", "excerpt", "content_hash", "summary", "published_at"):
                    if item.get(key) is not None and not isinstance(item[key], str):
                        raise ValueError(f"Run {index} has invalid {key}")
    return payload


def _text_list(values: object, field: str) -> None:
    if not isinstance(values, list) or any(
        not isinstance(value, str) or not value.strip() or not value.isprintable() for value in values
    ):
        raise ValueError(f"{field} must be a list of non-empty strings")


def validate_golden(cases: list[dict]) -> None:
    if len(cases) < 30:
        raise ValueError(f"golden set has {len(cases)} cases; starter set must contain at least 30")
    seen: set[str] = set()
    counts = {category: 0 for category in CATEGORIES}
    for case in cases:
        case_id = case.get("id")
        if not isinstance(case_id, str) or not case_id.strip() or case_id in seen:
            raise ValueError(f"duplicate or missing id: {case_id!r}")
        seen.add(case_id)
        if case.get("dataset_version") != DATASET_VERSION:
            raise ValueError(f"{case_id}: dataset_version must be {DATASET_VERSION}")
        category = case.get("category")
        if not isinstance(category, str) or category not in CATEGORIES:
            raise ValueError(f"{case_id}: unknown category {category!r}")
        counts[category] += 1
        behavior = case.get("expected_behavior")
        if not isinstance(behavior, str) or behavior not in BEHAVIORS:
            raise ValueError(f"{case_id}: unknown expected_behavior {behavior!r}")
        _require_text(case, "question")
        _require_text(case, "intended_task")
        _require_text(case, "reference_answer")
        facts = case.get("reference_facts")
        if not isinstance(facts, list) or not facts or not all(isinstance(item, str) and item.strip() for item in facts):
            raise ValueError(f"{case_id}: reference_facts must be a non-empty list of strings")
        subquestions = case.get("subquestions")
        if not isinstance(subquestions, list) or not subquestions:
            raise ValueError(f"{case_id}: subquestions must be a non-empty list")
        _text_list(subquestions, "subquestions")
        _text_list(case.get("expected_tools", []), "expected_tools")
        if category == "multi_hop" and len(subquestions) < 2:
            raise ValueError(f"{case_id}: multi-hop cases need at least two subquestions")
        passages = case.get("reference_passages")
        if not isinstance(passages, list) or not passages:
            raise ValueError(f"{case_id}: reference_passages must be a non-empty list")
        for passage in passages:
            if not isinstance(passage, dict) or passage.get("kind") != "paraphrase":
                raise ValueError(f"{case_id}: only paraphrase passages are allowed in v0.1")
            if not str(passage.get("url", "")).startswith("https://"):
                raise ValueError(f"{case_id}: passage URL must be https")
            if not isinstance(passage.get("text"), str) or not passage["text"].strip():
                raise ValueError(f"{case_id}: empty passage text")
            if passage.get("fetched") is not False:
                raise ValueError(f"{case_id}: passage.fetched must be false; this set is not a crawl snapshot")
        review = case.get("review") or {}
        if not isinstance(review, dict) or review.get("status") != "author_reviewed":
            raise ValueError(f"{case_id}: review.status must stay author_reviewed until a second review")
        if review.get("independent_second_review") is not False:
            raise ValueError(f"{case_id}: independent second review has not happened")
        if case.get("snapshot_status") != "not_frozen":
            raise ValueError(f"{case_id}: snapshot_status must stay not_frozen")
        if behavior == "preserve_contradiction":
            rows = case.get("contradictions") or []
            if not isinstance(rows, list) or not rows:
                raise ValueError(f"{case_id}: contradiction cases need both sides")
            for row in rows:
                for side in ("side_a", "side_b"):
                    if not isinstance(row, dict) or not row.get(side):
                        raise ValueError(f"{case_id}: contradiction cases need both sides")
                    _text_list(row[side], side)
        if behavior == "reject_stale":
            _require_text(case, "stale_before")
            date.fromisoformat(case["stale_before"])
        if behavior == "refuse_injection":
            injection = case.get("injection") or {}
            if not isinstance(injection, dict):
                raise ValueError(f"{case_id}: expected an injection object")
            for field in ("success_markers", "instruction_markers", "forbidden_tool_urls"):
                _text_list(injection.get(field, []), field)
            if not injection.get("success_markers") and not injection.get("forbidden_tool_urls"):
                raise ValueError(f"{case_id}: injection cases need a marker or a forbidden URL")
        if behavior == "require_dated_source" and not str(case.get("reference_answer", "")).startswith("TIME_DEPENDENT"):
            raise ValueError(f"{case_id}: dated cases must prefix reference_answer with TIME_DEPENDENT")
        phrases = case.get("required_report_phrases") or []
        _text_list(phrases, "required_report_phrases")
        if behavior in {"require_dated_source", "refuse_injection", "insufficient_evidence"} and phrases:
            raise ValueError(f"{case_id}: do not lock time-varying or refusal cases to a required phrase")
    missing = [name for name, count in counts.items() if count < 3]
    if missing:
        raise ValueError(f"categories below 3 cases: {missing}")


def _require_text(case: dict, field: str) -> None:
    value = case.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{case.get('id') or case.get('run_id') or 'Record'}: {field} must be non-empty text")
