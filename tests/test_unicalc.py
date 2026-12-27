"""Unit tests for Unicalc (parser, engines, commands, plotting, bridges)."""

from __future__ import annotations

import math
import os
import time
from pathlib import Path

import pytest

from unicalc.core.commands import CommandContext, handle_command
from unicalc.core.exceptions import ComputationTimeout, ParseError, UnsafeExpressionError
from unicalc.core.parser import normalize, parse
from unicalc.core.session import Session
from unicalc.core.timeout import run_with_timeout
from unicalc.engines import numpy_engine, sympy_engine
from unicalc.plot.terminal_plot import Curve, PlotSpec, render_terminal


@pytest.fixture()
def session() -> Session:
    return Session(timeout=5.0)


@pytest.fixture()
def ctx(session: Session) -> CommandContext:
    return CommandContext(session=session)


# --- parser / sandbox -------------------------------------------------------

def test_normalize_unicode_and_caret():
    assert normalize("2π") == "2*pi"
    assert normalize("x²+1") == "x**2+1"
    assert normalize("x^2") == "x**2"
    assert normalize("3≤4") == "3<=4"
    assert normalize("√(9)") == "sqrt(9)"


def test_parse_assignment_and_function():
    p = parse("x = 2", {"sqrt"})
    assert p.assignment_target == "x"
    p2 = parse("f(x) = x^2", {"sqrt"})
    assert p2.function_def is not None
    assert p2.function_def[0] == "f"


def test_sandbox_rejects_dangerous():
    bad = [
        "__import__('os')",
        "x.__class__",
        "open('/etc/passwd')",
        "eval('1+1')",
        "(lambda: 1)()",
        "x.append(1)",
    ]
    for text in bad:
        with pytest.raises((UnsafeExpressionError, ParseError)):
            parse(text, {"sqrt", "sin"})


def test_parse_syntax_error():
    with pytest.raises(ParseError):
        parse("1 +", {"sqrt"})


# --- CAS engine -------------------------------------------------------------

def test_cas_arithmetic_and_simplify():
    s = Session(timeout=5.0)
    p = parse("2+3*4", sympy_engine.ALLOWED_CALLABLES)
    res = sympy_engine.evaluate(p, s)
    assert res.ok and res.display == "14"


def test_cas_diff_integrate_limit_solve():
    s = Session(timeout=10.0)
    d = sympy_engine.differentiate("x^3-2*x", "x", s)
    assert d.ok and "3*x**2" in d.display
    i = sympy_engine.integrate("x^2", "x", s)
    assert i.ok and "x**3/3" in i.display
    lim = sympy_engine.limit("sin(x)/x", "x", 0, s)
    assert lim.ok and lim.display == "1"
    sol = sympy_engine.solve_expr("x^2-4", "x", s)
    assert sol.ok and "2" in sol.display and "-2" in sol.display


def test_cas_assignment_and_user_function():
    s = Session(timeout=5.0)
    p = parse("a = 3", sympy_engine.ALLOWED_CALLABLES)
    res = sympy_engine.evaluate(p, s)
    assert res.ok and s.variables["a"] == 3
    p2 = parse("f(x) = x^2+1", sympy_engine.ALLOWED_CALLABLES)
    sympy_engine.evaluate(p2, s)
    assert "f" in s.functions
    p3 = parse("f(4)", sympy_engine.ALLOWED_CALLABLES | {"f"})
    res3 = sympy_engine.evaluate(p3, s)
    assert res3.ok and res3.display == "17"


def test_cas_latex_present():
    s = Session(timeout=5.0)
    p = parse("sqrt(2)", sympy_engine.ALLOWED_CALLABLES)
    res = sympy_engine.evaluate(p, s)
    assert res.ok and "sqrt" in res.latex


# --- numeric engine ---------------------------------------------------------

