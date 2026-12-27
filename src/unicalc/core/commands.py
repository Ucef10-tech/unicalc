"""Slash-command router shared by the CLI REPL and the Textual TUI.

Commands
--------
    /mode cas|num|octave|sage|emu     switch engine (auto)
    /plot <expr> [x=a..b] [y=c..d]    Braille preview (+ --hd for window)
    /plot polar r=<expr>              polar curve
    /plot param x=<fx> y=<fy>         parametric curve
    /plot implicit <f(x,y)>           implicit curve f(x,y)=0
    /plot seq <u(n)>                  sequence points
    /plot add <...>                   add a layer to the scene (Desmos-style)
    /plot list|show                   list layers / render the scene
    /plot remove N                    remove layer N (1-based)
    /plot clear                       clear all layers
    /plot color N #rrggbb             set layer color (HD export)
    /plot toggle N                    show/hide layer N
    /plot solo N                      show only layer N
    /plot edit N <expr>               edit a cartesian layer
    /set <param> <value>              slider: set parameter, curves re-evaluate
    /step <param> <delta>             slider step
    /roots N                          approximate zeros of layer N
    /intersect N M                    intersections of layers N and M
    /extrema N                        local min/max of layer N
    /zoom [factor]                    zoom scene window (default x0.5)
    /pan <dx> <dy>                    pan scene window (fractions)
    /cas diff <expr> [x] [n]          derivative
    /cas integrate <expr> [x] [a..b]  integral
    /cas limit <expr> x <point>       limit
    /cas solve <expr> [x]             roots of expr=0
    /cas simplify|factor|expand <e>   algebraic simplification
    /num root <expr> x <guess>        SciPy numeric root
    /num integrate <expr> x <a> <b>   SciPy quad
    /octave <code...>                 run Octave (one-shot)
    /sage <code...>                   run SageMath (one-shot)
    /emu status|tiemu [rom]|tilp      TI tools detection/launch
    /tex                              show LaTeX of last result (copyable)
    /copy [tex|display]               copy LaTeX/display to clipboard if available
    /export <file.png|svg|pdf|json>   export scene (HD) or full scene JSON
    /import scene.json                restore a saved scene
    /prec <n>                         decimal precision for approximations
    /table <expr> [x] [a..b]          values + derivative sign table
    /vars                             list session variables/functions
    /clear                            clear session variables
    /history [query]                  search persistent history
    /timeout <seconds>                set computation timeout
    /angle rad|deg                    angle mode (numeric trig)
    /help                             this help
    /quit                             exit
"""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass, field
from typing import Any

from .curves import cartesian_curve, implicit_curve, parametric_curve, polar_curve, sequence_curve, variation_table
from .exceptions import EngineUnavailable, ParseError, UnsafeExpressionError
from .history import HistoryStore
from .parser import parse
from .session import Session
from ..plot.mpl_plot import export_matplotlib, spec_to_json
from ..plot.terminal_plot import PlotSpec, render_terminal

HELP_TEXT = __doc__.strip()


@dataclass
class CommandContext:
    session: Session
    config: Any = None                      # AppConfig
    history: HistoryStore | None = None
    last_result: Any = None                 # EngineResult of last evaluation
    last_plot: PlotSpec | None = None
    last_latex: str = ""
    should_quit: bool = False
    extra_notes: list[str] = field(default_factory=list)
    scene: Any = None                       # core.scene.Scene (lazy, created on first use)


def _fmt_result(res) -> str:
    if not res.ok:
        return f"Error ({res.engine}): {res.error}"
    lines = [res.display]
    # ClassWiz-style: exact (above) -> natural multi-line -> float -> tex.
    natural = getattr(res, "natural", "")
    if natural:
        lines.append(natural)
    if getattr(res, "simplified", "") and res.simplified != res.display:
        lines.append(f"  simplified: {res.simplified}")
    if getattr(res, "float_value", "") and res.float_value != res.display:
        lines.append(f"  ≈ {res.float_value}")
    if getattr(res, "latex", ""):
        lines.append(f"  tex: {res.latex}")
    for note in getattr(res, "notes", []):
        lines.append(f"  [{note}]")
    return "\n".join(lines)


def _parse_range_token(tok: str) -> tuple[float, float] | None:
    m = re.fullmatch(r"([xy])=(-?[\d.eE+-]+)\.\.(-?[\d.eE+-]+)", tok)
    if not m:
        return None
    return (float(m.group(2)), float(m.group(3)))


