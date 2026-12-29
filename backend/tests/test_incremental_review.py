"""End-to-end event delivery against a loopback server with offline model and page fixtures."""
from __future__ import annotations

import json
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path

import httpx
import uvicorn
from sqlalchemy import select

from backend.app.db import apply_migrations, make_engine, make_session_factory
from backend.app.db.models import JobEvent, ResearchJob, ResearchReport
from backend.app.graph.checkpointer import build_checkpointer
from backend.app.graph.runner import ResearchGraphRunner
from backend.app.jobs.executor import GraphJobExecutor
from backend.app.jobs.turnstile import StaticTurnstileVerifier
from backend.app.main import create_app
from backend.app.schemas.research import ReviewDecision
from backend.tests.graph_fakes import (
    LAB_HITS, LAB_PAGES, FixtureRetrieval, client_for, scripted_behavior, success_roles,
)
from backend.tests.helpers import mock_settings


class IncrementalTests(unittest.TestCase):
    def test_stream_before_slow_model_returns_and_replay_after_revision(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        engine = make_engine(f"sqlite:///{Path(temp.name) / 'events.db'}")
        self.addCleanup(engine.dispose)
        apply_migrations(engine)
        factory = make_session_factory(engine)
        started, release = threading.Event(), threading.Event()
        respond = scripted_behavior(success_roles(2))

        def slow(model, messages, kwargs):
            if model == "rm-planner":
                started.set()
                release.wait(15)
            return respond(model, messages, kwargs)

        model, _ = client_for(slow)
        retrieval = FixtureRetrieval(LAB_HITS, LAB_PAGES, delay_s=0.08)
        app = create_app()
        app.state.session_factory = factory
        app.state.consumer_enabled = True
        app.state.turnstile_verifier = StaticTurnstileVerifier({"ok"})
        app.state.executor = GraphJobExecutor(
            mock_settings(), checkpointer=build_checkpointer(), model_client=model, retrieval=retrieval,
        )
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        self.addCleanup(sock.close)
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False, ws="none"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            limit = time.monotonic() + 10
            while not server.started and time.monotonic() < limit:
                time.sleep(0.02)
            self.assertTrue(server.started)
            with httpx.Client(base_url=f"http://127.0.0.1:{sock.getsockname()[1]}/api/v1/",
                              timeout=10, trust_env=False) as client:
                token = client.post("guest-identities", json={"turnstile_token": "ok"}).json()["guest_token"]
                client.headers["Authorization"] = f"Bearer {token}"
                job = client.post("research-runs", headers={"Idempotency-Key": "live"},
                                  json={"topic": "Widget latency"}).json()["run_id"]
                route = f"research-runs/{job}"
                self.assertTrue(started.wait(8))
                with client.stream("GET", route + "/events/stream", timeout=4) as stream:
                    stream.raise_for_status()
                    for line in stream.iter_lines():
                        if line == "event: planner.started":
                            break
                    else:
                        self.fail("planner.started missing before planner returned")
                    with factory() as db:
                        self.assertEqual(db.get(ResearchJob, job).status, "running")
                        self.assertIsNotNone(db.scalar(select(JobEvent).where(JobEvent.event_type == "planner.started")))
                    release.set()
                for action in ("revise", "approve", None):
                    result = client.get(route + "/events/stream", timeout=25)
                    self.assertIn("event: stream.closed", result.text)
                    if action:
                        client.post(route + "/" + action, json={"comments": "Keep it short"}).raise_for_status()
                self.assertGreaterEqual(retrieval.max_overlap, 2)
                with factory() as db:
                    self.assertEqual(db.get(ResearchJob, job).status, "completed")
                    events = db.scalars(select(JobEvent).order_by(JobEvent.sequence_id)).all()
                    types = [e.event_type for e in events]
                    self.assertEqual([e.sequence_id for e in events], list(range(1, len(events) + 1)))
                    for name, count in {"planner.started": 1, "run.running": 3, "extract.started": 1,
                                        "verify.started": 1, "worker.completed": 2, "writer.started": 2,
                                        "review.resumed": 2, "run.completed": 1}.items():
                        self.assertEqual(types.count(name), count, name)
                    keys = [json.loads(row.payload).get("event_key") for row in events]
                    self.assertEqual(len(set(keys) - {None}), sum(bool(k) for k in keys))
                    markdown = db.scalar(select(ResearchReport.markdown))
                    self.assertIn("## Sources", markdown)
                    self.assertIn("https://example.", markdown)
                replay = client.get(route + "/events/stream", headers={"Last-Event-ID": str(len(events) - 1)})
                self.assertEqual(replay.text.count("\nid: "), 1)
        finally:
            release.set()
            server.should_exit = True
            thread.join(10)

    def test_deadline_at_interrupt_and_completion_preserves_finished_work(self):
        model, _ = client_for(scripted_behavior(success_roles(1)))
        runner = ResearchGraphRunner(model_client=model, retrieval=FixtureRetrieval(LAB_HITS, LAB_PAGES))
        original = runner.graph.stream

        def stream(*args, **kwargs):
            for item in original(*args, **kwargs):
                data = item[1] if isinstance(item, tuple) else item
                if "__interrupt__" in data or any(e.get("type") == "run.completed" for e in data.get("events", [])):
                    runner.deadline = time.monotonic() - 0.01
                yield item

        runner.graph.stream = stream
        paused = runner.start("Widget latency")
        self.assertTrue(paused.interrupted)
        self.assertFalse(paused.expired)
        runner.deadline = None
        approved = runner.resume(paused.run_id, ReviewDecision(action="approve"))
        self.assertFalse(approved.expired)
        self.assertEqual(approved.approval_status, "approved")

    def test_first_source_arrives_while_next_fetch_is_blocked(self):
        from concurrent.futures import ThreadPoolExecutor

        blocked, release, discovered = threading.Event(), threading.Event(), threading.Event()

        class Delayed(FixtureRetrieval):
            def fetch(self, url):
                if url == LAB_HITS[1].url:
                    blocked.set()
                    release.wait(10)
                return super().fetch(url)

        model, _ = client_for(scripted_behavior(success_roles(1)))
        runner = ResearchGraphRunner(model_client=model, retrieval=Delayed(LAB_HITS, LAB_PAGES))

        def observe(events):
            if any(e.get("type") == "source.discovered" for e in events):
                discovered.set()

        runner.on_progress = observe
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(runner.start, "Widget latency")
            try:
                self.assertTrue(blocked.wait(6))
                self.assertTrue(discovered.wait(3))
                self.assertFalse(future.done())
            finally:
                release.set()
            self.assertTrue(future.result().interrupted)

    def test_invalid_role_results_fail_closed(self):
        from backend.app.graph.model_io import complete_json
        from backend.app.graph.parsing import parse_json_object
        from backend.tests.graph_fakes import json_response

        with self.assertRaises(ValueError):
            parse_json_object('{"claims":[{"text":"truncated"}]')
        for content, reason in [('{"results":[]}', "stop"), ('{"claims":[]}', "length")]:
            response = json_response(content)
            response.choices[0].finish_reason = reason
            model, _ = client_for(lambda *_: response)
            parsed, usage, error = complete_json(model, None, role="researcher", messages=[],
                                                 max_tokens=100, max_model_calls=1)
            self.assertIsNone(parsed)
            self.assertEqual(error, "invalid_output")
            self.assertEqual(usage["llm_calls"], 1)

    def test_strict_schema_only_for_compatible_deployment(self):
        from backend.app.providers.mock_router import MockRateLimitError
        from backend.tests.graph_fakes import json_response

        def reply(model, messages, kwargs):
            if model == "rm-researcher":
                raise MockRateLimitError()
            return json_response('{"claims":[]}')

        client, router = client_for(reply)
        # Exercise deployment selection with an injected in-memory router.
        client.settings = client.settings.model_copy(update={
            "use_mock_provider": False, "research_primary_model": "groq/openai/gpt-oss-20b",
            "research_fallback_model": "openrouter/test:free",
        })
        result = client.complete("researcher", [], structured=True)
        self.assertTrue(result.fallback_used)
        primary, fallback = [item["kwargs"] for item in router.calls]
        self.assertTrue(primary["response_format"]["json_schema"]["strict"])
        self.assertEqual(primary["reasoning_effort"], "low")
        self.assertNotIn("response_format", fallback)
        self.assertNotIn("reasoning_effort", fallback)

    def test_missing_short_or_unrelated_quotes_never_support_claims(self):
        from backend.tests.graph_fakes import LAB_SENTENCE, verifier_status

        for quote in ("", "Widget latency", "Widget latency rose in the lab report."):
            roles = dict(success_roles(1), verifier=verifier_status("supported", quote))
            model, _ = client_for(scripted_behavior(roles))
            runner = ResearchGraphRunner(model_client=model, retrieval=FixtureRetrieval(LAB_HITS, LAB_PAGES))
            outcome = runner.start("Widget latency")
            self.assertEqual(outcome.state["claims"][0]["text"], LAB_SENTENCE)
            self.assertEqual(outcome.state["claims"][0]["status"], "insufficient")
            self.assertIn("grounding_rejected", [event["payload"].get("code") for event in outcome.events])

    def test_reversed_facts_are_rejected(self):
        from backend.app.research.evidence import claim_grounded

        self.assertFalse(claim_grounded("Raven acquired Falcon.", "Falcon acquired Raven."))
        self.assertFalse(claim_grounded("Sales went from 14 to 8.", "Sales went from 8 to 14."))

    def test_conflicting_verifier_rows_do_not_promote_a_claim(self):
        from backend.tests.graph_fakes import LAB_SENTENCE

        row = {"claim_id": "cl1", "status": "supported", "supporting_quote": LAB_SENTENCE}
        roles = dict(success_roles(1), verifier=json.dumps({"results": [dict(row, status="insufficient"), row]}))
        model, _ = client_for(scripted_behavior(roles))
        runner = ResearchGraphRunner(model_client=model, retrieval=FixtureRetrieval(LAB_HITS, LAB_PAGES))
        outcome = runner.start("Widget latency")
        self.assertTrue(outcome.state["verifier_unavailable"])
        self.assertEqual(outcome.state["claims"][0]["status"], "insufficient")
        self.assertEqual(outcome.state["search_calls"], 1)