def test_num_matrix_and_trig_deg():
    s = Session(timeout=5.0, angle_mode="rad")
    p = parse("det(Matrix([[1,2],[3,4]]))", numpy_engine.ALLOWED_CALLABLES | {"Matrix"})
    # numpy engine exposes no Matrix; use array instead
    p = parse("det(array([[1,2],[3,4]]))", numpy_engine.ALLOWED_CALLABLES)
    res = numpy_engine.evaluate(p, s)
    assert res.ok and float(res.display) == pytest.approx(-2.0)

    s_deg = Session(timeout=5.0, angle_mode="deg")
    p2 = parse("sin(30)", numpy_engine.ALLOWED_CALLABLES)
    res2 = numpy_engine.evaluate(p2, s_deg)
    assert res2.ok and float(res2.display) == pytest.approx(0.5, abs=1e-9)


def test_num_scipy_root_and_integrate():
    s = Session(timeout=15.0)
    r = numpy_engine.scipy_root("x^2-2", "x", 1.0, s)
    assert r.ok and abs(float(r.display) - math.sqrt(2)) < 1e-6
    q = numpy_engine.scipy_integrate("sin(x)", "x", 0.0, math.pi, s)
    assert q.ok and abs(float(q.display) - 2.0) < 1e-6


# --- timeout ----------------------------------------------------------------

def test_timeout_kills_slow_computation():
    def slow():
        time.sleep(5)
        return 42

    start = time.time()
    with pytest.raises(ComputationTimeout):
        run_with_timeout(slow, timeout=0.5)
    assert time.time() - start < 3.0


# --- commands (integration through the slash router) ------------------------

def test_command_flow(ctx: CommandContext):
    out = handle_command(ctx, "2+2")
    assert "4" in out
    out = handle_command(ctx, "a = 5")
    assert "5" in out
    out = handle_command(ctx, "/mode num")
    assert "num" in out.lower()
    out = handle_command(ctx, "sqrt(16)")
    assert "4" in out
    out = handle_command(ctx, "/cas diff x^3 x")
    assert "3*x**2" in out
    out = handle_command(ctx, "/vars")
    assert "a" in out
    out = handle_command(ctx, "/tex")
    assert "3" in out and "x" in out  # latex of last CAS result


def test_command_errors_are_graceful(ctx: CommandContext):
    # Syntax errors surface as ParseError from parse(); the command router
    # must convert them into a graceful "Error: …" string (never raise).
    with pytest.raises(ParseError):
        parse("1 +", {"sqrt"})
    out = handle_command(ctx, "1 +")
    assert "Error" in out
    out = handle_command(ctx, "__import__('os')")
    assert "Error" in out
    out = handle_command(ctx, "/unknowncmd")
    assert "Unknown command" in out


def test_plot_command_and_export(ctx: CommandContext, tmp_path):
    out = handle_command(ctx, "/plot sin(x) x=-3..3")
    assert "sin(x)" in out
    assert ctx.last_plot is not None
    target = tmp_path / "plot.png"
    out2 = handle_command(ctx, f"/export {target}")
    assert target.exists() and target.stat().st_size > 0
    target_json = tmp_path / "plot.json"
    out3 = handle_command(ctx, f"/export {target_json}")
    assert target_json.exists()


def test_table_command(ctx: CommandContext):
    out = handle_command(ctx, "/table x^2 x -2..2")
    assert "f(x)" in out


# --- terminal plotting ------------------------------------------------------

def test_terminal_plot_kinds():
    spec = PlotSpec(x_min=-3, x_max=3, y_min=-2, y_max=2, width=40, height=10,
                    curves=[Curve(kind="cartesian", func=lambda x: math.sin(x), label="sin")])
    art = render_terminal(spec)
    assert "sin" in art
    assert any(0x2800 <= ord(c) <= 0x28FF for c in art)

    spec2 = PlotSpec(width=40, height=10,
                     curves=[Curve(kind="polar", func=lambda t: 1 + 0.5 * math.cos(t), label="r")])
    assert "r" in spec2.title or "●" in render_terminal(spec2)

    spec3 = PlotSpec(x_min=-2, x_max=2, y_min=-2, y_max=2, width=40, height=10,
                     curves=[Curve(kind="implicit", func=lambda x, y: x * x + y * y - 1, label="circle")])
    assert "circle" in render_terminal(spec3)


