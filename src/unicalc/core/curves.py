"""Build plot-ready callables from user text (shared by CLI and TUI).

User functions are evaluated through the *numeric* engine namespace
(NumPy-backed) so plotting stays fast and vectorisation-friendly; the
validated AST is compiled once per curve, then called per sample point.
"""

from __future__ import annotations

import math
from typing import Callable

from ..engines import numpy_engine
from ..plot.terminal_plot import Curve
from .parser import parse
from .session import Session


def _compiled(expr_text: str, session: Session, extra_vars: dict | None = None):
    """Return a python callable f(**kwargs) evaluating the expression numerically."""
    ns = numpy_engine.namespace(session)
    if extra_vars:
        ns.update(extra_vars)
    allowed = set(ns.keys()) | numpy_engine.ALLOWED_CALLABLES
    parsed = parse(expr_text, allowed)
    code = parsed.compile()

    def _call(**kwargs: float) -> float:
        local = dict(ns)
        local.update(kwargs)
        return float(eval(code, {"__builtins__": {}}, local))  # validated AST only

    return _call


def cartesian_curve(expr_text: str, var: str = "x", session: Session | None = None,
                    label: str | None = None) -> Curve:
    sess = session or Session()
    f = _compiled(expr_text, sess)
    holes: list[tuple[float, float]] = []
    try:
        import sympy as sp
        from .parser import parse
        from ..engines.sympy_engine import ALLOWED_CALLABLES, namespace as cas_ns, get_symbol
        ns = cas_ns(sess)
        parsed = parse(expr_text, ALLOWED_CALLABLES)
        for name in parsed.free_symbols:
            ns.setdefault(name, get_symbol(name))
        exact = eval(parsed.compile(), {"__builtins__": {}}, ns)
        num, den = sp.fraction(sp.together(exact))
        sym = ns.get(var, get_symbol(var))
        for root in sp.solve(den, sym):
            if getattr(root, "is_real", False):
                xv = float(root)
                try: holes.append((xv, float(f(**{var: xv + 1e-7}))))
                except Exception: pass
    except Exception:
        pass
    return Curve(kind="cartesian", func=lambda x: f(**{var: x}), label=label or f"y={expr_text}", holes=holes)


def parametric_curve(fx_text: str, fy_text: str, var: str = "t", session: Session | None = None,
                     label: str | None = None) -> Curve:
    sess = session or Session()
    fx = _compiled(fx_text, sess)
    fy = _compiled(fy_text, sess)
    return Curve(kind="parametric", func=lambda t: (fx(**{var: t}), fy(**{var: t})),
                 fx=lambda t: fx(**{var: t}), fy=lambda t: fy(**{var: t}),
                 label=label or f"({fx_text}, {fy_text})")


def polar_curve(r_text: str, var: str = "t", session: Session | None = None,
                label: str | None = None) -> Curve:
    sess = session or Session()
    f = _compiled(r_text, sess)
    return Curve(kind="polar", func=lambda t: f(**{var: t}), label=label or f"r={r_text}")


def implicit_curve(expr_text: str, session: Session | None = None, label: str | None = None) -> Curve:
    sess = session or Session()
    f = _compiled(expr_text, sess)
    return Curve(kind="implicit", func=lambda x, y: f(x=x, y=y), label=label or expr_text)


def sequence_curve(expr_text: str, var: str = "n", session: Session | None = None,
                   label: str | None = None) -> Curve:
    sess = session or Session()
    f = _compiled(expr_text, sess)
    return Curve(kind="sequence", func=lambda n: f(**{var: n}), label=label or f"u({var})={expr_text}")


def variation_table(expr_text: str, var: str, session: Session, a: float, b: float, steps: int = 9) -> str:
    """Sign table / sampled values + derivative sign (simple, honest)."""
    import sympy as sp  # lazy (only when requested)

    from ..engines.sympy_engine import ALLOWED_CALLABLES, namespace as cas_ns

    ns = cas_ns(session)
    parsed = parse(expr_text, ALLOWED_CALLABLES)
    from ..engines.sympy_engine import get_symbol as _gs
    for _n in parsed.free_symbols:
        if _n not in ns:
            ns[_n] = _gs(_n)
    expr = eval(parsed.compile(), {"__builtins__": {}}, ns)
    sym = ns.get(var)
    if sym is None:
        sym = sp.Symbol(var)
    deriv = sp.diff(expr, sym)
    f_num = _compiled(expr_text, session)
    xs = [a + (b - a) * i / (steps - 1) for i in range(steps)]
    lines = [f"Table of values for {expr_text} on [{a:g}, {b:g}] (var={var}):"]
    lines.append("  x      " + "".join(f"{x:>10g}" for x in xs))
    vals = []
    for x in xs:
        try:
            vals.append(f(**{var: x}))
        except Exception:
            vals.append(math.nan)
    lines.append("  f(x)   " + "".join(f"{v:>10.4g}" if math.isfinite(v) else f"{'—':>10}" for v in vals))
    try:
        dvals = [float(deriv.subs(sym, x).evalf()) for x in xs]
        lines.append("  f'(x)  " + "".join(f"{v:>10.4g}" if math.isfinite(v) else f"{'—':>10}" for v in dvals))
        signs = "".join("+" if v > 1e-9 else ("-" if v < -1e-9 else "0") for v in dvals)
        lines.append(f"  sign f': {signs}   (monotonicity read from derivative sign)")
    except Exception as exc:
        lines.append(f"  (derivative unavailable: {exc})")
    return "\n".join(lines)