def handle_plot(ctx: CommandContext, rest: str) -> str:
    # Scene sub-commands (Desmos-style layers) take precedence:
    #   /plot add <kind-args...>   /plot list   /plot remove N
    #   /plot clear   /plot color N #hex   /plot toggle N
    stripped = rest.strip()
    head = stripped.split(None, 1)[0].lower() if stripped else ""
    if head in ("add", "list", "remove", "clear", "color", "toggle", "solo", "edit", "show"):
        return _handle_plot_scene(ctx, rest)
    session = ctx.session
    tokens = shlex.split(rest) if rest.strip() else []
    if not tokens:
        return "Usage: /plot <expr> [x=a..b] [y=c..d] | /plot polar r=<expr> | /plot param x=<fx> y=<fy> | /plot implicit <f> | /plot seq <u(n)>"
    kind = "cartesian"
    expr = ""
    x_range = y_range = None
    fx_text = fy_text = ""
    hd = False
    i = 0
    # leading keyword?
    if tokens[0] in ("polar", "param", "parametric", "implicit", "seq", "sequence"):
        kind = {"parametric": "parametric"}.get(tokens[0], tokens[0])
        if kind == "sequence":
            kind = "seq"
        tokens = tokens[1:]
    for tok in tokens:
        if tok == "--hd":
            hd = True
            continue
        rng = _parse_range_token(tok)
        if tok.startswith("x=") and ".." not in tok and kind == "parametric":
            fx_text = tok[2:]
            continue
        if tok.startswith("y=") and ".." not in tok and kind == "parametric":
            fy_text = tok[2:]
            continue
        if tok.startswith("r=") and kind == "polar":
            expr = tok[2:]
            continue
        if rng is not None:
            if tok[0] == "x":
                x_range = rng
            else:
                y_range = rng
            continue
        expr = tok if not expr else f"{expr} {tok}"
    if kind == "parametric" and not (fx_text and fy_text):
        return "Parametric needs x=<fx> y=<fy>, e.g. /plot param x=cos(t) y=sin(t)"
    if not expr and kind != "parametric":
        return "Missing expression. Usage: /plot <expr> [x=a..b]"
    try:
        if kind == "cartesian":
            curve = cartesian_curve(expr, "x", session)
        elif kind == "polar":
            curve = polar_curve(expr, "t", session)
        elif kind == "parametric":
            curve = parametric_curve(fx_text, fy_text, "t", session)
        elif kind == "implicit":
            curve = implicit_curve(expr, session)
        elif kind == "seq":
            curve = sequence_curve(expr, "n", session)
        else:
            return f"Unknown plot kind '{kind}'."
    except (ParseError, UnsafeExpressionError) as exc:
        return f"Plot parse error: {exc}"
    except Exception as exc:
        return f"Plot error: {type(exc).__name__}: {exc}"
    cfg = ctx.config
    spec = PlotSpec(
        x_min=x_range[0] if x_range else -10.0, x_max=x_range[1] if x_range else 10.0,
        y_min=y_range[0] if y_range else -10.0, y_max=y_range[1] if y_range else 10.0,
        width=getattr(cfg, "plot_width", 96) if cfg else 96,
        height=getattr(cfg, "plot_height", 24) if cfg else 24,
        title=f"{kind}: {expr or (fx_text + ', ' + fy_text)}",
        curves=[curve],
    )
    ctx.last_plot = spec
    out = render_terminal(spec)
    if hd:
        from ..plot.mpl_plot import show_matplotlib

        out += "\n" + show_matplotlib(spec)
    return out