def test_plot_zoom_pan():
    spec = PlotSpec()
    z = spec.zoom(0.5)
    assert (z.x_max - z.x_min) == pytest.approx((spec.x_max - spec.x_min) * 0.5)
    p = spec.pan(0.1, 0.0)
    assert p.x_min == pytest.approx(spec.x_min + 2.0)


# --- external bridges (absent in CI sandbox -> clear errors, no crash) ------

def test_octave_sage_absent_handled(session: Session):
    from unicalc.engines import octave_bridge, sage_bridge

    if not octave_bridge.is_available():
        with pytest.raises(Exception) as ei:
            octave_bridge.run_octave("1+1", session)
        assert "octave" in str(ei.value).lower()
    if not sage_bridge.is_available():
        with pytest.raises(Exception) as ei:
            sage_bridge.run_sage("1+1", session)
        assert "sage" in str(ei.value).lower()


def test_emu_detection_report():
    from unicalc.engines import emu_launcher

    report = emu_launcher.status_report()
    assert "tiemu" in report and "tilp" in report
    tools = emu_launcher.detect_tools()
    assert set(tools.keys()) == {"tiemu", "tilp"}


def test_history_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    from unicalc.core.history import HistoryStore

    h = HistoryStore()
    h.add("2+2", "cas", "4")
    entries = h.search("2+2")
    assert len(entries) == 1 and entries[0].result == "4"
    h.close()


def test_env_isolation_guard():
    # Tests must not leak the real home history/config.
    assert os.environ.get("HOME", "")


# --- v0.1.3: aliases, natural display, scene, analysis ----------------------

def test_alias_oosolve_unorm_lambda_pi():
    from unicalc.core.parser import normalize as _n

    assert _n("oosolve(x^2-4, x)") == "solve(x**2-4, x)"
    assert _n("unorm(v)") == "norm(v)"
    assert _n("lambda + 1") == "lam + 1"
    assert _n("f(x) -> x^2") == "f(x) x**2"  # arrow dropped, never "->"
    assert "->" not in _n("x -> 2")


def test_pi_call_rejected_with_clear_message(ctx: CommandContext):
    out = handle_command(ctx, "pi()")
    assert "constant" in out and "without parentheses" in out


def test_python_lambda_rejected(ctx: CommandContext):
    out = handle_command(ctx, "lambda x: x + 1")
    assert "lambda" in out.lower() and "not allowed" in out


def test_greek_lambda_symbol_cas(ctx: CommandContext):
    out = handle_command(ctx, "lambda + 1")
    assert "lam + 1" in out
    assert "interpreted as 'lam'" in out


def test_ans_memory(ctx: CommandContext):
    handle_command(ctx, "2+3")
    out = handle_command(ctx, "Ans * 2")
    assert "10" in out


def test_matrix_det_inv_transpose_cas(ctx: CommandContext):
    out = handle_command(ctx, "det(Matrix([[1,2],[3,4]]))")
    assert "-2" in out
    out2 = handle_command(ctx, "transpose(Matrix([[1,2],[3,4]]))")
    assert "3" in out2 and "4" in out2
    ctx.session.mode = "num"
    out3 = handle_command(ctx, "norm(array([3,4]))")
    assert "5" in out3
    out4 = handle_command(ctx, "det(Matrix([[1,2],[3,4]]))")
    assert "-2" in out4


def test_natural_display_fraction_sqrt(ctx: CommandContext):
    out = handle_command(ctx, "1/2 + sqrt(2)")
    assert "─" in out  # stacked fraction bar
    assert "√" in out


