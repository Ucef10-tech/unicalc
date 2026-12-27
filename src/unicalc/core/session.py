"""Session state (variables/functions/mode) + XDG config paths.

XDG layout (fallbacks handled by :mod:`platformdirs`-style logic implemented
here to avoid an extra hard dependency; ``platformdirs`` is used if present):

    $XDG_CONFIG_HOME/unicalc/config.toml     user configuration
    $XDG_DATA_HOME/unicalc/history.sqlite3   persistent history
    $XDG_CACHE_HOME/unicalc/                 caches / plot exports cache
    $XDG_STATE_HOME/unicalc/logs/            engine subprocess logs
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


def _xdg(env_var: str, fallback: str) -> Path:
    base = os.environ.get(env_var)
    if base:
        return Path(base) / "unicalc"
    return Path.home() / fallback / "unicalc"


def config_dir() -> Path:
    return _xdg("XDG_CONFIG_HOME", ".config")


def data_dir() -> Path:
    return _xdg("XDG_DATA_HOME", ".local/share")


def cache_dir() -> Path:
    return _xdg("XDG_CACHE_HOME", ".cache")


def state_dir() -> Path:
    return _xdg("XDG_STATE_HOME", ".local/state")


def config_path() -> Path:
    return config_dir() / "config.toml"


def history_path() -> Path:
    return data_dir() / "history.sqlite3"


@dataclass
class Session:
    """Mutable per-run state shared by CLI, TUI and engines."""

    variables: dict[str, Any] = field(default_factory=dict)
    functions: dict[str, tuple[list[str], str]] = field(default_factory=dict)  # name -> (params, body)
    mode: str = "cas"           # cas | num | octave | sage | emu
    angle_mode: str = "rad"     # rad | deg
    timeout: float = 10.0       # seconds for heavy symbolic calls
    precision: int = 10          # decimal digits for approximate display
    history_enabled: bool = True

    def set_var(self, name: str, value: Any) -> None:
        self.variables[name] = value

    def set_function(self, name: str, params: list[str], body: str) -> None:
        self.functions[name] = (params, body)

    def clear(self) -> None:
        self.variables.clear()
        self.functions.clear()


@dataclass
class AppConfig:
    timeout: float = 10.0
    default_mode: str = "cas"
    angle_mode: str = "rad"
    plot_width: int = 96
    plot_height: int = 24
    history_enabled: bool = True
    precision: int = 10
    octave_bin: str = "octave"
    sage_bin: str = "sage"
    tiemu_bin: str = "tiemu"
    tilp_bin: str = "tilp"


def load_config(path: Path | None = None) -> AppConfig:
    """Load config.toml if present (stdlib tomllib, read-only, never fatal)."""
    cfg = AppConfig()
    p = path or config_path()
    if not p.exists():
        return cfg
    try:
        import tomllib

        data = tomllib.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return cfg
    for key in ("timeout", "default_mode", "angle_mode", "plot_width",
                "plot_height", "history_enabled", "precision", "octave_bin", "sage_bin",
                "tiemu_bin", "tilp_bin"):
        if key in data:
            setattr(cfg, key, data[key])
    return cfg
