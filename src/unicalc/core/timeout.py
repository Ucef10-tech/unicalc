"""Timeout enforcement for heavy symbolic computations.

Strategy: run the callable in a forked child process (Linux default),
wait up to `timeout` seconds, terminate on expiry.  Fork start method is
used deliberately: closures/lambdas work without pickling, and a hard
``terminate()`` (SIGTERM, then SIGKILL) reliably stops runaway SymPy calls
that ignore signals/threads.  On platforms without fork we fall back to a
best-effort in-process call (documented limitation).
"""

from __future__ import annotations

import multiprocessing as mp
import queue as queue_mod
from typing import Any, Callable, TypeVar

from .exceptions import ComputationTimeout

T = TypeVar("T")


def _child(fn: Callable[..., Any], args: tuple, q: Any) -> None:
    try:
        q.put(("ok", fn(*args)))
    except BaseException as exc:  # noqa: BLE001 - re-raised in parent
        try:
            q.put(("err", exc))
        except Exception:
            pass


def run_with_timeout(fn: Callable[..., T], timeout: float, *args: Any) -> T:
    """Run ``fn(*args)`` in a child process; raise ComputationTimeout on expiry."""
    if timeout is None or timeout <= 0:
        return fn(*args)
    if "fork" not in mp.get_all_start_methods():
        # Best effort fallback (e.g. Windows/macOS spawn): still isolated.
        ctx = mp.get_context()
    else:
        ctx = mp.get_context("fork")
    q: Any = ctx.Queue()
    proc = ctx.Process(target=_child, args=(fn, args, q), daemon=True)
    proc.start()
    proc.join(timeout)
    if proc.is_alive():
        proc.terminate()
        proc.join(2)
        if proc.is_alive():
            proc.kill()
            proc.join(2)
        raise ComputationTimeout(f"Computation exceeded timeout of {timeout:g}s (killed).")
    try:
        status, payload = q.get_nowait()
    except queue_mod.Empty as exc:
        raise ComputationTimeout("Computation worker exited without a result.") from exc
    if status == "err":
        raise payload
    return payload  # type: ignore[return-value]
