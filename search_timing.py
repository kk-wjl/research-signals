"""Request-local wall times for Server-Timing. Never record query or profile text."""
from contextlib import contextmanager
from contextvars import ContextVar
from time import monotonic

_active = ContextVar("search_timings", default=None)


@contextmanager
def measure_search(metrics):
    token = _active.set(metrics)
    try:
        yield
    finally:
        _active.reset(token)


@contextmanager
def stage(name):
    metrics = _active.get()
    if metrics is None:
        yield
        return
    start = monotonic()
    try:
        yield
    finally:
        metrics[name] = metrics.get(name, 0) + (monotonic() - start)
