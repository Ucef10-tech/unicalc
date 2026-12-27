"""GNU Octave bridge — subprocess client with automatic detection.

Octave is invoked non-interactively (``octave --no-gui --eval ...``) with a
timeout.  If the binary is absent, :class:`EngineUnavailable` is raised with
an install hint; the rest of Unicalc keeps working.

Security note: code sent to Octave comes from the already-validated
expression text of the current line (plus session variables rendered as
numeric literals).  Octave itself is a full language — treat ``/mode octave``
as a trusted-power mode, equivalent to running a script you wrote.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from ..core.exceptions import EngineUnavailable
from ..core.session import Session, state_dir
from .base import EngineResult

INSTALL_HINT = "Install it with: sudo pacman -S octave  (Arch/CachyOS; or your distro's package manager)."


def find_octave(preferred: str = "octave") -> str | None:
    found = shutil.which(preferred)
    if found:
        return found
    return shutil.which("octave-cli")


def is_available(preferred: str = "octave") -> bool:
    return find_octave(preferred) is not None


def _log_path() -> Path:
    d = state_dir() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d / "octave.log"


def run_octave(code: str, session: Session, bin_name: str = "octave", timeout: float | None = None) -> EngineResult:
    binary = find_octave(bin_name)
    if not binary:
        raise EngineUnavailable("octave", INSTALL_HINT)
    # Preamble: replay numeric session variables as assignments.
    preamble_lines: list[str] = []
    for name, value in session.variables.items():
        try:
            import numpy as np

            if isinstance(value, np.ndarray):
                rows = "; ".join(
                    "[" + ", ".join(f"{float(v):.17g}" for v in row) + "]" if getattr(row, "ndim", 0) else f"{float(row):.17g}"
                    for row in value
                )
                preamble_lines.append(f"{name} = [{rows}];")
            elif isinstance(value, (int, float)):
                preamble_lines.append(f"{name} = {float(value):.17g};")
        except Exception:
            continue
    script = "\n".join(preamble_lines + [code])
    to = timeout or session.timeout
    try:
        proc = subprocess.run(
            [binary, "--no-gui", "--quiet", "--eval", script],
            capture_output=True, text=True, timeout=to,
        )
    except subprocess.TimeoutExpired:
        return EngineResult.failure("octave", f"Octave exceeded timeout of {to:g}s (killed).")
    except OSError as exc:
        raise EngineUnavailable("octave", f"Failed to launch '{binary}': {exc}") from exc

    log = _log_path()
    try:
        log.write_text(f"$ {binary} --eval\n{script}\n--- stdout ---\n{proc.stdout}\n--- stderr ---\n{proc.stderr}\n", encoding="utf-8")
    except OSError:
        pass

    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    if proc.returncode != 0:
        return EngineResult.failure("octave", err or out or f"Octave exited with code {proc.returncode}.")
    res = EngineResult(engine="octave", value=out, display=out or "(no output)")
    if err:
        res.notes.append(f"stderr: {err[:500]}")
    return res


def evaluate_text(text: str, session: Session, bin_name: str = "octave") -> EngineResult:
    """Evaluate one Octave statement/expression (used by /mode octave lines)."""
    return run_octave(text, session, bin_name=bin_name)