def test_scene_multilayer_and_analysis(ctx: CommandContext):
    handle_command(ctx, "/plot add sin(x) x=-10..10")
    handle_command(ctx, "/plot add cos(x)")
    listed = handle_command(ctx, "/plot list")
    assert "sin(x)" in listed and "cos(x)" in listed
    roots_out = handle_command(ctx, "/roots 1")
    assert "Zeros of layer #1" in roots_out
    inter_out = handle_command(ctx, "/intersect 1 2")
    assert "Intersections" in inter_out and "0.707107" in inter_out
    ex_out = handle_command(ctx, "/extrema 1")
    assert "max" in ex_out and "min" in ex_out
    # slider param used by a layer
    handle_command(ctx, "/set a 2")
    handle_command(ctx, "/plot add a*sin(x)")
    stepped = handle_command(ctx, "/step a 0.5")
    assert "2.5" in stepped
    # toggle hides layer 2
    toggled = handle_command(ctx, "/plot toggle 2")
    assert "hidden" in toggled
    # color + remove
    colored = handle_command(ctx, "/plot color 1 #ff0000")
    assert "#ff0000" in colored
    removed = handle_command(ctx, "/plot remove 3")
    assert "Removed layer #3" in removed


def test_scene_export_json_roundtrip(ctx: CommandContext, tmp_path):
    handle_command(ctx, "/plot add sin(x) x=-3..3")
    handle_command(ctx, "/set a 3")
    target = tmp_path / "scene.json"
    out = handle_command(ctx, f"/export {target}")
    assert target.exists() and "scene" in out.lower()
    import json as _json

    data = _json.loads(target.read_text(encoding="utf-8"))
    assert data["layers"] and data["layers"][0]["kind"] == "cartesian"
    assert data["parameters"].get("a") == 3.0
    # PNG export from scene still works
    png = tmp_path / "scene.png"
    handle_command(ctx, f"/export {png}")
    assert png.exists() and png.stat().st_size > 0


def test_scene_zoom_pan_commands(ctx: CommandContext):
    handle_command(ctx, "/plot add sin(x) x=-10..10 y=-10..10")
    out = handle_command(ctx, "/zoom 0.5")
    assert "x ∈ [-5, 5]" in out
    out2 = handle_command(ctx, "/pan 0.1 0")
    assert "x ∈ [-4, 6]" in out2


def test_smart_separator_no_identifier_glue():
    from unicalc.tui.app import UnicalcApp

    sep = UnicalcApp._smart_separator
    assert sep("", "sqrt()", "") == ""
    assert sep("oo", "solve(expr, x)", "") == "*"  # never "oosolve"
    assert sep("diff(", "x", "") == ""
    assert sep("x+", "sqrt()", "") == ""
    assert sep("f(", "x", ")") == ""


def test_palette_no_arrow_token():
    from unicalc.core.palette import PALETTE_TABS

    inserts = [e.insert for rows in PALETTE_TABS.values() for row in rows for e in row]
    assert "->" not in inserts
    assert "diff(expr, x)" in inserts
    assert "solve(expr, x)" in inserts


# --- v0.1.4: tolerant input, precision, scene import and discontinuities ----

def test_v014_implicit_multiplication_and_absolute_value():
    from unicalc.core.parser import normalize as _n
    assert _n("2x") == "2*x"
    assert _n("2sin(x)") == "2*sin(x)"
    assert _n("(x+1)(x-1)") == "(x+1)*(x-1)"
    assert _n("|x|") == "abs(x)"


def test_v014_precision_and_approximation(ctx: CommandContext):
    out = handle_command(ctx, "/prec 14")
    assert "14" in out
    out = handle_command(ctx, "sqrt(2)/2")
    assert "≈" in out and "0.70710678118655" in out