def handle_command(ctx: CommandContext, line: str) -> str:
    """Handle one input line; returns text to display. Never raises for user errors."""
    text = line.strip()
    session = ctx.session
    if not text.startswith("/"):
        return _evaluate_plain(ctx, text)
    parts = text.split(None, 1)
    cmd = parts[0].lower()
    rest = parts[1] if len(parts) > 1 else ""


    try:
        if cmd == "/help":
            return HELP_TEXT
        if cmd in ("/quit", "/exit"):
            ctx.should_quit = True
            return "Bye."
        if cmd == "/mode":
            mode = rest.strip().lower()
            if mode not in ("cas", "num", "octave", "sage", "emu", "auto"):
                return "Usage: /mode cas|num|octave|sage|emu|auto"
            if mode == "auto":
                session.mode = "cas"
                return "Mode: auto (default CAS; use /mode num for numeric, /octave, /sage one-shots)."
            session.mode = mode
            extra = ""
            if mode == "octave":
                from ..engines.octave_bridge import is_available as oct_ok

                extra = " (octave found)" if oct_ok(getattr(ctx.config, "octave_bin", "octave")) else " (WARNING: octave binary not found — lines will fail with install hint)"
            if mode == "sage":
                from ..engines.sage_bridge import is_available as sage_ok

                extra = " (sage found)" if sage_ok(getattr(ctx.config, "sage_bin", "sage")) else " (WARNING: sage binary not found — lines will fail with install hint)"
            return f"Mode: {mode}{extra}"
        if cmd == "/plot":
            return handle_plot(ctx, rest)
        if cmd == "/set":
            return _handle_set(ctx, rest)
        if cmd == "/step":
            return _handle_step(ctx, rest)
        if cmd == "/roots":
            return _handle_roots(ctx, rest)
        if cmd == "/intersect":
            return _handle_intersect(ctx, rest)
        if cmd == "/extrema":
            return _handle_extrema(ctx, rest)
        if cmd == "/zoom":
            return _handle_zoom(ctx, rest)
        if cmd == "/pan":
            return _handle_pan(ctx, rest)
        if cmd == "/cas":
            return _handle_cas(ctx, rest)
        if cmd == "/num":
            return _handle_num(ctx, rest)
        if cmd == "/octave":
            from ..engines.octave_bridge import run_octave

            if not rest.strip():
                return "Usage: /octave <code>"
            res = run_octave(rest, session, bin_name=getattr(ctx.config, "octave_bin", "octave"))
            ctx.last_result = res
            return _fmt_result(res)
        if cmd == "/sage":
            from ..engines.sage_bridge import run_sage

            if not rest.strip():
                return "Usage: /sage <code>"
            res = run_sage(rest, session, bin_name=getattr(ctx.config, "sage_bin", "sage"))
            ctx.last_result = res
            return _fmt_result(res)
        if cmd == "/emu":
            return _handle_emu(ctx, rest)
        if cmd == "/tex":
            if ctx.last_latex:
                return ctx.last_latex
            if ctx.last_result is not None and getattr(ctx.last_result, "latex", ""):
                return ctx.last_result.latex
            return "(no LaTeX for the last result — evaluate a CAS expression first)"
        if cmd == "/copy":
            return _handle_copy(ctx, rest)
        if cmd == "/export":
            return _handle_export(ctx, rest)
        if cmd == "/import":
            return _handle_import(ctx, rest)
        if cmd == "/prec":
            try:
                n = int(rest.strip())
                if not 1 <= n <= 100:
                    raise ValueError
                session.precision = n
                return f"Precision: {n} decimal digits"
            except ValueError:
                return "Usage: /prec <1..100>"
        if cmd == "/table":
            return _handle_table(ctx, rest)
        if cmd == "/vars":
            if not session.variables and not session.functions:
                return "(no variables or functions defined — try: x = 2, f(x) = x^2)"
            lines = []
            for k, v in sorted(session.variables.items()):
                lines.append(f"  {k} = {v}")
            for k, (params, body) in sorted(session.functions.items()):
                lines.append(f"  {k}({', '.join(params)}) = {body}")
            return "Session:\n" + "\n".join(lines)
        if cmd == "/clear":
            session.clear()
            return "Session cleared."
        if cmd == "/history":
            if ctx.history is None:
                return "(history disabled)"
            entries = ctx.history.search(rest.strip()) if rest.strip() else ctx.history.recent(30)
            if not entries:
                return "(history empty)"
            return "\n".join(f"  [{e.mode}] {e.source}  →  {e.result[:120]}" for e in entries)
        if cmd == "/timeout":
            try:
                session.timeout = float(rest.strip())
            except ValueError:
                return "Usage: /timeout <seconds>"
            return f"Timeout: {session.timeout:g}s"
        if cmd == "/angle":
            mode = rest.strip().lower()
            if mode not in ("rad", "deg"):
                return "Usage: /angle rad|deg"
            session.angle_mode = mode
            return f"Angle mode: {mode} (numeric trig)"
        return f"Unknown command '{cmd}'. Type /help."
    except EngineUnavailable as exc:
        return f"Error: {exc}"
    except (ParseError, UnsafeExpressionError) as exc:
        return f"Error: {exc}"
    except Exception as exc:  # last-resort guard: TUI/REPL must never crash on user input
        return f"Error: {type(exc).__name__}: {exc}"


