"""Run the Milestone 2 graph for one leased job. The model is called only after the DB write."""
from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from backend.app.core.config import Settings
from backend.app.db.models import JobEvent, ResearchJob
from backend.app.graph.limits import GraphLimits
from backend.app.jobs.timeutil import utc_now
from backend.app.graph.runner import ResearchGraphRunner, RunNotPaused
from backend.app.graph.control import RunControl, RunStopped, control
from backend.app.graph.events import number_events
from backend.app.providers.errors import ModelClientError
from backend.app.cost_estimate import refresh_estimated_cost
from backend.app.schemas.research import ReviewDecision
from backend.app.security.egress_fetch import validate_public_url_syntax


# Set by the consumer (same thread as execute) when the heartbeat loses the lease.
LEASE_LOST: ContextVar[threading.Event | None] = ContextVar("lease_lost", default=None)


@dataclass
class ExecutionResult:
    status: str
    provider_work_started: bool
    approval_status: str | None = None
    stop_reason: str | None = None
    error_code: str | None = None
    error_detail: str | None = None
    events: list[dict[str, Any]] = field(default_factory=list)
    sources: list[dict[str, Any]] = field(default_factory=list)
    passages: list[dict[str, Any]] = field(default_factory=list)
    claims: list[dict[str, Any]] = field(default_factory=list)
    report_markdown: str | None = None
    usage: dict[str, Any] = field(default_factory=dict)


class GraphJobExecutor:
    def __init__(
        self,
        settings: Settings,
        *,
        checkpointer: Any = None,
        model_client: Any = None,
        retrieval: Any = None,
    ) -> None:
        self.settings = settings
        self.checkpointer = checkpointer
        self.model_client = model_client
        self.retrieval = retrieval

    def execute(self, session_factory: Callable[[], Session], job_id: str) -> ExecutionResult:
        session = session_factory()
        try:
            job = session.get(ResearchJob, job_id)
            if job is None:
                return ExecutionResult(
                    status="failed",
                    provider_work_started=False,
                    error_code="run_not_found",
                    error_detail="run_not_found",
                )
            if job.cancel_requested:
                return ExecutionResult(
                    status="cancelled",
                    provider_work_started=bool(job.provider_work_started),
                    error_code="cancelled",
                )
            budget = _budget(job.budget_json)
            resume_action = job.resume_action
            resume_comments = job.resume_comments or ""
            attempts = job.attempts
            topic = job.topic
            owner_id = job.owner_id
            worker_id = job.lease_owner
            started = bool(job.provider_work_started)
            seconds = budget["max_wall_clock_seconds"] - job.elapsed_ms / 1000
            requests = 0
            if resume_action and attempts > 1:
                requests = session.scalar(select(func.count()).select_from(JobEvent).where(
                    JobEvent.job_id == job_id, JobEvent.event_type == "review.requested"
                )) or 0
        except Exception:
            session.rollback()
            return ExecutionResult(
                status="failed",
                provider_work_started=False,
                error_code="database_unavailable",
                error_detail="database_unavailable",
            )
        finally:
            session.close()

        from backend.app.jobs.persist import ProgressWriter

        lost = LEASE_LOST.get()
        limit = min(12, budget["max_model_calls"])
        deadline = time.monotonic() + seconds

        def check() -> None:
            if lost and lost.is_set():
                raise RunStopped("lease_lost")

        def reserve_model() -> None:
            # Commit before dispatch. A crash cannot reset the budget or refund a paid call.
            nonlocal started
            with session_factory() as db, db.begin():
                count = db.scalar(
                    update(ResearchJob).where(
                        ResearchJob.id == job_id,
                        ResearchJob.lease_owner == worker_id,
                        ResearchJob.lease_expires_at > utc_now(),
                        ResearchJob.status == "running",
                        ResearchJob.cancel_requested == 0,
                        ResearchJob.model_attempts < limit,
                    ).values(
                        model_attempts=ResearchJob.model_attempts + 1, provider_work_started=1,
                    ).returning(ResearchJob.model_attempts)
                )
                if count is None:
                    row = db.get(ResearchJob, job_id)
                    if (row is None or row.lease_owner != worker_id or row.status != "running"
                            or not row.lease_expires_at or row.lease_expires_at <= utc_now()):
                        raise RunStopped("lease_lost")
                    if row.cancel_requested:
                        raise RunStopped("cancelled")
                    raise ModelClientError("Model budget exhausted.", error_class="model_budget")
            started = True

        token = control.set(RunControl(deadline=deadline, check=check, reserve_model=reserve_model))
        try:
            runner = self._runner(limit)
            if isinstance(runner, ResearchGraphRunner):
                runner.on_progress = ProgressWriter(session_factory, job_id, worker_id)
            result = _run_graph(
                runner=runner, job_id=job_id, topic=topic, owner_id=owner_id,
                resume_action=resume_action, resume_comments=resume_comments,
                attempts=attempts, review_requests=requests, max_wall_clock_seconds=seconds,
            )
            result.provider_work_started |= started
            return result
        except RunStopped as exc:
            reason = str(exc)
            status = {"wall_clock": "expired", "cancelled": "cancelled"}.get(reason, "failed")
            return ExecutionResult(status=status, provider_work_started=started, error_code=reason, stop_reason=reason)
        except RunNotPaused:
            return ExecutionResult(status="failed", provider_work_started=started, error_code="review_not_paused")
        except Exception as exc:
            return ExecutionResult(
                status="failed", provider_work_started=started, error_code="graph_error",
                error_detail=type(exc).__name__,
            )
        finally:
            control.reset(token)

    def _runner(self, max_model_calls: int) -> ResearchGraphRunner:
        client = self.model_client
        if client is None:
            client = _shared_model_client(self.settings)
        retrieval = self.retrieval
        if retrieval is None:
            from backend.app.research.retrieval import V1Retrieval

            retrieval = V1Retrieval()
        return ResearchGraphRunner(
            model_client=client,
            retrieval=retrieval,
            limits=GraphLimits(max_model_calls=max_model_calls),  # the runner clamps
            checkpointer=self.checkpointer,
        )