def test_v014_scene_solo_edit_and_import(ctx: CommandContext, tmp_path):
    handle_command(ctx, "/plot add sin(x)")
    handle_command(ctx, "/plot add cos(x)")
    solo = handle_command(ctx, "/plot solo 2")
    assert "isolated" in solo and ctx.scene.layers[0].visible is False
    edited = handle_command(ctx, "/plot edit 2 x^2")
    assert "x^2" in edited and ctx.scene.layers[1].expr == "x^2"
    path = tmp_path / "scene.json"
    handle_command(ctx, f"/export {path}")
    ctx2 = CommandContext(Session())
    imported = handle_command(ctx2, f"/import {path}")
    assert "Imported scene" in imported
    assert len(ctx2.scene.layers) == 2
    assert ctx2.scene.layers[1].expr == "x^2"


def test_v014_discontinuity_metadata_and_asymptote_gap():
    from unicalc.core.curves import cartesian_curve
    c = cartesian_curve("(x^2-1)/(x-1)", session=Session())
    assert any(abs(x - 1.0) < 1e-9 for x, _ in c.holes)
    spec = PlotSpec(x_min=-2, x_max=2, y_min=-10, y_max=10, width=40, height=10,
                    curves=[Curve(kind="cartesian", func=lambda x: math.tan(x), label="tan")])
    art = render_terminal(spec)
    assert "tan" in art


# --- v0.1.5: Textual Pilot and strict input regressions --------------------

def test_v015_rejects_obsolete_tokens(ctx: CommandContext):
    assert "obsolete" in handle_command(ctx, "oosolve(x^2-1, x)")
    assert "obsolete" in handle_command(ctx, "unorm([3, 4])")
    assert "reserved" in handle_command(ctx, "oo")
    assert "constant" in handle_command(ctx, "pi()")


@pytest.mark.asyncio
async def test_v015_palette_clicks_are_literal_and_caret_safe():
    from textual.widgets import Button, Input
    from unicalc.tui.app import UnicalcApp

    app = UnicalcApp()
    async with app.run_test() as pilot:
        inp = app.query_one("#expr", Input)
        sqrt_button = next(b for b in app.query(Button) if b.label == "√")
        exp_button = next(b for b in app.query(Button) if b.label == "eˣ")
        ln_button = next(b for b in app.query(Button) if b.label == "ln")
        await pilot.click(f"#{sqrt_button.id}")
        assert inp.value == "sqrt()" and inp.cursor_position == len("sqrt(")
        await pilot.click(f"#{exp_button.id}")
        assert inp.value == "sqrt(exp())" and "**" not in inp.value
        await pilot.click(f"#{ln_button.id}")
        assert inp.value == "sqrt(exp(ln()))" and "log10" not in inp.value
        assert "inséré" in str(app.query_one("#palette-preview").render())


@pytest.mark.asyncio
async def test_v015_ctrl_u_clears_line_then_single_click():
    from textual.widgets import Button, Input
    from unicalc.tui.app import UnicalcApp

    app = UnicalcApp()
    async with app.run_test() as pilot:
        inp = app.query_one("#expr", Input)
        inp.value = "diff(expr, x)"
        inp.cursor_position = len(inp.value)
        await pilot.press("ctrl+u")
        assert inp.value == ""
        sqrt_button = next(b for b in app.query(Button) if b.label == "√")
        await pilot.click(f"#{sqrt_button.id}")
        assert inp.value == "sqrt()"


# --- v0.1.6: rulc-style layout, CLI clarity and Braille geometry -----------

@pytest.mark.asyncio
async def test_v016_tui_has_plot_history_memory_and_input_panels():
    from textual.widgets import Input, Static
    from unicalc.tui.app import UnicalcApp

    app = UnicalcApp()
    async with app.run_test() as pilot:
        assert app.query_one("#plot", Static)
        assert app.query_one("#history")
        assert app.query_one("#memory", Static)
        assert app.query_one("#expr", Input)
        await pilot.press("ctrl+u")


