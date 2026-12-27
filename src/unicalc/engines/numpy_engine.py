"""NumPy / SciPy numeric engine — fast float evaluation.

Used for ``/mode num``, matrix workloads, root-finding, integration and
plotting data.  SciPy is imported lazily only when a ``scipy_*`` helper is
actually requested (``scipy_solve``, ``scipy_integrate`` …) or via slash
commands, keeping plain numeric mode light.
"""

from __future__ import annotations

from typing import Any

from ..core.parser import ParsedExpression
from ..core.session import Session
from ..core.timeout import run_with_timeout
from .base import EngineResult

ALLOWED_CALLABLES = {
    "sqrt", "exp", "log", "log10", "log2", "sin", "cos", "tan",
    "asin", "acos", "atan", "atan2", "sinh", "cosh", "tanh",
    "abs", "floor", "ceil", "round", "sign", "hypot",
    "array", "linspace", "arange", "zeros", "ones", "eye", "full",
    "dot", "matmul", "transpose", "inv", "det", "solve", "eig", "svd",
    "norm", "unorm", "mean", "sum", "min", "max", "prod", "cumsum",
    "Matrix", "diff", "integrate", "limit", "summation", "Product", "Sum",
    "pi", "e",
}


def namespace(session: Session) -> dict[str, Any]:
    import numpy as np  # lazy

    ns: dict[str, Any] = {
        "pi": float(np.pi), "e": float(np.e), "E": float(np.e), "tau": float(2 * np.pi),
        "oo": float("inf"), "inf": float("inf"), "nan": float("nan"),
        "sqrt": np.sqrt, "exp": np.exp, "log": np.log, "log10": np.log10,
        "log2": np.log2, "sin": np.sin, "cos": np.cos, "tan": np.tan,
        "asin": np.arcsin, "acos": np.arccos, "atan": np.arctan,
        "atan2": np.arctan2, "sinh": np.sinh, "cosh": np.cosh, "tanh": np.tanh,
        "abs": np.abs, "floor": np.floor, "ceil": np.ceil, "round": np.round,
        "sign": np.sign, "hypot": np.hypot,
        "array": np.array, "linspace": np.linspace, "arange": np.arange,
        "zeros": np.zeros, "ones": np.ones, "eye": np.eye, "full": np.full,
        "dot": np.dot, "matmul": np.matmul, "transpose": np.transpose,
        "inv": np.linalg.inv, "det": np.linalg.det, "solve": np.linalg.solve,
        "eig": np.linalg.eig, "svd": np.linalg.svd, "norm": np.linalg.norm,
        "unorm": np.linalg.norm,  # alias (parser also normalises unorm->norm)
        "Matrix": np.array,        # numeric Matrix = ndarray
        "mean": np.mean, "sum": np.sum, "min": np.min, "max": np.max,
        "prod": np.prod, "cumsum": np.cumsum,
        "True": True, "False": False,
    }
    ns.update(_numeric_calculus(session))
    # Degree mode: wrap trig to take degrees (calculator-style).
    if session.angle_mode == "deg":
        deg = np.deg2rad
        ns["sin"], ns["cos"], ns["tan"] = (
            lambda v: np.sin(deg(v)), lambda v: np.cos(deg(v)), lambda v: np.tan(deg(v)),
        )
    for name, value in session.variables.items():
        # SymPy objects stored by CAS mode are converted when possible.
        ns[name] = _to_numeric(value)
    for fname, (params, body) in session.functions.items():
        ns[fname] = _make_user_function(session, fname, params, body)
    return ns


def _to_numeric(value: Any) -> Any:
    try:
        import sympy as sp

        if isinstance(value, sp.Basic):
            if value.is_number:
                return complex(value.evalf()) if value.is_complex else float(value.evalf())
            return value  # leave symbolic (NumPy will raise a clear error)
    except Exception:
        pass
    return value


def _numeric_calculus(session: Session) -> dict[str, Any]:
    """Numeric fallbacks for diff/integrate/limit/summation/Product.

    They operate on callables (user functions).  Expression strings belong
    to the CAS engine; here they raise a clear pointer to /mode cas.
    """

    def _require_callable(fn, who: str):
        if not callable(fn):
            raise TypeError(
                f"{who}() in numeric mode needs a callable (user function), "
                f"got {type(fn).__name__}. Switch to /mode cas for symbolic {who}."
            )
        return fn

    def _summation(fn, k, a, b):
        _require_callable(fn, "summation")
        return sum(float(fn(i)) for i in range(int(a), int(b) + 1))

    def _product(fn, k, a, b):
        _require_callable(fn, "Product")
        out = 1.0
        for i in range(int(a), int(b) + 1):
            out *= float(fn(i))
        return out

    def _diff(fn, x):
        _require_callable(fn, "diff")
        h = 1e-6
        return (float(fn(float(x) + h)) - float(fn(float(x) - h))) / (2 * h)

    def _integrate(fn, x, a=None, b=None):
        _require_callable(fn, "integrate")
        if a is None or b is None:
            raise TypeError("integrate() in numeric mode needs bounds: integrate(f, x, a, b) or use /num integrate.")
        from scipy.integrate import quad  # lazy
        val, _err = quad(lambda v: float(fn(v)), float(a), float(b))
        return val

    def _limit(fn, x, a):
        _require_callable(fn, "limit")
        return float(fn(float(a) + 1e-7))

    return {"summation": _summation, "Sum": _summation, "Product": _product,
            "diff": _diff, "integrate": _integrate, "limit": _limit}