_client_cache: tuple[Settings, Any] | None = None


def _shared_model_client(settings: Settings) -> Any:
    """One ModelClient (and Router) per process for a given Settings object."""
    global _client_cache
    cached = _client_cache
    if cached is None or cached[0] is not settings:
        from backend.app.providers.client import ModelClient

        cached = _client_cache = (settings, ModelClient(settings))
    return cached[1]


def _budget(raw: str) -> dict[str, int]:
    try:
        parsed = json.loads(raw or "{}")
    except json.JSONDecodeError:
        parsed = {}
    if not isinstance(parsed, dict):
        parsed = {}
    return {
        "max_model_calls": _budget_value(parsed, "max_model_calls", 12),
        "max_wall_clock_seconds": _budget_value(parsed, "max_wall_clock_seconds", 180),
    }


def _budget_value(parsed: dict[str, Any], key: str, default: int) -> int:
    """Default only when the key is absent or null. Explicit 0 stays 0."""
    if key not in parsed or parsed[key] is None:
        return default
    return int(parsed[key])


def _run_graph(
    *,
    runner: Any,
    job_id: str,
    topic: str,
    owner_id: str,
    resume_action: str | None,
    resume_comments: str,
    attempts: int,
    max_wall_clock_seconds: float,
    review_requests: int = 0,
) -> ExecutionResult:
    # Explicit zero must reject before any graph work; do not start then expire.
    if max_wall_clock_seconds <= 0:
        return ExecutionResult(
            status="expired",
            provider_work_started=False,
            error_code="wall_clock",
            error_detail="wall_clock",
        )
    if isinstance(runner, ResearchGraphRunner):
        # The runner checks this between graph steps; an in-flight provider call is not interrupted.
        runner.deadline = control.get().deadline or time.monotonic() + max_wall_clock_seconds
        lost = LEASE_LOST.get()
        runner.should_stop = lost.is_set if lost is not None else None
    if attempts > 1:
        has_values, interrupted, state = runner.peek(job_id)
        consumed = sum(event.get("type") == "review.resumed" for event in state.get("events", []))
        if interrupted and (not resume_action or (review_requests and consumed >= review_requests)):
            # A revised draft already reached the next review before the worker died.
            state["events"] = number_events(state.get("events", []))
            return _from_state(state, status="review_required")
        if has_values and not interrupted:
            return _from_outcome(runner.continue_from_checkpoint(job_id))
    if resume_action:
        return _from_outcome(
            runner.resume(job_id, ReviewDecision(action=resume_action, comments=resume_comments))
        )
    outcome = runner.start(topic, owner_id=owner_id, run_id=job_id)
    return _from_outcome(outcome)


