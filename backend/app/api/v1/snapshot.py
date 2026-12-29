"""Owner-scoped artifact snapshot shared by SSE and MCP read routes.

The snapshot is built from persisted rows. It is not a job event and it does
not include identity ids, bearer tokens, error detail, or provider secrets.
"""
from __future__ import annotations

import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.db.models import (
    EvidencePassage,
    JobEvent,
    ResearchClaim,
    ResearchReport,
    ResearchSource,
    UsageLedger,
)
from backend.app.cost_estimate import estimate_usage_cost_usd
from backend.app.jobs.quota import sum_optional_ints
from backend.app.schemas.research import EVIDENCE_WORDING


def evidence_ids(raw: str) -> list[str]:
    try:
        parsed = json.loads(raw or "[]")
    except json.JSONDecodeError:
        return []
    if not isinstance(parsed, list):
        return []
    return [str(item) for item in parsed[:40]]


_WARNING_CODES = {
    "extraction_failed", "extraction_empty", "invalid_output", "verifier_unavailable",
    "rate_limit", "model_budget", "writer_fallback", "provider_fallback", "grounding_rejected",
}


def _warning_codes(session: Session, run_id: str) -> list[str]:
    # Never include raw checkpoint warnings, which can contain page text or URLs.
    rows = session.scalars(select(JobEvent.payload).where(
        JobEvent.job_id == run_id, JobEvent.event_type == "warning",
    ).order_by(JobEvent.sequence_id))
    codes = []
    for payload in rows:
        try:
            data = json.loads(payload)
        except (ValueError, TypeError):
            continue
        code = data.get("code") if isinstance(data, dict) else None
        if isinstance(code, str) and code in _WARNING_CODES and code not in codes:
            codes.append(code)
    return codes


def build_snapshot(
    session: Session, run_id: str, *, include: set[str] | None = None,
) -> dict[str, object]:
    if include is None:
        include = {"report", "sources", "passages", "claims", "usage", "warnings"}
    report = session.scalar(
        select(ResearchReport)
        .where(ResearchReport.job_id == run_id)
        .order_by(ResearchReport.version.desc())
    ) if "report" in include else None
    sources = session.scalars(select(ResearchSource).where(ResearchSource.job_id == run_id)).all() if "sources" in include else []
    passages = session.scalars(select(EvidencePassage).where(EvidencePassage.job_id == run_id)).all() if "passages" in include else []
    claims = session.scalars(select(ResearchClaim).where(ResearchClaim.job_id == run_id)).all() if "claims" in include else []
    report_body = None
    if report is not None and report.markdown.strip():
        report_body = {
            "version": report.version,
            "markdown": report.markdown,
            "approval_state": report.approval_state,
            "created_at": report.created_at,
        }
    return {
        "run_id": run_id,
        "wording": EVIDENCE_WORDING,
        "warnings": _warning_codes(session, run_id) if "warnings" in include else [],
        "report": report_body,
        "sources": [
            {
                "source_id": row.source_key,
                "url": row.url,
                "canonical_url": row.canonical_url,
                "domain": row.domain,
                "title": row.title,
                "excerpt": row.excerpt,
                "extraction_method": row.extraction_method,
                "retrieved_at": row.retrieved_at,
                "content_hash": row.content_hash,
            }
            for row in sources
        ],
        "passages": [
            {
                "evidence_id": row.evidence_key,
                "source_id": row.source_key,
                "subquestion_id": row.subquestion_id,
                "quote": row.quote,
            }
            for row in passages
        ],
        "claims": [
            {
                "claim_id": row.claim_key,
                "text": row.claim_text,
                "status": row.status,
                "verification_reason": row.verification_reason,
                "evidence_ids": evidence_ids(row.evidence_ids_json),
            }
            for row in claims
        ],
        "usage": run_usage(session, run_id) if "usage" in include else None,
    }


def run_usage(session: Session, run_id: str) -> dict[str, object]:
    """Measured usage for one run from the ledger (finalize writes it, including at review)."""
    usage_rows = session.scalars(select(UsageLedger).where(UsageLedger.job_id == run_id)).all()
    prompt_tokens = sum_optional_ints([row.prompt_tokens for row in usage_rows])
    completion_tokens = sum_optional_ints([row.completion_tokens for row in usage_rows])
    search_calls = sum_optional_ints([row.search_calls for row in usage_rows])
    costs = [row.estimated_cost_usd for row in usage_rows if row.estimated_cost_usd]
    return {
        "llm_calls": sum_optional_ints([row.llm_calls for row in usage_rows]),
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": sum_optional_ints([row.total_tokens for row in usage_rows]),
        "search_calls": search_calls,
        "estimated_cost_usd": (
            costs[0]
            if len(costs) == 1
            else estimate_usage_cost_usd(
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                search_calls=search_calls,
            )
        ),
    }
