"""TI calculator emulation launcher (tiemu / tilp) — detection + safe spawn.

Reality check (also in README): ``tiemu`` (TI-89/92/V200 emulator) and
``tilp`` (TI linking program) are external GUI applications.  They require
user-provided ROM dumps (proprietary Texas Instruments firmware — Unicalc
cannot and does not ship or download them).  This module therefore provides:

* binary detection with install hints,
* non-blocking launch (``subprocess.Popen``, output to log files),
* ROM path validation with clear errors,
* a ``/emu status`` report — never a fake emulated screen inside the TUI.

The calculator *experience* (symbol palette, NumWorks/TI-style keys,
graphing) is reproduced natively in the TUI; true ROM emulation stays with
tiemu where it belongs.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from ..core.exceptions import EngineUnavailable
from ..core.session import state_dir

TIEMU_HINT = "Install it with: sudo pacman -S tiemu  (Arch/CachyOS/AUR). A ROM dump file is required at runtime."
TILP_HINT = "Install it with: sudo pacman -S tilp  (Arch/CachyOS/AUR; binary name is usually 'tilp')."


@dataclass
class EmuTool:
    name: str                       # tiemu | tilp
    binary: str                     # configured binary name
    path: str | None = None         # resolved absolute path if found
    hint: str = ""

    @property
    def available(self) -> bool:
        return self.path is not None


def detect_tools(tiemu_bin: str = "tiemu", tilp_bin: str = "tilp") -> dict[str, EmuTool]:
    tools = {
        "tiemu": EmuTool("tiemu", tiemu_bin, shutil.which(tiemu_bin) or shutil.which("tiemu"), TIEMU_HINT),
        "tilp": EmuTool("tilp", tilp_bin, shutil.which(tilp_bin) or shutil.which("tilp2") or shutil.which("tilp"), TILP_HINT),
    }
    return tools


def _log_dir() -> Path:
    d = state_dir() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def launch_tiemu(rom_path: str | Path | None = None, bin_name: str = "tiemu", extra_args: list[str] | None = None) -> EmuTool:
    """Launch tiemu detached. Raises EngineUnavailable / FileNotFoundError."""
    tool = detect_tools(tiemu_bin=bin_name)["tiemu"]
    if not tool.available:
        raise EngineUnavailable("tiemu", TIEMU_HINT)
    args: list[str] = [tool.path or bin_name]
    if rom_path:
        rom = Path(rom_path).expanduser()
        if not rom.exists():
            raise FileNotFoundError(
                f"ROM file not found: {rom}. TI ROM dumps are proprietary firmware "
                "you must supply yourself (dumped from your own calculator)."
            )
        args += ["-r", str(rom)]
    if extra_args:
        args += list(extra_args)
    log = open(_log_dir() / "tiemu.log", "ab")  # noqa: SIM115 - kept open for child
    subprocess.Popen(args, stdout=log, stderr=log, start_new_session=True)
    return tool


def launch_tilp(bin_name: str = "tilp", extra_args: list[str] | None = None) -> EmuTool:
    tool = detect_tools(tilp_bin=bin_name)["tilp"]
    if not tool.available:
        raise EngineUnavailable("tilp", TILP_HINT)
    args = [tool.path or bin_name] + list(extra_args or [])
    log = open(_log_dir() / "tilp.log", "ab")  # noqa: SIM115
    subprocess.Popen(args, stdout=log, stderr=log, start_new_session=True)
    return tool


def status_report(tiemu_bin: str = "tiemu", tilp_bin: str = "tilp") -> str:
    tools = detect_tools(tiemu_bin, tilp_bin)
    lines = ["TI emulation tools (external GUI programs; ROM dumps are user-provided):"]
    for key, tool in tools.items():
        if tool.available:
            lines.append(f"  {key}: FOUND at {tool.path}")
        else:
            lines.append(f"  {key}: NOT FOUND — {tool.hint}")
    lines.append("  Note: Unicalc reproduces the calculator workflow natively (palette, graphing, CAS);")
    lines.append("        cycle-faithful ROM emulation remains tiemu's job. See README 'Honest limits'.")
    return "\n".join(lines)