def _from_outcome(outcome: Any) -> ExecutionResult:
    state = dict(outcome.state or {})
    approval = str(outcome.approval_status or state.get("approval_status") or "")
    stop_reason = state.get("stop_reason") or getattr(outcome, "stop_reason", None)
    if getattr(outcome, "expired", False):
        status = "expired"
    elif outcome.interrupted:
        status = "review_required"
    elif approval == "rejected" or stop_reason == "human_rejected":
        status = "rejected"
    elif state.get("terminal_failure") or approval == "failed":
        status = "failed"
    else:
        status = "completed"
    result = _from_state(state, status=status)
    if status == "expired":
        result.stop_reason = result.error_code = result.error_detail = "wall_clock"
    if outcome.events:
        result.events = list(outcome.events)
    return result


def _from_state(state: dict[str, Any], *, status: str) -> ExecutionResult:
    usage = refresh_estimated_cost(dict(state.get("usage") or {}))
    return ExecutionResult(
        status=status,
        provider_work_started=bool(usage.get("llm_calls")),
        approval_status=state.get("approval_status"),
        stop_reason=state.get("stop_reason"),
        events=list(state.get("events") or []),
        sources=list(state.get("sources") or []),
        passages=list(state.get("passages") or []),
        claims=list(state.get("claims") or []),
        report_markdown=_render_report(state.get("report_draft"), state.get("sources"), state.get("passages")),
        usage=usage,
    )


class LifespanGraphExecutor:
    """Open a Postgres checkpointer per job. SQLite keeps one in-memory saver.

    In-memory checkpoints do not survive a new process. Postgres checkpoints do,
    because each job opens PostgresSaver against the same database.
    """

    def __init__(self, settings: Settings, postgres_url: str | None) -> None:
        self.settings = settings
        self.postgres_url = postgres_url
        self._memory: Any = None

    def execute(self, session_factory: Callable[[], Session], job_id: str) -> ExecutionResult:
        if self.postgres_url:
            from backend.app.graph.checkpointer import open_postgres_checkpointer

            with open_postgres_checkpointer(self.postgres_url) as saver:
                return GraphJobExecutor(self.settings, checkpointer=saver).execute(session_factory, job_id)
        if self._memory is None:
            from backend.app.graph.checkpointer import build_checkpointer

            self._memory = build_checkpointer("memory")
        return GraphJobExecutor(self.settings, checkpointer=self._memory).execute(session_factory, job_id)


def _render_report(draft: object, sources: list[dict] | None = None, passages: list[dict] | None = None) -> str | None:
    if not isinstance(draft, dict):
        return None
    urls = {}
    for source in sources or []:
        url = source.get("canonical_url") or source.get("url")
        if not isinstance(url, str) or any(c in url for c in "<>\\\r\n") or len(url) > 2048:
            continue
        try:
            validate_public_url_syntax(url)
        except ValueError:
            continue
        urls[source["source_id"]] = url
    by_evidence = {p["evidence_id"]: urls.get(p["source_id"]) for p in passages or []}
    references: dict[str, int] = {}
    footer: list[str] = []
    lines = [f"# {draft.get('title') or 'Research report'}", ""]
    for section in draft.get("sections") or []:
        if not isinstance(section, dict):
            continue
        kind = section.get("kind") or "finding"
        prefix = "" if kind == "finding" else f"{str(kind).capitalize()}: "
        block = [f"## {prefix}{section.get('heading') or 'Section'}", str(section.get("body") or "")]
        links = []
        for eid in section.get("evidence_ids") or []:
            url = by_evidence.get(eid)
            if url:
                index = references.setdefault(url, len(references) + 1)
                marker = f"[{index}](<{url}>)"
                if marker not in links:
                    links.append(marker)
        if links:
            block.append(" ".join(links))
        for field, label in (("claim_ids", "Claims"), ("evidence_ids", "Evidence")):
            ids = section.get(field) or []
            if ids:
                block.extend(["", f"{label}: {', '.join(ids)}"])
        candidate = ["## Sources", ""] + [f"{n}. <{url}>" for url, n in references.items()] if references else []
        if len("\n".join(lines + block + [""] + candidate)) > 20000:
            break
        footer = candidate
        lines.extend([*block, ""])
    return "\n".join(lines + footer).strip() or None