def _handle_cas(ctx: CommandContext, rest: str) -> str:
    from ..engines import sympy_engine

    parts = rest.split(None, 1)
    if not parts:
        return "Usage: /cas diff|integrate|limit|solve|simplify|factor|expand ..."
    op = parts[0].lower()
    arg = parts[1] if len(parts) > 1 else ""
    session = ctx.session
    if op in ("simplify", "factor", "expand", "together", "apart"):
        if not arg.strip():
            return f"Usage: /cas {op} <expr>"
        parsed = parse(arg, sympy_engine.ALLOWED_CALLABLES)
        ns = sympy_engine.namespace(session)
        expr = eval(parsed.compile(), {"__builtins__": {}}, ns)
        fn = getattr(sympy_engine._sp(), op)
        res = sympy_engine._format_value(fn(expr))
        ctx.last_result, ctx.last_latex = res, res.latex
        return _fmt_result(res)
    if op == "diff":
        toks = shlex.split(arg)
        if not toks:
            return "Usage: /cas diff <expr> [var] [order]"
        var = toks[1] if len(toks) > 1 else "x"
        order = int(toks[2]) if len(toks) > 2 else 1
        res = sympy_engine.differentiate(toks[0], var, session, order=order)
    elif op == "integrate":
        toks = shlex.split(arg)
        if not toks:
            return "Usage: /cas integrate <expr> [var] [a..b]"
        var = toks[1] if len(toks) > 1 else "x"
        bounds = None
        if len(toks) > 2 and ".." in toks[2]:
            a_str, b_str = toks[2].split("..", 1)
            import sympy as _sp

            bounds = (_sp.sympify(a_str), _sp.sympify(b_str))
        res = sympy_engine.integrate(toks[0], var, session, bounds=bounds)
    elif op == "limit":
        toks = shlex.split(arg)
        if len(toks) < 3:
            return "Usage: /cas limit <expr> <var> <point>"
        import sympy as _sp

        res = sympy_engine.limit(toks[0], toks[1], _sp.sympify(toks[2]), session)
    elif op == "solve":
        toks = shlex.split(arg)
        if not toks:
            return "Usage: /cas solve <expr> [var]"
        var = toks[1] if len(toks) > 1 else "x"
        res = sympy_engine.solve_expr(toks[0], var, session)
    else:
        return f"Unknown /cas operation '{op}'. Try diff, integrate, limit, solve, simplify, factor, expand."
    ctx.last_result, ctx.last_latex = res, res.latex
    return _fmt_result(res)


def _handle_num(ctx: CommandContext, rest: str) -> str:
    from ..engines import numpy_engine

    parts = rest.split(None, 1)
    if not parts:
        return "Usage: /num root <expr> <var> <guess> | /num integrate <expr> <var> <a> <b>"
    op = parts[0].lower()
    arg = parts[1] if len(parts) > 1 else ""
    toks = shlex.split(arg)
    if op == "root":
        if len(toks) < 3:
            return "Usage: /num root <expr> <var> <guess>"
        res = numpy_engine.scipy_root(toks[0], toks[1], float(toks[2]), ctx.session)
    elif op == "integrate":
        if len(toks) < 4:
            return "Usage: /num integrate <expr> <var> <a> <b>"
        res = numpy_engine.scipy_integrate(toks[0], toks[1], float(toks[2]), float(toks[3]), ctx.session)
    else:
        return f"Unknown /num operation '{op}'."
    ctx.last_result = res
    return _fmt_result(res)


