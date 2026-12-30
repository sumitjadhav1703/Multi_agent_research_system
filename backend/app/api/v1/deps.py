"""Request dependencies for identity and database sessions."""
from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated

from fastapi import Header, Request
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.app.core.config import Settings, get_settings
from backend.app.jobs.errors import JobServiceError
from backend.app.jobs.timeutil import add_days, utc_now
from backend.app.jobs.turnstile import build_turnstile_verifier


async def prepare_database(request: Request) -> None:
    initialize = getattr(request.app.state, "ensure_database", None)
    if initialize:
        await initialize()


def require_consumer(request: Request) -> None:
    from backend.app.jobs.consumer import consumer_enabled

    state = request.app.state
    if consumer_enabled(state, current_settings(request).queue_consumer_enabled):
        consumer = getattr(state, "consumer", None)
        if consumer is None or not consumer.is_alive():
            raise JobServiceError(503, "queue_unavailable", "Research queue is unavailable.")


def apply_visibility(session: Session, settings: Settings) -> None:
    if settings.data_retention_enabled:
        session.info["retention_cutoff"] = add_days(utc_now(), -settings.data_retention_days)


def get_session(request: Request) -> Iterator[Session]:
    factory = getattr(request.app.state, "session_factory", None)
    if factory is None:
        raise JobServiceError(503, "database_unavailable", "Database is unavailable.")
    try:
        session = factory()
    except SQLAlchemyError:
        raise JobServiceError(503, "database_unavailable", "Database is unavailable.") from None
    try:
        apply_visibility(session, current_settings(request))
        yield session
    finally:
        session.close()


def bearer_token(authorization: Annotated[str | None, Header()] = None) -> str:
    if authorization is None or not authorization.lower().startswith("bearer "):
        raise JobServiceError(401, "unauthorized", "Guest token is missing or invalid.")
    token = authorization.split(" ", 1)[1].strip()
    if not token:
        raise JobServiceError(401, "unauthorized", "Guest token is missing or invalid.")
    return token


def current_settings(request: Request) -> Settings:
    settings = getattr(request.app.state, "settings", None)
    return settings if settings is not None else get_settings()


def current_turnstile(request: Request):
    verifier = getattr(request.app.state, "turnstile_verifier", None)
    if verifier is not None:
        return verifier
    settings = current_settings(request)
    verifier = build_turnstile_verifier(
        secret=settings.turnstile_secret_key,
        verify_url=settings.turnstile_verify_url,
        cors_origins=settings.cors_origin_list,
    )
    request.app.state.turnstile_verifier = verifier
    return verifier


def call_db(action):
    try:
        return action()
    except JobServiceError:
        raise
    except SQLAlchemyError:
        raise JobServiceError(503, "database_unavailable", "Database is unavailable.") from None


def wake_consumer(request: Request) -> None:
    """Signal committed changes to the sleeping consumer and stream readers."""
    from backend.app.jobs.persist import signal_change

    signal_change()
    consumer = getattr(request.app.state, "consumer", None)
    if consumer is not None:
        consumer.wake()