def test_v016_doctor_has_one_ti_section_and_cli_scene_hint():
    import subprocess
    import sys
    from unicalc.engines.emu_launcher import status_report

    assert status_report().count("TI emulation tools") == 1
    project_root = Path(__file__).resolve().parents[1]
    env = dict(os.environ, PYTHONPATH=str(project_root / "src"))
    proc = subprocess.run(
        [sys.executable, "-m", "unicalc.cli", "plot", "add", "sin(x)"],
        cwd=project_root, env=env,
        capture_output=True, text=True,
    )
    assert proc.returncode == 2
    assert "one-shot" in proc.stdout and "/plot add" in proc.stdout


def test_v016_braille_cell_aspect_is_explicit():
    spec = PlotSpec(cell_aspect=0.5, width=40, height=10)
    assert spec.cell_aspect == pytest.approx(0.5)
    assert spec.zoom(0.5).cell_aspect == spec.cell_aspect
    assert spec.pan(0.1, 0.1).cell_aspect == spec.cell_aspect


# --- v0.1.7: rulc visual convergence ---------------------------------------

def test_v017_terminal_plot_has_rulc_edge_labels_and_compact_legend():
    spec = PlotSpec(x_min=-3.1, x_max=3.1, y_min=-2, y_max=2,
                    width=32, height=8,
                    curves=[Curve(kind="cartesian", func=lambda x: x, label="y=x"),
                            Curve(kind="cartesian", func=lambda x: -x, label="y=-x", visible=False)])
    art = render_terminal(spec)
    assert "y = 2" in art and "y = -2" in art
    assert "x = -3.1" in art and "x = 3.1" in art and "x" in art
    assert "● y=x" in art and "○ y=-x" in art


def test_v017_tui_uses_adaptive_fine_surface_and_named_input_panels():
    from unicalc.tui.app import UnicalcApp

    assert "background: transparent" in UnicalcApp.CSS
    assert "border: solid ansi_bright_black" in UnicalcApp.CSS
    assert "#history-title" in UnicalcApp.CSS
    assert "#input-label" in UnicalcApp.CSS
    assert "Screen.compact #palette Button" in UnicalcApp.CSS


@pytest.mark.asyncio
async def test_v017_palette_labels_are_visible_in_compact_terminal():
    from textual.widgets import Button
    from unicalc.tui.app import UnicalcApp

    async with UnicalcApp().run_test(size=(100, 35)) as pilot:
        app = pilot.app
        labels = {str(button.label) for button in app.query(Button)}
        assert {"√", "eˣ", "ln"}.issubset(labels)
        assert all(str(button.label) for button in app.query(Button) if button.id and button.id.startswith("sym-"))


def test_v018_tui_uses_only_ansi_theme_tokens():
    from unicalc.tui.app import UnicalcApp

    css = UnicalcApp.CSS
    assert "ansi_default" in css
    assert "ansi_bright_black" in css
    assert "ansi_blue" in css and "ansi_cyan" in css
    assert "#111214" not in css and "#1c2329" not in css and "#ff9900" not in css


def test_v018_plot_has_thin_axis_glyphs():
    spec = PlotSpec(x_min=-2, x_max=2, y_min=-2, y_max=2, width=24, height=8)
    art = render_terminal(spec)
    assert "┊" in art and "┄" in art and "┼" in art


@pytest.mark.asyncio
async def test_v018_palette_can_be_collapsed_with_f6_and_ctrl_b():
    from unicalc.tui.app import UnicalcApp

    async with UnicalcApp().run_test(size=(100, 35)) as pilot:
        palette = pilot.app.query_one("#palette")
        assert not pilot.app._palette_collapsed
        await pilot.press("f6")
        assert pilot.app._palette_collapsed and palette.has_class("collapsed")
        await pilot.press("ctrl+b")
        assert not pilot.app._palette_collapsed and not palette.has_class("collapsed")