def _handle_emu(ctx: CommandContext, rest: str) -> str:
    from ..engines import emu_launcher

    toks = rest.split()
    sub = toks[0].lower() if toks else "status"
    cfg = ctx.config
    tiemu_bin = getattr(cfg, "tiemu_bin", "tiemu") if cfg else "tiemu"
    tilp_bin = getattr(cfg, "tilp_bin", "tilp") if cfg else "tilp"
    if sub == "status":
        return emu_launcher.status_report(tiemu_bin, tilp_bin)
    if sub == "tiemu":
        rom = toks[1] if len(toks) > 1 else None
        emu_launcher.launch_tiemu(rom, bin_name=tiemu_bin)
        return f"tiemu launched detached (logs: ~/.local/state/unicalc/logs/tiemu.log). ROM: {rom or '(default)'}"
    if sub == "tilp":
        emu_launcher.launch_tilp(bin_name=tilp_bin)
        return "tilp launched detached (logs: ~/.local/state/unicalc/logs/tilp.log)."
    return "Usage: /emu status | /emu tiemu [rom_path] | /emu tilp"


def _handle_export(ctx: CommandContext, rest: str) -> str:
    return _handle_export_impl(ctx, rest)


def _handle_set(ctx: CommandContext, rest: str) -> str:
    toks = rest.split()
    if len(toks) < 2:
        return "Usage: /set <param> <value>   (slider: curves re-evaluate)"
    try:
        value = float(toks[1])
    except ValueError:
        return f"Error: '{toks[1]}' is not a number."
    scene = _get_scene(ctx)
    msg = scene.set_param(toks[0], value)
    return msg + ("\n" + _render_scene(ctx) if scene.layers else "")


def _handle_step(ctx: CommandContext, rest: str) -> str:
    toks = rest.split()
    if len(toks) < 2:
        return "Usage: /step <param> <delta>   (slider step)"
    try:
        delta = float(toks[1])
    except ValueError:
        return f"Error: '{toks[1]}' is not a number."
    scene = _get_scene(ctx)
    msg = scene.step_param(toks[0], delta)
    return msg + ("\n" + _render_scene(ctx) if scene.layers else "")


def _handle_roots(ctx: CommandContext, rest: str) -> str:
    toks = rest.split()
    if not toks:
        return "Usage: /roots <layer-number>   (approximate zeros on the window)"
    try:
        n = int(toks[0])
    except ValueError:
        return "Usage: /roots <layer-number>"
    scene = _get_scene(ctx)
    try:
        roots = scene.roots(n)
    except Exception as exc:
        return f"Error: {exc}"
    if not roots:
        return f"No zero found for layer #{n} on [{scene.x_min:g}, {scene.x_max:g}] (sign-change scan)."
    return f"Zeros of layer #{n}: " + ", ".join(f"{r:.6g}" for r in roots)


def _handle_intersect(ctx: CommandContext, rest: str) -> str:
    toks = rest.split()
    if len(toks) < 2:
        return "Usage: /intersect <layer1> <layer2>"
    try:
        i1, i2 = int(toks[0]), int(toks[1])
    except ValueError:
        return "Usage: /intersect <layer1> <layer2>"
    scene = _get_scene(ctx)
    try:
        pts = scene.intersect(i1, i2)
    except Exception as exc:
        return f"Error: {exc}"
    if not pts:
        return f"No intersection between layers #{i1} and #{i2} on the window."
    return f"Intersections #{i1}∩#{i2}: " + ", ".join(f"({x:.6g}, {y:.6g})" for x, y in pts)


def _handle_extrema(ctx: CommandContext, rest: str) -> str:
    toks = rest.split()
    if not toks:
        return "Usage: /extrema <layer-number>"
    try:
        n = int(toks[0])
    except ValueError:
        return "Usage: /extrema <layer-number>"
    scene = _get_scene(ctx)
    try:
        ex = scene.extrema(n)
    except Exception as exc:
        return f"Error: {exc}"
    if not ex:
        return f"No local extremum for layer #{n} on the window."
    return f"Extrema of layer #{n}: " + ", ".join(f"{kind} ({x:.6g}, {y:.6g})" for kind, x, y in ex)


def _handle_zoom(ctx: CommandContext, rest: str) -> str:
    scene = _get_scene(ctx)
    toks = rest.split()
    factor = 0.5
    if toks:
        try:
            factor = float(toks[0])
        except ValueError:
            return "Usage: /zoom [factor]   (factor<1 zooms in, >1 zooms out; default 0.5)"
    cx = (scene.x_min + scene.x_max) / 2
    cy = (scene.y_min + scene.y_max) / 2
    hw = (scene.x_max - scene.x_min) / 2 * factor
    hh = (scene.y_max - scene.y_min) / 2 * factor
    scene.x_min, scene.x_max = cx - hw, cx + hw
    scene.y_min, scene.y_max = cy - hh, cy + hh
    return scene.window_text() + ("\n" + _render_scene(ctx) if scene.layers else "")


