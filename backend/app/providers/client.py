"""Internal model-client interface over LiteLLM Router role aliases."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from backend.app.observability import start_span

from backend.app.core.config import APPROVED_META_MODEL, RoleName, Settings, get_settings
from backend.app.providers.errors import (
    AllProvidersUnavailable,
    InvalidRequestError,
    ModelClientError,
    ProviderAuthError,
    ProviderRateLimitError,
    UnsupportedCapabilityError,
)
from backend.app.providers.mock_router import (
    MockAuthError,
    MockChoice,
    MockInvalidRequestError,
    MockMessage,
    MockRateLimitError,
    MockResponse,
    MockTimeoutError,
    MockUsage,
)
from backend.app.providers.router_factory import alias_for_role, create_router
from backend.app.providers.usage import TokenUsage, extract_usage

LastResortComplete = Callable[..., Any]

# Meta last-resort is for live research graph LLM nodes only — not offline eval_judge.
GRAPH_LAST_RESORT_ROLES: frozenset[RoleName] = frozenset(
    {"planner", "researcher", "verifier", "writer"}
)


@dataclass(frozen=True)
class ModelResponse:
    content: str
    role: RoleName
    alias: str
    model: str | None
    usage: TokenUsage
    raw: Any = None
    last_resort: bool = False
    fallback_used: bool = False
    finish_reason: str = "unknown"


def _structured_options(model: str | None, role: str) -> dict[str, Any]:
    """Only request strict decoding on compatible deployments."""
    if model not in {"groq/openai/gpt-oss-20b", "groq/openai/gpt-oss-120b"}:
        return {}
    string = {"type": "string"}
    if role == "researcher":
        key = "claims"
        fields = {"text": string, "evidence_ids": {"type": "array", "items": string}}
    elif role == "verifier":
        key = "results"
        fields = {
            "claim_id": string, "supporting_quote": string, "verification_reason": string,
            "status": {"type": "string", "enum": ["supported", "insufficient", "contradictory"]},
        }
    else:
        return {}
    item = {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}
    schema = {
        "type": "object", "properties": {key: {"type": "array", "items": item}},
        "required": [key], "additionalProperties": False,
    }
    return {
        "reasoning_effort": "low",
        "response_format": {"type": "json_schema", "json_schema": {"name": role, "strict": True, "schema": schema}},
    }


class ModelClient:
    """Role-based completion client. Model IDs live in Settings, not call sites."""

    def __init__(
        self,
        settings: Settings | None = None,
        router: Any | None = None,
        *,
        last_resort_complete: LastResortComplete | None = None,
    ):
        self.settings = settings or get_settings()
        self.router = router if router is not None else create_router(self.settings)
        self._last_resort_complete = last_resort_complete

    def complete(
        self,
        role: RoleName,
        messages: list[dict[str, str]],
        *,
        tools: list[dict[str, Any]] | None = None,
        response_format: dict[str, Any] | None = None,
        max_tokens: int | None = None,
        temperature: float = 0.0,
        before_attempt: Callable[[], None] | None = None,
        record_attempt: Callable[[Any], None] | None = None,
        primary_only: bool = False,
        structured: bool = False,
    ) -> ModelResponse:
        if role not in self.settings.role_models():
            raise InvalidRequestError(f"Unknown role '{role}'.")
        alias = alias_for_role(role)
        primary, fallback = self.settings.role_models()[role]
        kwargs: dict[str, Any] = {
            "temperature": temperature,
            "num_retries": 0,
        }
        if max_tokens is not None:
            kwargs["max_tokens"] = max_tokens
        if tools is not None:
            kwargs["tools"] = tools
        if response_format is not None:
            kwargs["response_format"] = response_format

        with start_span(
            "provider.call",
            role=role,
            alias=alias,
            primary_model=primary,
            fallback_model=fallback or "none",
            retries_configured=self.settings.litellm_num_retries,
            retry_count="unknown",
            fallback_used="unknown",
            model="unknown",
            prompt_tokens="unknown",
            completion_tokens="unknown",
            total_tokens="unknown",
        ) as span:
            from backend.app.graph.control import control, remaining_timeout

            aliases = [alias]
            if fallback and not primary_only:
                aliases.append(f"{alias}-fallback")
            eligible = len(aliases) == 2
            for deployment in aliases:
                options = {}
                if structured and not self.settings.use_mock_provider and not tools and response_format is None:
                    options = _structured_options(primary if deployment == alias else fallback, role)
                for attempt in range(self.settings.litellm_num_retries + 1):
                    if before_attempt:
                        before_attempt()
                    kwargs["timeout"] = remaining_timeout(self.settings.litellm_request_timeout)
                    if reserve := control.get().reserve_model:
                        reserve()
                        kwargs["timeout"] = remaining_timeout(kwargs["timeout"])
                    raw = None
                    try:
                        raw = self.router.completion(model=deployment, messages=messages, **kwargs, **options)
                    except Exception as exc:
                        mapped = self._map_exception(exc)
                        if not _transient(exc):
                            raise mapped from exc
                        if attempt < self.settings.litellm_num_retries:
                            continue
                        break
                    finally:
                        if record_attempt:
                            record_attempt(raw)
                    if _extract_content(raw) is not None or (tools and _has_tool_calls(raw)):
                        return self._build_response(role=role, alias=alias, raw=raw, primary=primary,
                                                    fallback=fallback, span=span, last_resort=False,
                                                    allow_tools=bool(tools), used_fallback=deployment != alias)
                    eligible = False
                    mapped = UnsupportedCapabilityError("Model returned empty or malformed content.")
                    break

            if not eligible or not self._should_try_last_resort(role, mapped):
                span.set(**{"error.code": type(mapped).__name__})
                raise mapped
            if before_attempt:
                before_attempt()
            remaining_timeout(self.settings.litellm_request_timeout)
            if reserve := control.get().reserve_model:
                reserve()
            kwargs["timeout"] = remaining_timeout(self.settings.litellm_request_timeout)
            raw = None
            try:
                raw = self._invoke_last_resort(messages=messages, **kwargs)
            except Exception as exc:
                raise self._map_exception(exc) from exc
            finally:
                if record_attempt:
                    record_attempt(raw)
            return self._build_response(role=role, alias=alias, raw=raw, primary=primary,
                                        fallback=fallback, span=span, last_resort=True)

    def _build_response(
        self,
        *,
        role: RoleName,
        alias: str,
        raw: Any,
        primary: str,
        fallback: str | None,
        span: Any,
        last_resort: bool,
        allow_tools: bool = False,
        used_fallback: bool = False,
    ) -> ModelResponse:
        content = _extract_content(raw)
        usage = extract_usage(raw)
        model_name = getattr(raw, "model", None)
        if model_name is None and isinstance(raw, dict):
            model_name = raw.get("model")
        if last_resort:
            fallback_flag = "last_resort_meta"
            if not model_name:
                model_name = self.settings.meta_last_resort_model
        else:
            fallback_flag = _fallback_used(
                model_name, primary=primary, fallback=fallback, alias=alias
            )
        choices = raw.get("choices") if isinstance(raw, dict) else getattr(raw, "choices", None)
        first = choices[0] if choices else None
        reason = first.get("finish_reason") if isinstance(first, dict) else getattr(first, "finish_reason", None)
        if reason not in ("length", "stop", "tool_calls", "content_filter"):
            reason = "unknown"
        span.set(
            finish_reason=reason,
            model=model_name or "unknown",
            fallback_used="true" if used_fallback else fallback_flag,
            last_resort_model=self.settings.meta_last_resort_model if last_resort else "none",
            retry_count=_retry_count(raw),
            prompt_tokens=_token_value(usage.prompt_tokens),
            completion_tokens=_token_value(usage.completion_tokens),
            total_tokens=_token_value(usage.total_tokens),
        )
        if content is None and allow_tools and _has_tool_calls(raw):
            content = ""
        if content is None:
            raise UnsupportedCapabilityError("Model returned empty or malformed content.")

        return ModelResponse(
            content=content,
            role=role,
            alias=alias,
            model=model_name,
            usage=usage,
            raw=raw,
            last_resort=last_resort,
            fallback_used=used_fallback or last_resort,
            finish_reason=reason,
        )

    def _should_try_last_resort(self, role: RoleName, error: ModelClientError) -> bool:
        # Graph LLM roles only — never escalate eval_judge (or any other role) to Meta.
        if role not in GRAPH_LAST_RESORT_ROLES:
            return False
        if self.settings.meta_last_resort_model != APPROVED_META_MODEL:
            raise AllProvidersUnavailable("Only the approved meta/ Muse route is permitted.")
        if not self.settings.meta_last_resort_active():
            return False
        # Do not burn Meta on clear client faults. Auth on the free chain also stays
        # fail-closed so a bad free key does not auto-spend Meta.
        if isinstance(error, (InvalidRequestError, ProviderAuthError, UnsupportedCapabilityError)):
            return False
        return isinstance(error, (AllProvidersUnavailable, ProviderRateLimitError))

    def _invoke_last_resort(self, *, messages: list[dict[str, str]], **kwargs: Any) -> Any:
        model_id = self.settings.meta_last_resort_model.strip()
        # Never pass META_API_KEY to a non-meta LiteLLM provider if the override is wrong.
        if model_id != APPROVED_META_MODEL or not self.settings.meta_last_resort_active():
            raise AllProvidersUnavailable(
                "META_LAST_RESORT_MODEL must use a meta/ Muse route; refusing last-resort call."
            )
        api_key = self.settings.resolved_meta_api_key()
        call_kwargs = {
            "temperature": kwargs.get("temperature", 0.0),
            "num_retries": 0,
            "timeout": kwargs["timeout"],
        }
        if "max_tokens" in kwargs and kwargs["max_tokens"] is not None:
            call_kwargs["max_tokens"] = kwargs["max_tokens"]
        if kwargs.get("tools") is not None:
            call_kwargs["tools"] = kwargs["tools"]
        if kwargs.get("response_format") is not None:
            call_kwargs["response_format"] = kwargs["response_format"]

        if self._last_resort_complete is not None:
            return self._last_resort_complete(
                model=model_id,
                messages=messages,
                api_key=api_key,
                **call_kwargs,
            )

        if self.settings.use_mock_provider:
            return MockResponse(
                choices=[
                    MockChoice(
                        message=MockMessage(content=f"last-resort:{model_id}:{messages[-1].get('content', '')}")
                    )
                ],
                model=model_id,
                usage=MockUsage(prompt_tokens=2, completion_tokens=3, total_tokens=5),
                _hidden_params={"model_id": model_id, "last_resort": True},
            )

        from litellm import completion as litellm_completion

        return litellm_completion(
            model=model_id,
            messages=messages,
            api_key=api_key,
            **call_kwargs,
        )

    def _map_exception(self, exc: Exception) -> ModelClientError:
        name = type(exc).__name__.lower()
        status = getattr(exc, "status_code", None)

        if isinstance(exc, MockRateLimitError) or "ratelimit" in name or status == 429:
            retry_after = getattr(exc, "retry_after", None)
            return ProviderRateLimitError(retry_after=retry_after)
        if isinstance(exc, MockAuthError) or "auth" in name or status in {401, 403}:
            return ProviderAuthError()
        if isinstance(exc, MockInvalidRequestError) or "badrequest" in name or status == 400:
            return InvalidRequestError("Invalid request for configured model.")
        if isinstance(exc, MockTimeoutError) or "timeout" in name:
            return AllProvidersUnavailable("Provider timed out and no healthy fallback remained.")
        # When Router exhausted fallbacks it often surfaces the last error.
        return AllProvidersUnavailable("All configured providers failed for this role.")


def _answered_by(raw: Any) -> str | None:
    model_name = getattr(raw, "model", None)
    if model_name is None and isinstance(raw, dict):
        model_name = raw.get("model")
    return model_name


def _token_value(value: int | None) -> int | str:
    """Keep a reported zero. Missing usage stays unknown instead of becoming zero."""
    if value is None:
        return "unknown"
    return value


def _fallback_used(model_name: str | None, *, primary: str, fallback: str | None, alias: str) -> str:
    if not isinstance(model_name, str) or not model_name:
        return "unknown"
    fallback_names = {f"{alias}-fallback"}
    if fallback:
        fallback_names.add(fallback)
    if model_name in fallback_names:
        return "true"
    if model_name in {primary, alias}:
        return "false"
    return "unknown"


def _retry_count(raw: Any) -> int | str:
    hidden = getattr(raw, "_hidden_params", None)
    if not isinstance(hidden, dict):
        return "unknown"
    for key in ("retry_count", "attempted_retries", "num_retries"):
        value = hidden.get(key)
        if isinstance(value, int) and not isinstance(value, bool):
            return value
    return "unknown"


def _extract_content(raw: Any) -> str | None:
    try:
        choices = raw.choices if hasattr(raw, "choices") else raw.get("choices")
        if not choices:
            return None
        first = choices[0]
        message = first.message if hasattr(first, "message") else first.get("message")
        if message is None:
            return None
        content = message.content if hasattr(message, "content") else message.get("content")
        if content is None:
            return None
        if not isinstance(content, str):
            return None
        text = content.strip()
        return text or None
    except (AttributeError, IndexError, KeyError, TypeError):
        return None


def _transient(exc: Exception) -> bool:
    return (
        isinstance(exc, (MockTimeoutError, MockRateLimitError, TimeoutError))
        or getattr(exc, "status_code", None) in (408, 429, 500, 502, 503, 504)
        or type(exc).__name__ in {"APITimeoutError", "APIConnectionError", "Timeout", "RateLimitError"}
    )


def _has_tool_calls(raw: Any) -> bool:
    choices = raw.get("choices") if isinstance(raw, dict) else getattr(raw, "choices", None)
    if not choices:
        return False
    first = choices[0]
    message = first.get("message") if isinstance(first, dict) else getattr(first, "message", None)
    return bool(message.get("tool_calls") if isinstance(message, dict) else getattr(message, "tool_calls", None))
