"""Guards so Render Free cold starts still serve /docs and /health/live."""
from __future__ import annotations

import os

os.environ["DATABASE_URL"] = ""
os.environ["QUEUE_CONSUMER_ENABLED"] = "false"
os.environ["TURNSTILE_SECRET_KEY"] = ""

from unittest.mock import patch
import unittest

from fastapi.testclient import TestClient

from backend.app.core.config import clear_settings_cache
from backend.app.main import create_app


class StartupHangGuardTests(unittest.TestCase):
    def tearDown(self) -> None:
        clear_settings_cache()

    def test_liveness_and_docs_never_connect_to_database(self) -> None:
        with patch.dict(os.environ, {"DATABASE_URL": "sqlite:///:memory:"}), patch(
            "backend.app.main.make_engine"
        ) as connect:
            with TestClient(create_app()) as client:
                for path in ("/", "/docs", "/api/v1/health/live", "/openapi.json"):
                    self.assertEqual(client.get(path).status_code, 200)
                connect.assert_not_called()

    def test_root_and_docs_accept_get_and_head(self) -> None:
        clear_settings_cache()
        app = create_app()
        client = TestClient(app)
        self.assertEqual(client.get("/").status_code, 200)
        self.assertEqual(client.head("/").status_code, 200)
        self.assertEqual(client.get("/docs").status_code, 200)
        self.assertEqual(client.get("/openapi.json").status_code, 200)
        self.assertEqual(client.get("/api/v1/health/live").status_code, 200)
        self.assertEqual(client.head("/api/v1/health/live").status_code, 200)

    def test_docs_available_while_database_still_starting(self) -> None:
        """Root fix: HTTP binds before Postgres/Neon finishes waking."""
        clear_settings_cache()
        app = create_app()
        client = TestClient(app)
        # Lifespan already yielded (no DATABASE_URL). Simulate Neon still waking.
        app.state.database_starting = True
        app.state.session_factory = None
        self.assertEqual(client.get("/docs").status_code, 200)
        self.assertEqual(client.get("/api/v1/health/live").status_code, 200)
        ready = client.get("/api/v1/health/ready")
        self.assertEqual(ready.status_code, 503)
        self.assertEqual(ready.json()["database"], "starting")


if __name__ == "__main__":
    unittest.main()
