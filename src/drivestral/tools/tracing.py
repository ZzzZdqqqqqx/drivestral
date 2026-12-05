"""Langfuse tracing with a no-op fallback.

One mission = one root trace. Each agent opens a child observation; each Mistral
call is a `generation` (real token usage + cost); each SQL / Timestral call is a
`tool` observation. Without LANGFUSE_* keys everything still runs and a local
trace_id is generated, so ClickHouse rows stay linkable.
"""

from __future__ import annotations

import logging
import os
import uuid
from contextlib import contextmanager
from typing import Any, Iterator

from drivestral.config import DEFAULT_ENV_FILE

log = logging.getLogger(__name__)

try:  # .env is the single source of secrets
    from dotenv import load_dotenv

    load_dotenv(DEFAULT_ENV_FILE, override=False)
except Exception:  # pragma: no cover
    pass

_client = None
_enabled: bool | None = None


def enabled() -> bool:
    global _enabled, _client
    if _enabled is None:
        _enabled = bool(os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY"))
        if _enabled:
            try:
                from langfuse import get_client

                _client = get_client()
            except Exception as exc:  # noqa: BLE001
                log.warning("Langfuse disabled: %s", exc)
                _enabled = False
    return bool(_enabled)


def client():
    return _client if enabled() else None


class _NoopObservation:
    def update(self, **_: Any) -> "_NoopObservation":
        return self

    def score(self, **_: Any) -> None:
        return None


def new_trace_id() -> str:
    if enabled():
        return _client.create_trace_id()
    return uuid.uuid4().hex


@contextmanager
def root(trace_id: str, name: str, *, input: Any = None, session_id: str | None = None,
         metadata: dict | None = None, tags: list[str] | None = None,
         parent_span_id: str | None = None) -> Iterator[Any]:
    """Root observation of a mission, pinned to a pre-generated trace_id."""
    if not enabled():
        yield _NoopObservation()
        return
    from langfuse import propagate_attributes

    with _client.start_as_current_observation(
        trace_context={"trace_id": trace_id, **({"parent_span_id": parent_span_id} if parent_span_id else {})},
        name=name, as_type="agent", input=input,
        metadata=metadata,
    ) as obs:
        with propagate_attributes(session_id=session_id, trace_name=name, tags=tags,
                                  metadata={k: str(v) for k, v in (metadata or {}).items()}):
            yield obs


@contextmanager
def observe(name: str, as_type: str = "span", **kwargs: Any) -> Iterator[Any]:
    """Child observation of whatever observation is current in this thread."""
    if not enabled():
        yield _NoopObservation()
        return
    with _client.start_as_current_observation(name=name, as_type=as_type, **kwargs) as obs:
        yield obs


def score(trace_id: str, name: str, value: float | str, comment: str | None = None,
          data_type: str | None = None) -> None:
    if not enabled():
        return
    try:
        _client.create_score(trace_id=trace_id, name=name, value=value, comment=comment,
                             data_type=data_type)
    except Exception as exc:  # noqa: BLE001
        log.warning("score %s failed: %s", name, exc)


def trace_url(trace_id: str) -> str | None:
    if not enabled():
        return None
    try:
        return _client.get_trace_url(trace_id=trace_id)
    except Exception:  # noqa: BLE001
        return None


def flush() -> None:
    if enabled():
        _client.flush()
