"""Offline regression checks for run limits, fallback and evidence handling."""
from __future__ import annotations

import json
import time
import unittest
from unittest.mock import Mock

from backend.app.graph.control import RunControl, RunStopped, control
from backend.app.graph.model_io import complete_json
from backend.app.graph.runner import ResearchGraphRunner
from backend.app.jobs.executor import _render_report, _run_graph
from backend.app.providers.client import ModelClient
from backend.app.providers.errors import ModelClientError
from backend.app.providers.mock_router import MockRouter, MockTimeoutError, always_fail
from backend.app.research.evidence import claim_grounded
from backend.tests.graph_fakes import (
    LAB_HITS, LAB_PAGES, FixtureRetrieval, client_for, scripted_behavior, success_roles,
)
from backend.tests.helpers import mock_settings


class ReliabilityTests(unittest.TestCase):
    def test_local_live_mode_cannot_enable_paid_route(self) -> None:
        settings = mock_settings(
            APP_ENV="development", USE_MOCK_PROVIDER=False,
            META_LAST_RESORT_ENABLED=True, META_API_KEY="test",
        )
        self.assertFalse(settings.meta_last_resort_active())
        with self.assertRaises(ValueError):
            mock_settings(PLANNER_PRIMARY_MODEL=settings.meta_last_resort_model)

    def test_attempt_budget_stops_retries_and_fallback(self) -> None:
        settings = mock_settings(
            LITELLM_NUM_RETRIES=1, META_LAST_RESORT_ENABLED=True, META_API_KEY="test",
        )
        router = MockRouter(behavior=always_fail(MockTimeoutError))
        paid = Mock()
        client = ModelClient(settings, router=router, last_resort_complete=paid)
        _, usage, error = complete_json(
            client, None, role="planner", messages=[], max_tokens=10, max_model_calls=3,
        )
        self.assertEqual(error, "model_budget")
        self.assertEqual(usage["llm_calls"], 3)
        self.assertFalse(usage["token_usage_complete"])
        self.assertEqual([c["model"] for c in router.calls], ["rm-planner", "rm-planner", "rm-planner-fallback"])
        paid.assert_not_called()

    def test_unexpected_error_and_primary_only_probe_do_not_escalate(self) -> None:
        for error, probe in [(TypeError, False), (MockTimeoutError, True)]:
            with self.subTest(error=error):
                paid = Mock()
                router = MockRouter(behavior=always_fail(error))
                client = ModelClient(
                    mock_settings(META_LAST_RESORT_ENABLED=True, META_API_KEY="test"),
                    router=router, last_resort_complete=paid,
                )
                with self.assertRaises(ModelClientError):
                    client.complete("planner", [], primary_only=probe)
                self.assertEqual(len(router.calls), 1)
                paid.assert_not_called()

    def test_elapsed_deadline_stops_before_dispatch(self) -> None:
        client, router = client_for(always_fail())
        token = control.set(RunControl(deadline=time.monotonic() - 1))
        try:
            with self.assertRaises(RunStopped):
                client.complete("planner", [])
        finally:
            control.reset(token)
        self.assertFalse(router.calls)

    def test_parallel_workers_share_fetches_but_separate_runs_do_not(self) -> None:
        client, _ = client_for(scripted_behavior(success_roles(2)))
        retrieval = FixtureRetrieval(LAB_HITS, LAB_PAGES)
        runner = ResearchGraphRunner(model_client=client, retrieval=retrieval)
        for _ in range(2):
            retrieval.fetches.clear()
            result = runner.start("Widget latency")
            self.assertTrue(result.interrupted)
            self.assertTrue(retrieval.fetches)
            self.assertEqual(len(retrieval.fetches), len(set(retrieval.fetches)))
            self.assertIn("ev_", _render_report(result.state["report_draft"]))

    def test_contradictory_quantities_and_negation_are_not_grounded(self) -> None:
        quote = "Widget latency decreased by 12 ms."
        self.assertTrue(claim_grounded("Widget latency decreased by 12 milliseconds.", quote))
        for change in ("12 seconds", "13 ms", "12%"):
            self.assertFalse(claim_grounded(quote.replace("12 ms", change), quote))
        self.assertFalse(claim_grounded("Widget latency did not decrease by 12 ms.", quote))

    def test_malformed_planner_fields_never_become_queries(self) -> None:
        client, _ = client_for(scripted_behavior({"planner": json.dumps({"subquestions": [{"question": [1]}]})}))
        retrieval = FixtureRetrieval(LAB_HITS, LAB_PAGES)
        outcome = ResearchGraphRunner(model_client=client, retrieval=retrieval).start("Widget latency")
        self.assertEqual(outcome.stop_reason, "planner_output_invalid")
        self.assertFalse(retrieval.searches)

    def test_retry_cannot_reapply_a_revision_at_the_next_interrupt(self) -> None:
        runner = Mock()
        runner.peek.return_value = True, True, {"events": [{"type": "review.resumed"}]}
        result = _run_graph(
            runner=runner, job_id="job", topic="topic", owner_id="owner", resume_action="revise",
            resume_comments="", attempts=2, review_requests=1, max_wall_clock_seconds=60,
        )
        self.assertEqual(result.status, "review_required")
        runner.resume.assert_not_called()
