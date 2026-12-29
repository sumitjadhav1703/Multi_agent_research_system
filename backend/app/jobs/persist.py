"""Persist graph output and finish a leased job. Artifact rows are replaced; events append."""
from __future__ import annotations

import hashlib
import json
import time
import uuid
from collections.abc import Callable
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.db.models import (
    EvidencePassage,
    JobEvent,
    ResearchClaim,
    ResearchReport,
    ResearchSource,
    UsageLedger,
)
from backend.app.graph.control import RunStopped
from backend.app.jobs.executor import ExecutionResult
from backend.app.jobs.lease import settle_active_time
from backend.app.jobs.quota import TERMINAL_STATUSES, refund_entitlement
from backend.app.jobs.timeutil import utc_now
from backend.app.observability import start_span
from backend.app.cost_estimate import estimate_usage_cost_usd


# Single-process hint only. Durable replay remains authoritative after restarts.
last_change = 0


def signal_change() -> None:
    global last_change
    last_change = time.monotonic_ns()


class ProgressWriter:
    """Append new graph events under the job lock, keeping terminal events atomic with artifacts."""

    def __init__(self, factory: Callable[[], Session], job_id: str, worker_id: str | None):
        self.factory = factory
        self.job_id = job_id
        self.worker_id = worker_id
        self.cursor: tuple[int, str, set[tuple[int | str, str]]] | None = None

    def __call__(self, events: list[dict]) -> None:
        batch = [event for event in events if event.get("type") not in {"run.completed", "run.failed"}]
        if not batch:
            return
        try:
            self._write(batch)
        except IntegrityError:
            # A competing writer took the sequence. Re-read the lease and cursor once.
            self.cursor = None
            self._write(batch)
        signal_change()

    def _write(self, batch: list[dict]) -> None:
        with self.factory() as session, session.begin():
            job = _load_owned_job(session, self.job_id, worker_id=self.worker_id)
            if job is None or job.status != "running":
                raise RunStopped("lease_lost")
            if job.cancel_requested:
                raise RunStopped("cancelled")
            self.cursor = _append_new_events(session, self.job_id, batch, utc_now(), self.cursor)


def finalize_job(
    session_factory: Callable[[], Session],
    job_id: str,
    result: ExecutionResult,
    *,
    worker_id: str,
) -> None:
    with start_span("report.persist", job_id=job_id) as span:
        _finalize_owned(session_factory, job_id, result, worker_id=worker_id, span=span)


def _finalize_owned(
    session_factory: Callable[[], Session],
    job_id: str,
    result: ExecutionResult,
    *,
    worker_id: str,
    span: Any,
) -> None:
    session = session_factory()
    try:
        job = _load_owned_job(session, job_id, worker_id=worker_id)
        if job is None:
            # A missing lease means recovery already released the row. Writing
            # here would let a stale worker finish a job it no longer owns.
            span.set(outcome="skipped")
            return
        now = utc_now()
        if result.provider_work_started:
            job.provider_work_started = 1
        settle_active_time(job, now)
        # Re-read cancel_requested so a /cancel that committed after the first
        # load is not overwritten by completed/review_required.
        _refresh_cancel_flag(session, job)
        status = result.status if result.status in _KNOWN else "failed"
        if job.cancel_requested:
            status = "cancelled"
        if status in {"completed", "review_required", "rejected"}:
            _replace_artifacts(session, job.id, job.owner_id, result, now)
        if result.usage:
            result.usage["llm_calls"] = max(job.model_attempts, result.usage.get("llm_calls") or 0)
            _replace_usage(session, job.id, job.owner_id, result.usage, now)
        elif job.model_attempts:
            ledger = session.scalar(select(UsageLedger).where(UsageLedger.job_id == job.id))
            if ledger is None:
                _replace_usage(session, job.id, job.owner_id, {"llm_calls": job.model_attempts}, now)
            else:
                ledger.llm_calls = max(ledger.llm_calls or 0, job.model_attempts)
        job.status = status
        job.approval_status = result.approval_status
        job.stop_reason = result.stop_reason
        if status == "cancelled" and job.cancel_requested:
            job.error_code = "cancelled"
        else:
            job.error_code = result.error_code
        job.error_detail = _safe(result.error_detail)
        job.resume_action = None
        job.resume_comments = None
        if job.status in TERMINAL_STATUSES:
            job.finished_at = now
        if job.status == "failed" and not job.provider_work_started:
            refund_entitlement(session, job, now=now, reason="failed_before_provider")
        _append_new_events(
            session,
            job.id,
            [e for e in result.events if e.get("type") not in {"run.completed", "run.failed"}
             or e["type"] == f"run.{status}"]
            + [{"type": f"run.{job.status}", "payload": {"status": job.status}}],
            now,
        )
        job.lease_owner = None
        job.lease_expires_at = None
        job.updated_at = now
        session.commit()
        signal_change()
        span.set(
            outcome="saved",
            status=job.status,
            report_saved=bool(result.report_markdown),
            source_count=len(result.sources),
        )
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


