"""SageMath bridge — subprocess client with automatic detection.

Sage is invoked via ``sage -python`` with a generated script file (more
reliable than ``sage --eval`` quoting across versions), with a timeout.
If absent, :class:`EngineUnavailable` is raised with an install hint.

Sage's first run can be slow (preparsing/imports); that latency is inherent
to Sage and is reported honestly in the result notes rather than hidden.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from ..core.exceptions import EngineUnavailable
from ..core.session import Session, state_dir
from .base import EngineResult

INSTALL_HINT = (
    "Install it with: sudo pacman -S sagemath  (Arch/CachyOS)  "
    "(or conda-forge: conda install -c conda-forge sagemath). "
    "Note: SageMath is heavy (~several GB) and starts slowly."
)


def find_sage(preferred: str = "sage") -> str | None:
    return shutil.which(preferred)


def is_available(preferred: str = "sage") -> bool:
    return find_sage(preferred) is not None


def _log_path() -> Path:
    d = state_dir() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d / "sage.log"


def run_sage(code: str, session: Session, bin_name: str = "sage", timeout: float | None = None) -> EngineResult:
    binary = find_sage(bin_name)
    if not binary:
        raise EngineUnavailable("sage", INSTALL_HINT)
    to = timeout or max(session.timeout, 60.0)  # Sage cold start needs headroom
    preamble: list[str] = []
    for name, value in session.variables.items():
        # Only replay simple numeric scalars into Sage.
        if isinstance(value, (int, float)):
            preamble.append(f"{name} = {value!r}")
    script = "\n".join(preamble + [code, "print(_sage_out) if '_sage_out' in dir() else None"])
    # Wrap: capture last expression value if the user wrote a bare expression.
    wrapped = (
        "try:\n"
        f"    _sage_out = ({code})\n"
        "except Exception as _e:\n"
        "    print('SAGE_ERROR:', type(_e).__name__, _e)\n"
        "else:\n"
        "    print(_sage_out)\n"
    )
    full = "\n".join(preamble + [wrapped])
    tmp: Path | None = None
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".sage.py", delete=False, encoding="utf-8") as fh:
            fh.write(full)
            tmp = Path(fh.name)
        proc = subprocess.run(
            [binary, "-python", str(tmp)],
            capture_output=True, text=True, timeout=to,
        )
    except subprocess.TimeoutExpired:
        return EngineResult.failure("sage", f"Sage exceeded timeout of {to:g}s (killed). Sage cold starts are slow; retry or raise /timeout.")
    except OSError as exc:
        raise EngineUnavailable("sage", f"Failed to launch '{binary}': {exc}") from exc
    finally:
        if tmp is not None:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass

    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    try:
        _log_path().write_text(f"--- script ---\n{full}\n--- stdout ---\n{out}\n--- stderr ---\n{err}\n", encoding="utf-8")
    except OSError:
        pass
    if "SAGE_ERROR:" in out:
        return EngineResult.failure("sage", out.split("SAGE_ERROR:", 1)[1].strip())
    if proc.returncode != 0:
        return EngineResult.failure("sage", err or out or f"Sage exited with code {proc.returncode}.")
    res = EngineResult(engine="sage", value=out, display=out or "(no output)")
    res.notes.append("Via SageMath subprocess (sage -python). First run may take 10–60s.")
    return res


def evaluate_text(text: str, session: Session, bin_name: str = "sage") -> EngineResult:
    return run_sage(text, session, bin_name=bin_name)
