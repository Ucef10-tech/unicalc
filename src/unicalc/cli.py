"""Unicalc command-line interface.

Usage
-----
    unicalc                      interactive TUI (default)
    unicalc repl                 line-based REPL (scripts/pipes, no TTY needed)
    unicalc calc "expr"          one-shot CAS evaluation
    unicalc calc --num "expr"    one-shot numeric evaluation
    unicalc plot "sin(x)"        Braille preview in terminal
    unicalc plot "sin(x)" --export out.png
    unicalc diff "x^3" x         derivative
    unicalc solve "x^2-4" x      roots
    unicalc octave "A=[1 2;3 4]; A'"   Octave one-shot (if installed)
    unicalc sage "factor(x^2-1)"      SageMath one-shot (if installed)
    unicalc emu status           tiemu/tilp detection report
    unicalc doctor               engine availability report

All heavy engines load lazily: `--help` and TUI startup never import
SymPy/SciPy/Matplotlib.
"""

from __future__ import annotations

import argparse
import sys

from .core.session import Session, load_config


def _make_ctx(config, history_enabled: bool = True):
    from .core.commands import CommandContext
    from .core.history import HistoryStore

    session = Session(
        timeout=config.timeout, angle_mode=config.angle_mode,
        precision=config.precision,
        history_enabled=config.history_enabled and history_enabled,
    )
    history = None
    if session.history_enabled:
        try:
            history = HistoryStore()
        except Exception:
            history = None
    return CommandContext(session=session, config=config, history=history)


def _close_ctx(ctx) -> None:
    if ctx.history is not None:
        ctx.history.close()


def cmd_repl(args: argparse.Namespace) -> int:
    """Line-based REPL: works in pipes/scripts, no TTY required."""
    config = load_config()
    ctx = _make_ctx(config)
    interactive = sys.stdin.isatty()
    if interactive:
        print("Unicalc REPL — /help pour les commandes, /quit pour sortir.")
    try:
        for line in sys.stdin:
            line = line.rstrip("\n")
            if not line.strip():
                continue
            out = _run_line(ctx, line)
            if out:
                print(out)
            if ctx.should_quit:
                break
    except KeyboardInterrupt:
        print("\n(interrupted)")
    finally:
        _close_ctx(ctx)
    return 0


def _run_line(ctx, line: str) -> str:
    from .core.commands import handle_command

    return handle_command(ctx, line)


def cmd_calc(args: argparse.Namespace) -> int:
    config = load_config()
    ctx = _make_ctx(config, history_enabled=False)
    try:
        if args.num:
            ctx.session.mode = "num"
        out = _run_line(ctx, args.expr)
        print(out)
        return 0 if "Error" not in out[:20] else 1
    finally:
        _close_ctx(ctx)


def cmd_plot(args: argparse.Namespace) -> int:
    config = load_config()
    ctx = _make_ctx(config, history_enabled=False)
    try:
        expression = " ".join(args.expr) if isinstance(args.expr, list) else args.expr
        first = expression.strip().split(None, 1)[0].lower() if expression.strip() else ""
        if first in {"add", "list", "show", "toggle", "solo", "edit", "color", "remove", "clear"}:
            print(
                "CLI plot is one-shot: use `unicalc plot 'sin(x)'`. "
                "Scene commands belong to the REPL/TUI: `/plot add sin(x)`, "
                "`/plot list`, `/plot show`, `/export scene.json`."
            )
            return 2
        line = f"/plot {expression}"
        if args.xrange:
            line += f" x={args.xrange}"
        if args.yrange:
            line += f" y={args.yrange}"
        out = _run_line(ctx, line)
        print(out)
        if args.export:
            exp = _run_line(ctx, f"/export {args.export}")
            print(exp)
        return 0
    finally:
        _close_ctx(ctx)


def cmd_cas_op(args: argparse.Namespace) -> int:
    config = load_config()
    ctx = _make_ctx(config, history_enabled=False)
    try:
        line = f"/cas {args.op} {args.expr}"
        if getattr(args, "var", None):
            line += f" {args.var}"
        if getattr(args, "extra", None):
            line += f" {args.extra}"
        print(_run_line(ctx, line))
        return 0
    finally:
        _close_ctx(ctx)