_KNOWN = {
    "queued",
    "running",
    "review_required",
    "completed",
    "failed",
    "cancelled",
    "expired",
    "rejected",
}


def _load_owned_job(session: Session, job_id: str, *, worker_id: str | None):
    from backend.app.db.models import ResearchJob

    query = select(ResearchJob).where(ResearchJob.id == job_id)
    if session.bind is not None and session.bind.dialect.name == "postgresql":
        query = query.with_for_update()
    job = session.scalars(query).first()
    if job is None or job.lease_owner != worker_id:
        return None
    return job


def _refresh_cancel_flag(session: Session, job) -> None:
    """Pull the latest cancel_requested without flushing a stale in-memory 0 first."""
    from backend.app.db.models import ResearchJob

    with session.no_autoflush:
        flag = session.connection().execute(
            select(ResearchJob.cancel_requested).where(ResearchJob.id == job.id)
        ).scalar_one()
    job.cancel_requested = int(flag)


def _bounded_key(value: object, limit: int = 80) -> str:
    """Fit a key into the column without letting two long keys collide on a prefix."""
    key = str(value or "")
    if len(key) <= limit:
        return key
    return f"{key[: limit - 13]}-{hashlib.sha1(key.encode('utf-8')).hexdigest()[:12]}"


def _usage_has_values(usage: dict) -> bool:
    keys = ("llm_calls", "prompt_tokens", "completion_tokens", "total_tokens", "search_calls")
    return any(usage.get(key) is not None for key in keys)


def _replace_artifacts(session: Session, job_id: str, owner_id: str, result: ExecutionResult, now: str) -> None:
    for model in (EvidencePassage, ResearchClaim, ResearchSource, ResearchReport):
        session.execute(delete(model).where(model.job_id == job_id))
    seen_urls: set[str] = set()
    seen_keys: set[str] = set()
    for source in result.sources:
        key = _bounded_key(source.get("source_id"))
        url = str(source.get("canonical_url") or source.get("url") or key)[:1000]
        if not key or key in seen_keys or url in seen_urls:
            continue
        seen_keys.add(key)
        seen_urls.add(url)
        session.add(
            ResearchSource(
                id=str(uuid.uuid4()),
                job_id=job_id,
                source_key=key,
                canonical_url=url,
                url=str(source.get("url") or url)[:1000],
                domain=str(source.get("domain") or "")[:255],
                title=str(source.get("title") or "")[:300],
                content_hash=str(source.get("content_hash") or "")[:64],
                extraction_method=str(source.get("extraction_method") or "failed")[:40],
                retrieved_at=(str(source.get("retrieved_at"))[:40] if source.get("retrieved_at") else None),
                excerpt=(str(source.get("excerpt"))[:4000] if source.get("excerpt") else None),
            )
        )
    for passage in result.passages:
        key = _bounded_key(passage.get("evidence_id"))
        if not key:
            continue
        session.add(
            EvidencePassage(
                id=str(uuid.uuid4()),
                job_id=job_id,
                evidence_key=key,
                source_key=_bounded_key(passage.get("source_id")),
                subquestion_id=(str(passage.get("subquestion_id"))[:80] if passage.get("subquestion_id") else None),
                quote=str(passage.get("quote") or "")[:4000],
            )
        )
    for claim in result.claims:
        key = _bounded_key(claim.get("claim_id"))
        if not key:
            continue
        session.add(
            ResearchClaim(
                id=str(uuid.uuid4()),
                job_id=job_id,
                claim_key=key,
                claim_text=str(claim.get("text") or "")[:4000],
                status=str(claim.get("status") or "insufficient")[:32],
                verification_reason=(str(claim.get("verification_reason"))[:2000] if claim.get("verification_reason") else None),
                evidence_ids_json=json.dumps([_bounded_key(key) for key in (claim.get("evidence_ids") or [])[:40]], ensure_ascii=False),
            )
        )
    if result.report_markdown:
        session.add(
            ResearchReport(
                id=str(uuid.uuid4()),
                job_id=job_id,
                version=1,
                markdown=result.report_markdown[:20000],
                approval_state=(result.approval_status or "draft")[:40],
                created_at=now,
            )
        )