def _handle_pan(ctx: CommandContext, rest: str) -> str:
    scene = _get_scene(ctx)
    toks = rest.split()
    if len(toks) < 2:
        return "Usage: /pan <dx_frac> <dy_frac>   (fractions of window size)"
    try:
        dxf, dyf = float(toks[0]), float(toks[1])
    except ValueError:
        return "Usage: /pan <dx_frac> <dy_frac>"
    dx = dxf * (scene.x_max - scene.x_min)
    dy = dyf * (scene.y_max - scene.y_min)
    scene.x_min += dx
    scene.x_max += dx
    scene.y_min += dy
    scene.y_max += dy
    return scene.window_text() + ("\n" + _render_scene(ctx) if scene.layers else "")


def _handle_import(ctx: CommandContext, rest: str) -> str:
    from pathlib import Path
    target = rest.strip()
    if not target:
        return "Usage: /import scene.json"
    if not target.lower().endswith(".json"):
        return "Import requires a .json scene file."
    try:
        from .scene import Scene
        p = Path(target).expanduser()
        ctx.scene = Scene.from_json(p.read_text(encoding="utf-8"), ctx.session)
        ctx.last_plot = _render_scene_spec(ctx)
        return f"Imported scene: {p}\n" + ctx.scene.list_text()
    except Exception as exc:
        return f"Import error: {type(exc).__name__}: {exc}"

def _handle_export_impl(ctx: CommandContext, rest: str) -> str:
    target = rest.strip()
    if not target:
        return "Usage: /export <file.png|file.svg|file.pdf|file.json>  (exports the last /plot)"
    # Scene-aware export: when layers exist, export the whole scene
    # (window + layers + parameters) — Desmos-style state dump.
    scene = ctx.scene
    has_scene = scene is not None and bool(getattr(scene, "layers", None))
    if ctx.last_plot is None and not has_scene:
        return "Nothing to export yet — run /plot or /plot add first."
    low = target.lower()
    if low.endswith(".json"):
        from pathlib import Path

        p = Path(target).expanduser()
        p.parent.mkdir(parents=True, exist_ok=True)
        if has_scene:
            p.write_text(scene.to_json(), encoding="utf-8")
            return f"Exported scene JSON: {p}"
        p.write_text(spec_to_json(ctx.last_plot), encoding="utf-8")
        return f"Exported JSON bridge: {p}"
    if low.endswith((".png", ".svg", ".pdf")):
        spec = ctx.last_plot
        if has_scene:
            spec = _render_scene_spec(ctx)
        out = export_matplotlib(spec, target)
        return f"Exported: {out}"
    return "Export format must be .png, .svg, .pdf or .json."


def _render_scene_spec(ctx: CommandContext):
    scene = _get_scene(ctx)
    cfg = ctx.config
    return scene.to_spec(
        width=getattr(cfg, "plot_width", 96) if cfg else 96,
        height=getattr(cfg, "plot_height", 24) if cfg else 24,
    )


def _handle_copy(ctx: CommandContext, rest: str) -> str:
    """Copy last LaTeX (or display) to the clipboard if a tool exists.

    Tries wl-copy (Wayland), then xclip/xsel (X11).  Never crashes: when no
    tool is present the text is returned for manual copying.
    """
    import shutil
    import subprocess

    what = rest.strip().lower() or "tex"
    res = ctx.last_result
    if what in ("tex", "latex"):
        text = ctx.last_latex or (getattr(res, "latex", "") if res else "")
        if not text:
            return "(no LaTeX to copy — evaluate a CAS expression first, then /copy tex)"
    elif what == "display":
        text = getattr(res, "display", "") if res else ""
        if not text:
            return "(nothing to copy yet)"
    else:
        return "Usage: /copy [tex|display]"
    for tool, args in (("wl-copy", []), ("xclip", ["-selection", "clipboard"]), ("xsel", ["--clipboard", "--input"])):
        path = shutil.which(tool)
        if path:
            try:
                subprocess.run([path, *args], input=text.encode(), timeout=5, check=False)
                return f"Copied to clipboard via {tool}: {text[:120]}"
            except Exception:
                continue
    return f"(no clipboard tool found — install wl-clipboard/xclip/xsel; text: {text})"


