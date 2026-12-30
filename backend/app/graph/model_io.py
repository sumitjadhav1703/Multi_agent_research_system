"""Bounded role completions. JSON is parsed in-process; provider JSON mode is not required."""
from __future__ import annotations

from typing import Any

from backend.app.graph.events import emit
from backend.app.graph.parsing import parse_json_object
from backend.app.graph.state import empty_usage
from backend.app.cost_estimate import refresh_estimated_cost
from backend.app.providers.errors import ModelClientError
from backend.app.providers.usage import extract_usage

RoleName = str


def complete_json(
    client: Any,
    usage: dict[str, Any] | None,
    *,
    role: RoleName,
    messages: list[dict[str, str]],
    max_tokens: int,
    max_model_calls: int,
    events: list[dict] | None = None,
) -> tuple[dict | None, dict[str, Any], str | None]:
    def warn(code: str) -> None:
        if events is not None:
            events.append(emit("warning", role, {"code": code}))

    current = dict(usage or empty_usage())
    if int(current.get("llm_calls") or 0) >= max_model_calls:
        warn("model_budget")
        return None, current, "model_budget"
    initial = current["llm_calls"] = int(current.get("llm_calls") or 0)

    def check_budget() -> None:
        if current["llm_calls"] >= max_model_calls:
            raise ModelClientError("Model budget exhausted.", error_class="model_budget")

    def charge(raw: Any) -> None:
        nonlocal current
        current = _add_usage(current, extract_usage(raw))

    try:
        response = client.complete(
            role, messages, max_tokens=max_tokens, temperature=0,
            structured=role in {"researcher", "verifier"},
            before_attempt=check_budget, record_attempt=charge,
        )
    except ModelClientError as exc:
        if current["llm_calls"] == initial and exc.error_class != "model_budget":
            current = record_usage(current, None)
        if exc.error_class in {"rate_limit", "model_budget"}:
            warn(exc.error_class)
        return None, current, exc.error_class
    if getattr(response, "fallback_used", False):
        warn("provider_fallback")
    updated = current if current["llm_calls"] != initial else record_usage(current, response)
    try:
        if getattr(response, "finish_reason", None) in ("length", "content_filter"):
            raise ValueError("Incomplete response")
        parsed = parse_json_object(response.content)
        key = {"planner": "subquestions", "researcher": "claims", "verifier": "results", "writer": "sections"}.get(role)
        if key and not isinstance(parsed.get(key), list):
            raise ValueError("Missing result list")
        return parsed, updated, None
    except (ValueError, RecursionError):
        warn("invalid_output")
        return None, updated, "invalid_output"


def record_usage(usage: dict[str, Any], response: Any) -> dict[str, Any]:
    """Count the call. Unknown token totals stay unknown instead of becoming zero.

    token_usage_complete goes False once any call lacks usage and stays False as a
    signal that totals are a lower bound; tokens from later calls are still summed.
    """
    return _add_usage(usage, getattr(response, "usage", None))


def _add_usage(usage: dict[str, Any], token_usage: Any) -> dict[str, Any]:
    updated = dict(usage)
    updated["llm_calls"] = int(updated.get("llm_calls") or 0) + 1
    for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
        value = getattr(token_usage, key, None)
        if value is None:
            updated["token_usage_complete"] = False
        else:
            updated[key] = int(updated.get(key) or 0) + value
    return refresh_estimated_cost(updated)