def _replace_usage(session: Session, job_id: str, owner_id: str, usage: dict, now: str) -> None:
    if _usage_has_values(usage):
        session.execute(delete(UsageLedger).where(UsageLedger.job_id == job_id))
        raw_cost = usage.get("estimated_cost_usd")
        cost: str | None = None
        if isinstance(raw_cost, str) and raw_cost.strip():
            cost = raw_cost.strip()[:32]
        elif isinstance(raw_cost, (int, float)) and not isinstance(raw_cost, bool) and raw_cost > 0:
            cost = f"{float(raw_cost):.6f}"
        if cost is None:
            cost = estimate_usage_cost_usd(
                prompt_tokens=_optional_int(usage.get("prompt_tokens")),
                completion_tokens=_optional_int(usage.get("completion_tokens")),
                search_calls=_optional_int(usage.get("search_calls")),
            )
        session.add(
            UsageLedger(
                id=str(uuid.uuid4()),
                job_id=job_id,
                identity_id=owner_id,
                provider=None,
                model=None,
                llm_calls=_optional_int(usage.get("llm_calls")),
                prompt_tokens=_optional_int(usage.get("prompt_tokens")),
                completion_tokens=_optional_int(usage.get("completion_tokens")),
                total_tokens=_optional_int(usage.get("total_tokens")),
                estimated_cost_usd=str(cost)[:32] if cost is not None else None,
                search_calls=_optional_int(usage.get("search_calls")),
                created_at=now,
            )
        )


def _event_cursor(session: Session, job_id: str) -> tuple[int, str, set[tuple[int | str, str]]]:
    existing = list(session.scalars(select(JobEvent).where(JobEvent.job_id == job_id)).all())
    # Prefer the live key, falling back to legacy numbered events. Same id with a different type must land
    # (review.awaiting vs review.resumed after a renumber collision).
    seen_pairs: set[tuple[int | str, str]] = set()
    current = 0
    last_type = ""
    for row in existing:
        if row.sequence_id > current:
            current, last_type = row.sequence_id, row.event_type
        try:
            payload = json.loads(row.payload)
        except json.JSONDecodeError:
            payload = {}
        if isinstance(payload, dict):
            identity = payload.get("event_key") or payload.get("event_id")
            if isinstance(identity, (str, int)):
                seen_pairs.add((identity, row.event_type))
    return current, last_type, seen_pairs


def _append_new_events(
    session: Session, job_id: str, events: list[dict], now: str,
    cursor: tuple[int, str, set[tuple[int | str, str]]] | None = None,
) -> tuple[int, str, set[tuple[int | str, str]]]:
    current, last_type, seen_pairs = cursor or _event_cursor(session, job_id)
    for event in events:
        event_type = str(event.get("type") or "run.event")[:80]
        event_id = event.get("event_id")
        identity = event.get("event_key") or event_id
        if (identity, event_type) in seen_pairs:
            continue
        # Finalize re-announces the graph's own run.* status; skip only a direct repeat,
        # so a second run.review_required after a revise still lands.
        if event_type.startswith("run.") and not isinstance(event_id, int) and event_type == last_type:
            continue
        current += 1
        last_type = event_type
        payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
        if isinstance(identity, str):
            payload = {**payload, "event_key": identity}
        if isinstance(event_id, int):
            payload = {**payload, "event_id": event_id}
        encoded = json.dumps(payload, sort_keys=True, default=str, ensure_ascii=False)
        if len(encoded) > 8000:
            compact = {"event_id": event_id, "truncated": True}
            for key in ("revision_count", "revisions_remaining"):
                if isinstance(payload.get(key), int):
                    compact[key] = payload[key]
            if isinstance(identity, str):
                compact["event_key"] = identity
            encoded = json.dumps(compact)
        session.add(
            JobEvent(
                id=str(uuid.uuid4()),
                job_id=job_id,
                sequence_id=current,
                event_type=event_type,
                payload=encoded,
                created_at=now,
            )
        )
        if isinstance(identity, (int, str)):
            seen_pairs.add((identity, event_type))
    return current, last_type, seen_pairs


def _optional_int(value: object) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    return None


def _safe(value: str | None) -> str | None:
    if not value:
        return None
    return value[:300]