def _handle_table(ctx: CommandContext, rest: str) -> str:
    toks = shlex.split(rest) if rest.strip() else []
    if not toks:
        return "Usage: /table <expr> [var] [a..b]"
    var = toks[1] if len(toks) > 1 else "x"
    a, b = -5.0, 5.0
    if len(toks) > 2 and ".." in toks[2]:
        a_str, b_str = toks[2].split("..", 1)
        a, b = float(a_str), float(b_str)
    return variation_table(toks[0], var, ctx.session, a, b)


def _evaluate_plain(ctx: CommandContext, text: str) -> str:
    session = ctx.session
    if not text:
        return ""
    mode = session.mode
    if mode == "octave":
        from ..engines.octave_bridge import evaluate_text

        res = evaluate_text(text, session, bin_name=getattr(ctx.config, "octave_bin", "octave"))
        ctx.last_result = res
        _record(ctx, text, mode, res.display if res.ok else res.error)
        return _fmt_result(res)
    if mode == "sage":
        from ..engines.sage_bridge import evaluate_text

        res = evaluate_text(text, session, bin_name=getattr(ctx.config, "sage_bin", "sage"))
        ctx.last_result = res
        _record(ctx, text, mode, res.display if res.ok else res.error)
        return _fmt_result(res)
    if mode == "emu":
        return ("Emu mode: use /emu status, /emu tiemu [rom], /emu tilp to manage external TI tools. "
                "For calculation, switch with /mode cas (or /mode num).")
    if mode == "num":
        from ..engines import numpy_engine

        try:
            parsed = parse(text, numpy_engine.ALLOWED_CALLABLES | _session_callables(ctx))
        except (ParseError, UnsafeExpressionError) as exc:
            return f"Error: {exc}"
        res = numpy_engine.evaluate(parsed, session)
    else:  # cas / auto
        from ..engines import sympy_engine

        try:
            parsed = parse(text, sympy_engine.ALLOWED_CALLABLES | _session_callables(ctx))
        except (ParseError, UnsafeExpressionError) as exc:
            return f"Error: {exc}"
        res = sympy_engine.evaluate(parsed, session)
    ctx.last_result = res
    if res.latex:
        ctx.last_latex = res.latex
    if res.ok and parsed.assignment_target is None and not parsed.function_def:
        # Calculator-style Ans
        session.set_var("Ans", res.value)
    _record(ctx, text, mode, res.display if res.ok else res.error)
    return _fmt_result(res)


def _session_callables(ctx: CommandContext) -> set[str]:
    return set(ctx.session.functions.keys())


def _record(ctx: CommandContext, source: str, mode: str, result: str) -> None:
    if ctx.history is not None and ctx.session.history_enabled:
        try:
            ctx.history.add(source, mode, result)
        except Exception:
            pass


def _get_scene(ctx: CommandContext):
    if ctx.scene is None:
        from .scene import Scene

        ctx.scene = Scene(session=ctx.session)
    return ctx.scene


def _parse_layer_args(rest: str):
    """Parse '/plot add ...' tail into (Layer, x_range, y_range, hd)."""
    from .scene import Layer

    tokens = shlex.split(rest) if rest.strip() else []
    kind = "cartesian"
    expr = ""
    fx_text = fy_text = ""
    x_range = y_range = None
    hd = False
    label = ""
    if tokens and tokens[0] in ("polar", "param", "parametric", "implicit", "seq", "sequence"):
        kind = {"parametric": "parametric", "sequence": "sequence"}.get(tokens[0], tokens[0])
        tokens = tokens[1:]
    for tok in tokens:
        if tok == "--hd":
            hd = True
            continue
        if tok.startswith("label="):
            label = tok[len("label="):]
            continue
        rng = _parse_range_token(tok)
        if tok.startswith("x=") and ".." not in tok and kind == "parametric":
            fx_text = tok[2:]
            continue
        if tok.startswith("y=") and ".." not in tok and kind == "parametric":
            fy_text = tok[2:]
            continue
        if tok.startswith("r=") and kind == "polar":
            expr = tok[2:]
            continue
        if rng is not None:
            if tok[0] == "x":
                x_range = rng
            else:
                y_range = rng
            continue
        expr = tok if not expr else f"{expr} {tok}"
    var = "t" if kind in ("polar", "parametric") else ("n" if kind == "sequence" else "x")
    layer = Layer(kind=kind, expr=expr, var=var, fx_text=fx_text, fy_text=fy_text, label=label)
    return layer, x_range, y_range, hd


