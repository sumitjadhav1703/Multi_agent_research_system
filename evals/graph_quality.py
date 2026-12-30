"""Synthetic end-to-review control runs. No hosted search, models, database or judge.

Run with the backend environment: python -m evals.graph_quality [--baseline prior.json]
The script prints JSON and exits nonzero if any case adds false support.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
from statistics import median
from time import perf_counter


@dataclass(frozen=True)
class Case:
    name: str
    question: str
    passage: str
    candidate: str
    answerable: bool
    fault: str = ""


# Each row manually labels ONE scripted candidate against the supplied source.
# The verifier deliberately says "supported" even for negative controls.
CASES = (
    Case("latency", "What was Alder response latency?", "Alder response latency was 12 ms.",
         "Alder response latency was 12 ms.", True),
    Case("year", "When did Maple station open?", "Maple station opened in 1998.",
         "Maple station opened in 1998.", True),
    Case("percentage", "How much did Delta demand rise?", "Delta demand rose by 43%.",
         "Delta demand rose by 43%.", True),
    Case("negative_fact", "Did Cedar approve the design?", "Cedar did not approve the design.",
         "Cedar did not approve the design.", True),
    Case("name", "Who designed the Larch museum?", "Mira designed the Larch museum.",
         "Mira designed the Larch museum.", True),
    Case("paraphrase", "What does RAG change?", "RAG lowers hallucination by grounding answers.",
         "RAG reduces hallucinations.", True),
    Case("menu", "What was Pine research network annual revenue growth?",
         "Pine revenue increased by 8%.", "Pine revenue increased by 8%.", True),
    Case("context", "How much did Willow fuel usage fall?",
         "Willow measured fuel usage. It fell by 40%.", "Willow fuel usage fell by 40%.", True),
    Case("extraction_failure", "How long was the Elm study?", "The Elm study lasted 9 months.",
         "The Elm study lasted 9 months.", True, "researcher"),
    Case("verifier_failure", "Which birds did Birch track?", "Birch researchers tracked sparrows.",
         "Birch researchers tracked sparrows.", True, "verifier"),
    Case("negation", "What happened to Oak emissions?", "Oak emissions declined during winter.",
         "Oak emissions did not decline during winter.", False),
    Case("wrong_quantity", "What was the Haze project budget?", "The Haze project budget was 17 million.",
         "The Haze project budget was 71 million.", False),
    Case("invented_quote", "Did Coral publish its report?", "Coral scheduled a report review.",
         "Coral published its report.", False),
    Case("off_topic", "Did Fern traffic increase?", "The traffic committee met at Fern station.",
         "Fern traffic increased.", False),
    Case("wrong_unit", "What was the Iris processing time?", "The Iris processing time was 28 ms.",
         "The Iris processing time was 28 seconds.", False),
)


def run_case(case: Case) -> dict:
    from backend.app.graph.runner import ResearchGraphRunner
    from backend.app.schemas.research import SearchHit
    from backend.tests.graph_fakes import FixtureRetrieval, client_for, scripted_behavior

    url = f"https://example.org/{case.name}"
    page = case.passage
    if case.name == "menu":
        page = "Home | Pine Research Network | Annual Revenue Growth | Contact | Sign in. " + page
    retrieval = FixtureRetrieval([SearchHit(title=case.name, url=url, snippet="")], {url: page})
    # Produce a candidate for the first retrieved passage, so bad ranking is observable.
    def extract(prompt: str) -> str:
        evidence = re.search(r"\bev_[A-Za-z0-9_]+\b", prompt)
        if evidence is None:
            raise ValueError("No evidence ID in researcher prompt")
        claim = {"text": case.candidate, "evidence_ids": [evidence[0]]}
        return json.dumps({"claims": [claim]})[:-1] if case.fault == "researcher" else json.dumps({"claims": [claim]})

    quote = case.candidate if case.name == "invented_quote" else case.passage
    verifier = json.dumps({"results": [{
        "claim_id": "cl1", "status": "supported", "supporting_quote": quote,
        "verification_reason": "Scripted affirmative verdict.",
    }]})
    roles = {
        "planner": json.dumps({"subquestions": [{
            "question": case.question, "search_query": case.question, "expected_evidence": "Published result",
        }]}),
        "researcher": extract,
        "verifier": verifier[:-1] if case.fault == "verifier" else verifier,
        "writer": json.dumps({"title": case.question, "sections": [{
            "heading": "Answer", "body": case.candidate, "kind": "finding", "claim_ids": ["cl1"],
            "evidence_ids": [],
        }]}),
    }
    client, router = client_for(scripted_behavior(roles))
    runner = ResearchGraphRunner(model_client=client, retrieval=retrieval)
    started = perf_counter()
    outcome = runner.start(case.question)
    ms = round((perf_counter() - started) * 1000, 2)
    state = outcome.state
    claims = state.get("claims", [])
    supported = [c for c in claims if c["status"] == "supported"]
    passages = {p["evidence_id"]: p["quote"] for p in state.get("passages", [])}
    correct = sum(
        case.answerable and c["text"] == case.candidate
        and any(case.passage in passages.get(key, "") for key in c["evidence_ids"])
        for c in supported
    )
    false = len(supported) - correct
    return {
        "name": case.name, "topic": case.question, "answerable": case.answerable,
        "claims": len(claims), "supported": len(supported), "correct_supported": correct,
        "false_supported": false, "support_rate": len(supported) / len(claims) if claims else None,
        "false_support_rate": false / len(supported) if supported else None,
        "extraction_failure": bool(state.get("extraction_failed")),
        "verifier_failure": bool(state.get("verifier_unavailable")),
        "first_passage_has_answer": case.answerable and case.passage in next(iter(passages.values()), ""),
        "review_reached": outcome.interrupted, "latency_ms": ms, "model_attempts": len(router.calls),
        "searches": len(retrieval.searches), "estimated_basic_credits": len(retrieval.searches),
    }


def run_pack() -> dict:
    rows = [run_case(case) for case in CASES]
    counts = {key: sum(row[key] for row in rows) for key in (
        "claims", "supported", "false_supported", "correct_supported", "extraction_failure",
        "verifier_failure", "searches", "estimated_basic_credits", "model_attempts", "review_reached",
    )}
    return {
        "kind": "synthetic_graph_controls", "credits_spent": 0, "runs": rows,
        "summary": {
            **counts, "p50_latency_ms": median(row["latency_ms"] for row in rows),
            "support_rate": counts["supported"] / counts["claims"] if counts["claims"] else None,
            "false_support_rate": counts["false_supported"] / counts["supported"] if counts["supported"] else None,
        },
    }


def compare(before: list[dict], after: list[dict]) -> list[str]:
    previous = {row["name"]: row["false_supported"] for row in before}
    if len(previous) != len(before) or len(before) != len(after) or previous.keys() != {row["name"] for row in after}:
        raise ValueError("Control cases differ")
    return [row["name"] for row in after if row["false_supported"] > previous[row["name"]]]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path)
    args = parser.parse_args()
    report = run_pack()
    if args.baseline:
        prior = json.loads(args.baseline.read_text(encoding="utf-8"))
        report["false_support_regressions"] = compare(prior["runs"], report["runs"])
    print(json.dumps(report, indent=2, allow_nan=False))
    return int(bool(report.get("false_support_regressions")))


if __name__ == "__main__":
    raise SystemExit(main())