def cmd_octave(args: argparse.Namespace) -> int:
    config = load_config()
    ctx = _make_ctx(config, history_enabled=False)
    try:
        print(_run_line(ctx, f"/octave {args.code}"))
        return 0
    finally:
        _close_ctx(ctx)


def cmd_sage(args: argparse.Namespace) -> int:
    config = load_config()
    ctx = _make_ctx(config, history_enabled=False)
    try:
        print(_run_line(ctx, f"/sage {args.code}"))
        return 0
    finally:
        _close_ctx(ctx)


def cmd_emu(args: argparse.Namespace) -> int:
    config = load_config()
    ctx = _make_ctx(config, history_enabled=False)
    try:
        line = "/emu status"
        if args.action == "tiemu":
            line = "/emu tiemu" + (f" {args.rom}" if args.rom else "")
        elif args.action == "tilp":
            line = "/emu tilp"
        print(_run_line(ctx, line))
        return 0
    finally:
        _close_ctx(ctx)


def cmd_doctor(args: argparse.Namespace) -> int:
    config = load_config()
    from .engines import emu_launcher, octave_bridge, sage_bridge

    print("Unicalc doctor — engine detection")
    print(f"  python        : {sys.version.split()[0]}")
    for name, ok, hint in [
        ("octave", octave_bridge.is_available(config.octave_bin), octave_bridge.INSTALL_HINT),
        ("sage", sage_bridge.is_available(config.sage_bin), sage_bridge.INSTALL_HINT),
    ]:
        print(f"  {name:12}: {'FOUND' if ok else 'NOT FOUND — ' + hint}")
    print(emu_launcher.status_report(config.tiemu_bin, config.tilp_bin))
    for mod in ("sympy", "numpy", "scipy", "matplotlib", "textual"):
        try:
            m = __import__(mod)
            print(f"  {mod:12}: {getattr(m, '__version__', '?')}")
        except Exception as exc:
            print(f"  {mod:12}: MISSING ({exc})")
    return 0


def build_parser() -> argparse.ArgumentParser:
    from . import __version__
    p = argparse.ArgumentParser(prog="unicalc", description="Unified CAS / numeric / plotting calculator (CLI + TUI).")
    p.add_argument("--version", action="version", version=f"unicalc {__version__}")
    sub = p.add_subparsers(dest="command")

    sub.add_parser("repl", help="line-based REPL (pipe-friendly)")

    pc = sub.add_parser("calc", help="one-shot evaluation")
    pc.add_argument("expr")
    pc.add_argument("--num", action="store_true", help="numeric (NumPy) instead of CAS")
    pc.set_defaults(func=cmd_calc)

    pp = sub.add_parser("plot", help="Braille terminal preview (+ optional export)")
    pp.add_argument("expr", nargs="+")
    pp.add_argument("--xrange", default=None, help="e.g. -10..10")
    pp.add_argument("--yrange", default=None)
    pp.add_argument("--export", default=None, help="path .png/.svg/.pdf/.json")
    pp.set_defaults(func=cmd_plot)

    for op in ("diff", "integrate", "solve", "simplify", "factor", "expand"):
        po = sub.add_parser(op, help=f"CAS {op}")
        po.add_argument("expr")
        po.add_argument("var", nargs="?", default="x")
        po.add_argument("extra", nargs="?", default=None)
        po.set_defaults(func=cmd_cas_op, op=op)

    poct = sub.add_parser("octave", help="Octave one-shot (if installed)")
    poct.add_argument("code")
    poct.set_defaults(func=cmd_octave)

    psage = sub.add_parser("sage", help="SageMath one-shot (if installed)")
    psage.add_argument("code")
    psage.set_defaults(func=cmd_sage)

    pemb = sub.add_parser("emu", help="tiemu/tilp detection & launch")
    pemb.add_argument("action", nargs="?", default="status", choices=["status", "tiemu", "tilp"])
    pemb.add_argument("rom", nargs="?", default=None, help="ROM path for tiemu")
    pemb.set_defaults(func=cmd_emu)

    pd = sub.add_parser("doctor", help="engine availability report")
    pd.set_defaults(func=cmd_doctor)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        # Default: interactive TUI. Fall back to REPL when stdout is not a TTY.
        if not sys.stdout.isatty():
            args.command = "repl"
            return cmd_repl(args)
        from .tui.app import run_tui

        return run_tui()
    if args.command == "repl":
        return cmd_repl(args)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