def _render_scene(ctx: CommandContext, hd: bool = False) -> str:
    scene = _get_scene(ctx)
    cfg = ctx.config
    spec = scene.to_spec(
        width=getattr(cfg, "plot_width", 96) if cfg else 96,
        height=getattr(cfg, "plot_height", 24) if cfg else 24,
    )
    ctx.last_plot = spec
    out = render_terminal(spec)
    if hd:
        from ..plot.mpl_plot import show_matplotlib

        out += "\n" + show_matplotlib(spec)
    return out


def _handle_plot_scene(ctx: CommandContext, rest: str) -> str:
    scene = _get_scene(ctx)
    parts = rest.strip().split(None, 1)
    sub = parts[0].lower()
    tail = parts[1] if len(parts) > 1 else ""
    try:
        if sub == "add":
            layer, x_range, y_range, hd = _parse_layer_args(tail)
            if layer.kind == "parametric" and not (layer.fx_text and layer.fy_text):
                return "Parametric layer needs x=<fx> y=<fy>, e.g. /plot add param x=cos(t) y=sin(t)"
            if not layer.expr and layer.kind != "parametric":
                return "Missing expression. Usage: /plot add <expr> [x=a..b]"
            # Validate by building once (surfaces parse errors early).
            layer.build(ctx.session)
            idx = scene.add_layer(layer)
            if x_range:
                scene.x_min, scene.x_max = x_range
            if y_range:
                scene.y_min, scene.y_max = y_range
            return f"Layer #{idx} added ({layer.kind}: {layer.expr or layer.fx_text}).\n" + _render_scene(ctx, hd=hd)
        if sub in ("list", "show"):
            if sub == "show" and not scene.layers:
                return scene.list_text()
            return scene.list_text() + ("\n" + _render_scene(ctx) if sub == "show" and scene.layers else "")
        if sub == "remove":
            try:
                n = int(tail.strip().split()[0])
            except Exception:
                return "Usage: /plot remove <layer-number>"
            removed = scene.remove_layer(n)
            return f"Removed layer #{n} ({removed.kind}: {removed.expr}).\n" + scene.list_text()
        if sub == "clear":
            scene.clear()
            return "Scene cleared (all layers removed)."
        if sub == "color":
            toks = tail.split()
            if len(toks) < 2:
                return "Usage: /plot color <layer-number> <#rrggbb>"
            layer = scene.get(int(toks[0]))
            layer.color = toks[1]
            return f"Layer #{toks[0]} color set to {toks[1]}."
        if sub == "solo":
            n = int(tail.strip().split()[0])
            scene.get(n)
            for i, layer in enumerate(scene.layers, 1):
                layer.visible = i == n
            return f"Layer #{n} isolated.\n" + _render_scene(ctx)
        if sub == "edit":
            toks = tail.split(None, 1)
            if len(toks) < 2:
                return "Usage: /plot edit <layer-number> <expression>"
            layer = scene.get(int(toks[0]))
            if layer.kind != "cartesian":
                return "Only cartesian layers can be edited with this command."
            layer.build(ctx.session)  # validate current layer
            from .curves import cartesian_curve
            cartesian_curve(toks[1], layer.var, ctx.session)  # validate new expression
            layer.expr = toks[1]
            return f"Layer #{toks[0]} edited: {layer.expr}\n" + _render_scene(ctx)
        if sub == "toggle":
            try:
                n = int(tail.strip().split()[0])
            except Exception:
                return "Usage: /plot toggle <layer-number>"
            layer = scene.get(n)
            layer.visible = not layer.visible
            state = "visible" if layer.visible else "hidden"
            return f"Layer #{n} is now {state}.\n" + _render_scene(ctx)
    except IndexError as exc:
        return f"Error: {exc}"
    except (ParseError, UnsafeExpressionError) as exc:
        return f"Plot parse error: {exc}"
    except Exception as exc:
        return f"Plot error: {type(exc).__name__}: {exc}"
    return f"Unknown /plot sub-command '{sub}'. Try add/list/remove/clear/color/toggle."