def _make_user_function(session: Session, name: str, params: list[str], body: str):
    from ..core.parser import parse

    def _fn(*args: Any):
        if len(args) != len(params):
            raise TypeError(f"{name}() takes {len(params)} argument(s), got {len(args)}")
        local = namespace(session)
        for p, a in zip(params, args):
            local[p] = a
        parsed = parse(body, set(local.keys()) | ALLOWED_CALLABLES)
        return eval(parsed.compile(), {"__builtins__": {}}, local)

    _fn.__name__ = name
    return _fn


def _format(value: Any) -> EngineResult:
    import numpy as np

    res = EngineResult(engine="num")
    res.value = value
    if isinstance(value, np.ndarray):
        res.display = np.array2string(value, precision=10, suppress_small=False, max_line_width=100)
        res.float_value = res.display
    elif isinstance(value, (tuple, list)):
        res.display = str(value)
    elif isinstance(value, complex):
        res.display = f"{value.real:.12g} + {value.imag:.12g}j" if value.imag >= 0 else f"{value.real:.12g} - {abs(value.imag):.12g}j"
        res.float_value = res.display
    elif isinstance(value, float):
        res.display = f"{value:.12g}"
        res.float_value = res.display
    else:
        res.display = str(value)
        res.float_value = res.display if isinstance(value, (int, float)) else ""
    return res


def evaluate(parsed: ParsedExpression, session: Session, timeout: float | None = None) -> EngineResult:
    ns = namespace(session)
    code = parsed.compile()

    def _run() -> Any:
        return eval(code, {"__builtins__": {}}, ns)

    try:
        if parsed.function_def:
            fname, params, body = parsed.function_def
            session.set_function(fname, params, body)
            return EngineResult(engine="num", display=f"{fname}({', '.join(params)}) = {body}",
                                notes=[f"Function '{fname}' stored for this session."])
        value = run_with_timeout(_run, timeout or session.timeout) if timeout != 0 else _run()
        if parsed.assignment_target:
            session.set_var(parsed.assignment_target, value)
            res = _format(value)
            res.notes.append(f"{parsed.assignment_target} := {res.display}")
            res.notes.extend(getattr(parsed, "warnings", []))
            return res
        res = _format(value)
        res.notes.extend(getattr(parsed, "warnings", []))
        return res
    except Exception as exc:
        return EngineResult.failure("num", f"{type(exc).__name__}: {exc}")


# --- SciPy helpers (lazy import) -------------------------------------------

def scipy_root(expr_text: str, var: str, guess: float, session: Session) -> EngineResult:
    """Find a numeric root of f(var)=0 near `guess` (Brent / fsolve fallback)."""
    from ..core.parser import parse

    def _run():
        from scipy.optimize import brentq, fsolve  # lazy

        ns = namespace(session)
        parsed = parse(expr_text, ALLOWED_CALLABLES | set(ns.keys()))
        code = parsed.compile()

        def f(v: float) -> float:
            local = dict(ns)
            local[var] = v
            return float(eval(code, {"__builtins__": {}}, local))

        try:
            return brentq(f, guess - 1.0, guess + 1.0, xtol=1e-12)
        except Exception:
            sol, _, ier, _ = fsolve(f, guess, full_output=True)
            if ier != 1:
                raise RuntimeError(f"fsolve did not converge near {guess}")
            return float(sol[0])

    try:
        value = run_with_timeout(_run, session.timeout)
        res = _format(value)
        res.notes.append(f"root near {guess} (SciPy)")
        return res
    except Exception as exc:
        return EngineResult.failure("num", f"scipy root failed: {type(exc).__name__}: {exc}")


def scipy_integrate(expr_text: str, var: str, a: float, b: float, session: Session) -> EngineResult:
    from ..core.parser import parse

    def _run():
        from scipy.integrate import quad  # lazy

        ns = namespace(session)
        parsed = parse(expr_text, ALLOWED_CALLABLES | set(ns.keys()))
        code = parsed.compile()

        def f(v: float) -> float:
            local = dict(ns)
            local[var] = v
            return float(eval(code, {"__builtins__": {}}, local))

        val, err = quad(f, a, b, limit=200)
        return val, err

    try:
        val, err = run_with_timeout(_run, session.timeout)
        res = _format(val)
        res.notes.append(f"∫_{a}..{b} {expr_text} d{var} ≈ {val:.12g} (SciPy quad, est. error {err:.2e})")
        return res
    except Exception as exc:
        return EngineResult.failure("num", f"scipy integrate failed: {type(exc).__name__}: {exc}")
