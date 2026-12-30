"""Postgres lease and LangGraph checkpoint checks.

Skipped when local Postgres client tools cannot start a throwaway cluster.
SQLite tests do not claim FOR UPDATE SKIP LOCKED.
"""
from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from backend.app.db.engine import make_engine, make_session_factory
from backend.app.db.migrate import MIGRATIONS_DIR, apply_migrations
from backend.app.db.models import GuestIdentity, ResearchJob
from backend.app.graph.checkpointer import open_postgres_checkpointer, setup_postgres_checkpointer
from backend.app.graph.runner import ResearchGraphRunner
from backend.app.jobs.lease import lease_next
from backend.app.jobs.timeutil import utc_now
from backend.app.schemas.research import ReviewDecision
from backend.tests.graph_fakes import (
    LAB_HITS,
    LAB_PAGES,
    FixtureRetrieval,
    client_for,
    scripted_behavior,
    success_roles,
)
from backend.tests.helpers import mock_settings

_TOOLS = ("initdb", "pg_ctl", "createdb")


_BUDGET_MIGRATION = "0003_execution_budget.sql"
_OLD_INSERT = text("""
    INSERT INTO research_jobs
        (id, owner_id, topic, status, idempotency_key, thread_id, config_version,
         budget_json, created_at, updated_at)
    VALUES (:job, 'owner', 'topic', 'review_required', :job, :job, 'old',
            '{}', :now, :now)
""")


def _exercise_upgrade(test: unittest.TestCase, engine: Engine) -> None:
    """Upgrade a populated 0002 database and simulate a failed deploy and an app rollback."""
    now = utc_now()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name in ("0001_identity_jobs_quota.sql", "0002_index_cleanup.sql"):
            shutil.copyfile(MIGRATIONS_DIR / name, root / name)
        apply_migrations(engine, directory=root)
        with engine.begin() as conn:
            conn.execute(text("INSERT INTO guest_identities (id, created_at) VALUES ('owner', :now)"), {"now": now})
            conn.execute(_OLD_INSERT, [{"job": job, "now": now} for job in ("existing", "empty")])
            conn.execute(text("""
                INSERT INTO usage_ledger (id, job_id, identity_id, llm_calls, created_at)
                VALUES (:entry, 'existing', 'owner', :calls, :now)
            """), [{"entry": str(i), "calls": calls, "now": now} for i, calls in enumerate([2, 3, None, -7])])

            conn.execute(text("""
                INSERT INTO job_events (id, job_id, sequence_id, event_type, payload, created_at)
                VALUES ('evt', 'existing', 1, 'review.awaiting', '{}', :now)
            """), {"now": now})
            conn.execute(text("""
                INSERT INTO research_reports (id, job_id, version, markdown, approval_state, created_at)
                VALUES ('draft', 'existing', 1, 'Legacy draft', 'awaiting_review', :now)
            """), {"now": now})

        script = (MIGRATIONS_DIR / _BUDGET_MIGRATION).read_text(encoding="utf-8")
        migration = root / _BUDGET_MIGRATION
        migration.write_text(script + "\nSELECT * FROM deliberately_missing_table;\n", encoding="utf-8")
        with test.assertRaises(SQLAlchemyError):
            apply_migrations(engine, directory=root)
        names = {column["name"] for column in inspect(engine).get_columns("research_jobs")}
        test.assertTrue(names.isdisjoint({"model_attempts", "elapsed_ms", "active_since"}))
        with engine.connect() as conn:
            test.assertEqual(conn.scalar(text("SELECT count(*) FROM schema_migrations")), 2)

        migration.write_text(script, encoding="utf-8")
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: apply_migrations(engine, directory=root), range(2)))
        test.assertEqual(sorted(results), [[], [_BUDGET_MIGRATION]])

        with engine.begin() as conn:
            # The old application uses a named column list and may still insert jobs.
            conn.execute(_OLD_INSERT, {"job": "legacy", "now": now})
            jobs = conn.execute(text("""
                SELECT id, model_attempts, elapsed_ms, active_since FROM research_jobs ORDER BY id
            """)).all()
            test.assertEqual(jobs, [("empty", 0, 0, None), ("existing", 5, 0, None), ("legacy", 0, 0, None)])
            test.assertEqual(conn.scalar(text("SELECT count(*) FROM usage_ledger")), 4)
            conn.execute(text("""
                UPDATE research_jobs SET model_attempts = 6, elapsed_ms = 500, active_since = :now
                WHERE id = 'existing'
            """), {"now": now})
        test.assertEqual(apply_migrations(engine, directory=root), [])
        with engine.connect() as conn:
            row = conn.execute(text("""
                SELECT model_attempts, elapsed_ms, active_since FROM research_jobs WHERE id = 'existing'
            """)).one()
            test.assertEqual(row, (6, 500, now))


