"""SymPy CAS engine — exact symbolic evaluation with lazy import.

The namespace is explicit: SymPy functions/constants plus user symbols.
Heavy operations (solve, integrate, limit, series) can be wrapped with
:func:`core.timeout.run_with_timeout` by the caller via ``timeout=``.
"""

from __future__ import annotations

from typing import Any

from ..core.exceptions import UnsafeExpressionError
from ..core.parser import ParsedExpression
from ..core.session import Session
from ..core.timeout import run_with_timeout
from .base import EngineResult

_SYMBOL_CACHE: dict[str, Any] = {}


def _sp():
    import sympy as sp  # lazy

    return sp


def get_symbol(name: str):
    sp = _sp()
    if name not in _SYMBOL_CACHE:
        _SYMBOL_CACHE[name] = sp.Symbol(name)
    return _SYMBOL_CACHE[name]


def namespace(session: Session) -> dict[str, Any]:
    """Build the evaluation namespace for one expression."""
    sp = _sp()
    ns: dict[str, Any] = {
        # constants
        "pi": sp.pi, "E": sp.E, "e": sp.E, "oo": sp.oo, "inf": sp.oo,
        "nan": sp.nan, "tau": 2 * sp.pi, "I": sp.I, "j": sp.I,
        "True": True, "False": False,
        # core functions
        "sqrt": sp.sqrt, "cbrt": lambda v: v ** sp.Rational(1, 3),
        "exp": sp.exp, "log": sp.log, "ln": sp.log,
        "log10": lambda v: sp.log(v, 10), "log2": lambda v: sp.log(v, 2),
        "abs": sp.Abs, "Abs": sp.Abs,
        "sin": sp.sin, "cos": sp.cos, "tan": sp.tan,
        "asin": sp.asin, "acos": sp.acos, "atan": sp.atan,
        "sinh": sp.sinh, "cosh": sp.cosh, "tanh": sp.tanh,
        "asinh": sp.asinh, "acosh": sp.acosh, "atanh": sp.atanh,
        "atan2": sp.atan2, "hypot": sp.sqrt,
        "factorial": sp.factorial, "gamma": sp.gamma,
        "floor": sp.floor, "ceil": sp.ceiling, "ceiling": sp.ceiling,
        "sign": sp.sign, "Rational": sp.Rational, "Symbol": sp.Symbol,
        # calculus / algebra entry points (also usable as functions)
        "diff": sp.diff, "integrate": sp.integrate, "limit": sp.limit,
        "solve": sp.solve, "factor": sp.factor, "expand": sp.expand,
        "simplify": sp.simplify, "together": sp.together,
        "apart": sp.apart, "series": sp.series, "summation": sp.summation,
        "Matrix": sp.Matrix, "eye": sp.eye, "zeros": sp.zeros, "ones": sp.ones,
        "array": sp.Matrix,  # compat: array(...) typed in CAS mode = Matrix
        "det": lambda m: m.det(), "tr": lambda m: m.trace(),
        "transpose": lambda m: m.T, "inv": lambda m: m.inv(),
        "norm": lambda v: sp.sqrt(sum(c ** 2 for c in v)) if hasattr(v, "__iter__") else sp.Abs(v),
        "unorm": lambda v: sp.sqrt(sum(c ** 2 for c in v)) if hasattr(v, "__iter__") else sp.Abs(v),
        "eigenvals": lambda m: m.eigenvals(), "eigenvects": lambda m: m.eigenvects(),
        "linsolve": sp.linsolve, "nsimplify": sp.nsimplify,
        "oo": sp.oo, "Integral": sp.Integral, "Sum": sp.Sum, "Product": sp.Product,
        "Derivative": sp.Derivative, "Piecewise": sp.Piecewise,
    }
    # user variables (already-evaluated SymPy objects win over fresh symbols)
    for name, value in session.variables.items():
        ns[name] = value
    # user-defined functions: compile to lambdas over SymPy symbols lazily
    for fname, (params, body) in session.functions.items():
        ns[fname] = _make_user_function(session, fname, params, body)
    return ns


