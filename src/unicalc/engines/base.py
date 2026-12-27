"""Common result type returned by every engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class EngineResult:
    """Structured evaluation output (exact + float + LaTeX when available)."""

    ok: bool = True
    value: Any = None                 # native object (SymPy expr, ndarray, str…)
    display: str = ""                 # human-readable primary rendering
    natural: str = ""                 # ClassWiz-style multi-line rendering (v0.1.3)
    latex: str = ""                   # LaTeX form, copyable (empty if n/a)
    float_value: str = ""             # numeric approximation, if meaningful
    simplified: str = ""              # simplified form, if different
    error: str = ""                   # populated when ok=False
    engine: str = ""                  # cas | num | octave | sage | emu
    notes: list[str] = field(default_factory=list)

    @classmethod
    def failure(cls, engine: str, message: str) -> "EngineResult":
        return cls(ok=False, engine=engine, error=message, display=message)
