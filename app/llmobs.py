from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator

from ddtrace import tracer


@contextmanager
def llmobs_span(name: str, *, tags: dict[str, Any] | None = None) -> Iterator[Any]:
    """
    Best-effort LLM Observability span wrapper.
    If ddtrace LLMObs APIs exist, prefer them; otherwise fall back to a normal ddtrace span.
    """
    tags = tags or {}
    try:
        from ddtrace.llmobs import LLMObs  # type: ignore

        with LLMObs.start_span(name) as span:  # type: ignore[attr-defined]
            for k, v in tags.items():
                try:
                    span.set_tag(k, v)
                except Exception:
                    pass
            yield span
            return
    except Exception:
        pass

    with tracer.trace(name) as span:
        for k, v in tags.items():
            try:
                span.set_tag(k, v)
            except Exception:
                pass
        yield span