def _make_user_function(session: Session, name: str, params: list[str], body: str):
    """Create a callable that evaluates `body` with params bound.

    Substitution-based (no eval of raw text beyond the validated parser):
    we parse the body with the same whitelist and eval the compiled AST
    against a namespace where params shadow session variables.
    """
    from ..core.parser import parse

    def _fn(*args: Any):
        sp = _sp()
        if len(args) != len(params):
            raise TypeError(f"{name}() takes {len(params)} argument(s), got {len(args)}")
        local = namespace(session)
        for p, a in zip(params, args):
            local[p] = a
        parsed = parse(body, set(local.keys()) | _EXTRA_CALLABLES)
        return eval(parsed.compile(), {"__builtins__": {}}, local)  # validated AST only

    _fn.__name__ = name
    return _fn


_EXTRA_CALLABLES = {
    "sqrt", "exp", "log", "ln", "log10", "log2", "abs", "Abs",
    "sin", "cos", "tan", "asin", "acos", "atan", "sinh", "cosh", "tanh",
    "asinh", "acosh", "atanh", "atan2", "factorial", "gamma", "floor",
    "ceil", "ceiling", "sign", "Rational", "diff", "integrate", "limit",
    "solve", "factor", "expand", "simplify", "together", "apart", "series",
    "summation", "Matrix", "eye", "zeros", "ones", "det", "tr",
    "transpose", "inv", "norm", "unorm", "eigenvals", "eigenvects", "linsolve", "nsimplify",
    "array",
}

ALLOWED_CALLABLES = _EXTRA_CALLABLES | {"cbrt", "hypot", "Integral", "Sum", "Product", "Derivative", "Piecewise", "Symbol"}


def _format_value(value: Any, precision: int = 10) -> EngineResult:
    sp = _sp()
    res = EngineResult(engine="cas")
    res.value = value
    # Conditions / booleans / tuples / lists / dicts (solve results)
    try:
        res.display = sp.sstr(value) if not isinstance(value, (list, tuple, dict)) else str(value)
    except Exception:
        res.display = str(value)
    # Natural multi-line rendering (ClassWiz-style), display-only.
    try:
        from ..core.natural import natural_display
        res.natural = natural_display(value)
    except Exception:
        res.natural = ""
    # LaTeX (copyable) when SymPy can produce it
    try:
        if isinstance(value, sp.Basic):
            res.latex = sp.latex(value)
    except Exception:
        res.latex = ""
    # Numeric approximation for symbolic scalars
    try:
        if isinstance(value, sp.Basic) and value.free_symbols is not None and not value.is_number is False:
            fv = value.evalf(precision)
            res.float_value = sp.sstr(fv)
            if res.float_value == res.display:
                res.float_value = ""
        elif isinstance(value, (list, tuple)):
            res.float_value = str(value)
    except Exception:
        res.float_value = ""
    return res


def evaluate(parsed: ParsedExpression, session: Session, timeout: float | None = None) -> EngineResult:
    """Evaluate a parsed expression in the CAS. Assignments/functions are stored."""
    sp = _sp()
    ns = namespace(session)
    # Any free name that is neither a constant/function nor a session
    # variable becomes a fresh Symbol (calculator-style: `x^2+1` just works).
    for _name in parsed.free_symbols:
        if _name not in ns and _name not in session.functions:
            ns[_name] = get_symbol(_name)
    code = parsed.compile()

    def _run() -> Any:
        return eval(code, {"__builtins__": {}}, ns)  # validated AST only

    try:
        if parsed.function_def:
            fname, params, body = parsed.function_def
            session.set_function(fname, params, body)
            return EngineResult(
                engine="cas", value=None,
                display=f"{fname}({', '.join(params)}) = {body}",
                notes=[f"Function '{fname}' stored for this session."],
            )
        value = run_with_timeout(_run, timeout or session.timeout) if timeout != 0 else _run()
        if parsed.assignment_target:
            session.set_var(parsed.assignment_target, value)
            res = _format_value(value, getattr(session, "precision", 10))
            res.notes.append(f"{parsed.assignment_target} := {res.display}")
            res.notes.extend(getattr(parsed, "warnings", []))
            return res
        res = _format_value(value, getattr(session, "precision", 10))
        res.notes.extend(getattr(parsed, "warnings", []))
        return res
    except UnsafeExpressionError:
        raise
    except Exception as exc:  # surfaced as structured result, never a traceback leak
        return EngineResult.failure("cas", f"{type(exc).__name__}: {exc}")