class SQLiteMigrationTests(unittest.TestCase):
    def test_execution_budget_upgrade(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            engine = make_engine(f"sqlite:///{tmp}/upgrade.db")
            try:
                _exercise_upgrade(self, engine)
            finally:
                engine.dispose()


def _postgres_available() -> bool:
    available = all(shutil.which(tool) for tool in _TOOLS)
    if not available and os.getenv("REQUIRE_POSTGRES_TESTS") == "1":
        raise RuntimeError("PostgreSQL server tools required")
    return available


@unittest.skipUnless(_postgres_available(), "initdb/pg_ctl/createdb are not installed")
class PostgresDurabilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._root = Path(tempfile.mkdtemp(prefix="rm-m3-pg-"))
        datadir = cls._root / "data"
        port = 56000 + (os.getpid() % 1000)
        cls.url = f"postgresql://researchmind@127.0.0.1:{port}/researchmind_test"
        cls._datadir = datadir
        try:
            subprocess.run(
                ["initdb", "-D", str(datadir), "-U", "researchmind", "-A", "trust"],
                check=True,
                capture_output=True,
            )
            subprocess.run(
                [
                    "pg_ctl",
                    "-D",
                    str(datadir),
                    "-l",
                    str(cls._root / "server.log"),
                    "-o",
                    f"-p {port} -k {cls._root} -c listen_addresses=127.0.0.1",
                    "start",
                ],
                check=True,
                capture_output=True,
            )
            subprocess.run(
                ["createdb", "-h", "127.0.0.1", "-p", str(port), "-U", "researchmind", "researchmind_test"],
                check=True,
                capture_output=True,
            )
        except Exception as exc:
            cls._stop()
            if os.getenv("REQUIRE_POSTGRES_TESTS") == "1":
                raise
            raise unittest.SkipTest(f"throwaway postgres did not start ({type(exc).__name__})") from None

    @classmethod
    def tearDownClass(cls) -> None:
        cls._stop()

    @classmethod
    def _stop(cls) -> None:
        datadir = getattr(cls, "_datadir", None)
        if datadir and datadir.exists():
            subprocess.run(["pg_ctl", "-D", str(datadir), "-m", "fast", "stop"], capture_output=True)
        root = getattr(cls, "_root", None)
        if root and root.exists():
            shutil.rmtree(root, ignore_errors=True)

    def test_execution_budget_upgrade(self) -> None:
        initial = make_engine(self.url)
        self.addCleanup(initial.dispose)
        with initial.begin() as conn:
            conn.execute(text("CREATE SCHEMA upgrade_test"))
        engine = make_engine(self.url + "?options=-csearch_path%3Dupgrade_test")
        self.addCleanup(engine.dispose)
        _exercise_upgrade(self, engine)

        # Exercise an actual database restart on the test-owned cluster.
        engine.dispose()
        initial.dispose()
        subprocess.run(
            ["pg_ctl", "-D", str(self._datadir), "-l", str(self._root / "server.log"),
             "-m", "fast", "-w", "restart"],
            check=True, capture_output=True, timeout=90,
        )
        self.assertEqual(apply_migrations(engine), [])
        with engine.begin() as conn:
            self.assertEqual(conn.scalar(text("SELECT count(*) FROM schema_migrations")), 3)
            self.assertEqual(conn.execute(text("""
                SELECT owner_id, status, model_attempts, elapsed_ms, active_since IS NOT NULL
                FROM research_jobs WHERE id = 'existing'
            """)).one(), ("owner", "review_required", 6, 500, True))
            self.assertEqual(conn.execute(text("""
                SELECT r.markdown, r.version, e.event_type, e.sequence_id
                FROM research_reports r JOIN job_events e ON r.job_id = e.job_id
                WHERE r.job_id = 'existing'
            """)).one(), ("Legacy draft", 1, "review.awaiting", 1))
            self.assertEqual(conn.scalars(text("""
                SELECT llm_calls FROM usage_ledger WHERE job_id = 'existing' ORDER BY id
            """)).all(), [2, 3, None, -7])
            conn.execute(_OLD_INSERT, {"job": "after_restart", "now": utc_now()})
            self.assertEqual(conn.execute(text("""
                SELECT model_attempts, elapsed_ms, active_since FROM research_jobs WHERE id = 'after_restart'
            """)).one(), (0, 0, None))

    def test_skip_locked_leases_two_jobs(self) -> None:
        engine = make_engine(self.url)
        apply_migrations(engine)
        factory = make_session_factory(engine)
        now = utc_now()
        with factory() as session:
            session.add(GuestIdentity(id="pg-owner", created_at=now, expires_at=None, turnstile_verified=1))
            session.flush()
            for job_id in ("pg-job-1", "pg-job-2"):
                session.add(
                    ResearchJob(
                        id=job_id,
                        owner_id="pg-owner",
                        topic="Widget latency",
                        status="queued",
                        idempotency_key=job_id,
                        thread_id=job_id,
                        attempts=0,
                        max_attempts=3,
                        cancel_requested=0,
                        provider_work_started=0,
                        config_version="m3-queue-v1",
                        budget_json="{}",
                        created_at=now,
                        updated_at=now,
                    )
                )
            session.commit()

        first = factory()
        second = factory()
        try:
            first.execute(text("SET LOCAL lock_timeout = '2s'"))
            second.execute(text("SET LOCAL lock_timeout = '2s'"))
            leased_first = lease_next(first, worker_id="a", now=now, lease_seconds=30)
            leased_second = lease_next(second, worker_id="b", now=now, lease_seconds=30)
            self.assertIsNotNone(leased_first)
            self.assertIsNotNone(leased_second)
            self.assertNotEqual(leased_first, leased_second)
            first.commit()
            second.commit()
        finally:
            first.close()
            second.close()
            engine.dispose()

    def test_checkpoint_survives_a_new_connection(self) -> None:
        asyncio.run(setup_postgres_checkpointer(self.url))
        client, _router = client_for(scripted_behavior(success_roles(1)))
        retrieval = FixtureRetrieval(LAB_HITS, LAB_PAGES)
        with open_postgres_checkpointer(self.url) as saver:
            runner = ResearchGraphRunner(
                model_client=client,
                retrieval=retrieval,
                checkpointer=saver,
            )
            paused = runner.start("Widget latency", run_id="pg-thread", owner_id="pg-owner")
            self.assertTrue(paused.interrupted)
        with open_postgres_checkpointer(self.url) as saver:
            runner = ResearchGraphRunner(
                model_client=client,
                retrieval=retrieval,
                checkpointer=saver,
            )
            has_values, interrupted, _state = runner.peek("pg-thread")
            self.assertTrue(has_values)
            self.assertTrue(interrupted)
            approved = runner.resume("pg-thread", ReviewDecision(action="approve"))
            self.assertEqual(approved.approval_status, "approved")
            self.assertFalse(approved.interrupted)
