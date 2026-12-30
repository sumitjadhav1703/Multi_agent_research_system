"""Runtime dependencies that are not part of checkpointed graph state."""
from __future__ import annotations

from concurrent.futures import Future
from dataclasses import dataclass
from threading import Lock
from typing import Any

from backend.app.graph.limits import GraphLimits
from backend.app.schemas.research import FetchResult, SearchHit


class SharedFetches:
    """Share one fetch per canonical URL across workers in a single graph invocation."""

    def __init__(self, retrieval: Any):
        self._retrieval = retrieval
        self._lock = Lock()
        self._results: dict[str, Future[FetchResult]] = {}

    def search(self, query: str, *, max_results: int) -> list[SearchHit]:
        return self._retrieval.search(query, max_results=max_results)

    def fetch(self, url: str) -> FetchResult:
        from backend.app.research.retrieval import canonical_url

        key = canonical_url(url)
        pending: Future[FetchResult] = Future()
        with self._lock:
            shared = self._results.setdefault(key, pending)
        if shared is pending:
            try:
                pending.set_result(self._retrieval.fetch(url))
            except BaseException as exc:
                pending.set_exception(exc)
                raise
        return shared.result()


@dataclass
class GraphContext:
    model_client: Any
    retrieval: Any
    limits: GraphLimits