# --- Higher-level CAS operations (used by slash commands) ------------------

def _symbol_for(session: Session, name: str):
    if name in session.variables:
        return session.variables[name]
    return get_symbol(name)


def differentiate(expr_text: str, var: str, session: Session, order: int = 1, timeout: float | None = None) -> EngineResult:
    sp = _sp()
    from ..core.parser import parse

    def _run():
        ns = namespace(session)
        parsed = parse(expr_text, ALLOWED_CALLABLES)
        for _n in parsed.free_symbols:
            if _n not in ns:
                ns[_n] = get_symbol(_n)
        expr = eval(parsed.compile(), {"__builtins__": {}}, ns)
        sym = _symbol_for(session, var)
        return sp.diff(expr, sym, order)

    try:
        value = run_with_timeout(_run, timeout or session.timeout)
        return _format_value(value, getattr(session, "precision", 10))
    except Exception as exc:
        return EngineResult.failure("cas", f"diff failed: {type(exc).__name__}: {exc}")


def integrate(expr_text: str, var: str, session: Session,
              bounds: tuple[Any, Any] | None = None, timeout: float | None = None) -> EngineResult:
    sp = _sp()
    from ..core.parser import parse

    def _run():
        ns = namespace(session)
        parsed = parse(expr_text, ALLOWED_CALLABLES)
        for _n in parsed.free_symbols:
            if _n not in ns:
                ns[_n] = get_symbol(_n)
        expr = eval(parsed.compile(), {"__builtins__": {}}, ns)
        sym = _symbol_for(session, var)
        if bounds is None:
            return sp.integrate(expr, sym)
        return sp.integrate(expr, (sym, bounds[0], bounds[1]))

    try:
        value = run_with_timeout(_run, timeout or session.timeout)
        return _format_value(value, getattr(session, "precision", 10))
    except Exception as exc:
        return EngineResult.failure("cas", f"integrate failed: {type(exc).__name__}: {exc}")


def limit(expr_text: str, var: str, point: Any, session: Session, timeout: float | None = None) -> EngineResult:
    sp = _sp()
    from ..core.parser import parse

    def _run():
        ns = namespace(session)
        parsed = parse(expr_text, ALLOWED_CALLABLES)
        for _n in parsed.free_symbols:
            if _n not in ns:
                ns[_n] = get_symbol(_n)
        expr = eval(parsed.compile(), {"__builtins__": {}}, ns)
        sym = _symbol_for(session, var)
        return sp.limit(expr, sym, point)

    try:
        value = run_with_timeout(_run, timeout or session.timeout)
        return _format_value(value, getattr(session, "precision", 10))
    except Exception as exc:
        return EngineResult.failure("cas", f"limit failed: {type(exc).__name__}: {exc}")


def solve_expr(expr_text: str, var: str, session: Session, timeout: float | None = None) -> EngineResult:
    sp = _sp()
    from ..core.parser import parse

    def _run():
        ns = namespace(session)
        parsed = parse(expr_text, ALLOWED_CALLABLES)
        for _n in parsed.free_symbols:
            if _n not in ns:
                ns[_n] = get_symbol(_n)
        expr = eval(parsed.compile(), {"__builtins__": {}}, ns)
        sym = _symbol_for(session, var)
        return sp.solve(sp.Eq(expr, 0), sym, dict=False)

    try:
        value = run_with_timeout(_run, timeout or session.timeout)
        res = _format_value(value, getattr(session, "precision", 10))
        res.display = ", ".join(_sp().sstr(v) for v in value) if isinstance(value, (list, tuple)) else res.display
        return res
    except Exception as exc:
        return EngineResult.failure("cas", f"solve failed: {type(exc).__name__}: {exc}")
