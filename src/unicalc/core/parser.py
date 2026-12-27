"""Unified expression parser with a strict AST whitelist sandbox.

Design decisions
----------------
* Input text is first normalised: Unicode maths glyphs (π, √, ∫, Σ, ∞,
  ≤, ≥, ≠, ×, ÷, ·, −, superscript digits, θ…) are mapped to the ASCII
  names SymPy understands (``pi``, ``sqrt``, ``oo``, ``<=`` …).
* The normalised text is parsed with :mod:`ast` and validated against a
  whitelist of node types / names.  Anything else (attribute access,
  subscripts on arbitrary objects, dunder names, imports, lambdas,
  comprehensions, calls to non-whitelisted functions, …) is rejected with
  :class:`UnsafeExpressionError`.  There is **no raw ``eval`` of user text**:
  the validated AST is compiled once and evaluated against an explicit
  namespace (SymPy functions + NumPy functions + user variables).
* Assignments (``x = 2``, ``f(x) = x^2``) are recognised syntactically and
  stored in the session state instead of being executed as statements.
* ``^`` is accepted as exponentiation (calculator convention) when it does
  not start a ``**`` — the common NumWorks/TI habit.

The parser is deliberately engine-agnostic: it produces a compiled code
object plus the set of free symbols, and each engine supplies its own
namespace dict.
"""

from __future__ import annotations

import ast
import re
import types
import unicodedata
from dataclasses import dataclass, field

from .exceptions import ParseError, UnsafeExpressionError

# ---------------------------------------------------------------------------
# Unicode normalisation
# ---------------------------------------------------------------------------

_GREEK = {
    "π": "pi", "θ": "theta", "α": "alpha", "β": "beta", "γ": "gamma",
    "δ": "delta", "ε": "epsilon", "λ": "lam", "μ": "mu", "ν": "nu",
    "ξ": "xi", "ρ": "rho", "σ": "sigma", "τ": "tau", "φ": "phi",
    "ω": "omega", "Γ": "Gamma", "Δ": "Delta", "Θ": "Theta",
    "Λ": "Lam", "Σ": "Sum", "Φ": "Phi", "Ω": "Omega",
}
_SYMBOLS = {
    "√": "sqrt", "∞": "oo", "≤": "<=", "≥": ">=", "≠": "!=",
    "×": "*", "·": "*", "÷": "/", "−": "-", "–": "-",
    "∫": "Integral", "∑": "Sum", "∏": "Product",
    # Arrows are calculator *notation* (f: x -> x^2), not operators: they
    # must never leak into the evaluated expression as a "->" prefix/token.
    # Map them to a space (see also _ARROW_RE below for ASCII "->").
    "→": " ", "↦": " ", "⋅": "*",
}
_SUPERSCRIPTS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻", "0123456789-")
# ASCII arrow notation typed/pasted by users ("f(x) -> x^2", "x -> 2").
_ARROW_RE = re.compile(r"\s*(?:->|=>)\s*")
# Word-boundary aliases normalised before AST parsing (v0.1.3).
#   lambda -> lam   : `lambda` is a Python keyword (sandbox rejects it);
#                     `lam` is the safe symbol name for λ.
#   unorm  -> norm  : common typo/variant seen in palette concatenations.
#   oosolve-> solve : concatenation artefact ("oo"+"solve"); corrected with
#                     a warning instead of a cryptic NameError.
_ALIASES: dict[str, str] = {
    "lambda": "lam",
    "unorm": "norm",
    "oosolve": "solve",
}
_ALIAS_RE = re.compile(r"\b(" + "|".join(_ALIASES) + r")\b")


def normalize(text: str) -> str:
    """Map calculator/Unicode maths notation to plain Python/SymPy syntax."""
    s = text.strip()
    # Arrows are notation, not operators: drop them (never emit "->").
    s = _ARROW_RE.sub(" ", s)
    # superscript runs: x² -> x**2, x⁻¹ -> x**(-1)
    def _sup(m: re.Match[str]) -> str:
        digits = m.group(0).translate(_SUPERSCRIPTS)
        return f"**({digits})" if m.group(0).startswith(("⁻", "-")) or len(digits) > 1 else f"**{digits}"

    s = re.sub(r"[⁰¹²³⁴⁵⁶⁷⁸⁹⁻]+", _sup, s)
    out: list[str] = []
    for ch in s:
        if ch in _GREEK:
            out.append(_GREEK[ch])
        elif ch in _SYMBOLS:
            out.append(_SYMBOLS[ch])
        else:
            out.append(ch)
    s = "".join(out)
    # Word aliases (lambda->lam, unorm->norm, oosolve->solve)
    s = _ALIAS_RE.sub(lambda m: _ALIASES[m.group(1)], s)
    # caret exponentiation: 2^3 -> 2**3 (but keep ** intact)
    s = s.replace("**", "\x00").replace("^", "**").replace("\x00", "**")
    # Calculator-style implicit multiplication.  Insert only at lexical
    # boundaries; an identifier followed by '(' is deliberately untouched
    # because it may be a user-defined function call.
    s = re.sub(r"(\d|\))(?=\s*\()", r"\1*", s)
    s = re.sub(r"\d(?=\s*[A-Za-z_])", lambda m: m.group(0) + "*", s)
    # Absolute-value bars: |expr| -> abs(expr), for the common balanced form.
    if s.count("|") == 2:
        a, b = s.split("|", 1)
        inner, tail = b.split("|", 1)
        s = a + "abs(" + inner + ")" + tail
    return s.strip()


# ---------------------------------------------------------------------------
# Sandbox validation
# ---------------------------------------------------------------------------

_ALLOWED_NODES = (
    ast.Expression, ast.BinOp, ast.UnaryOp, ast.Call, ast.Name, ast.Load,
    ast.Constant, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv,
    ast.Mod, ast.Pow, ast.USub, ast.UAdd, ast.BoolOp, ast.And, ast.Or,
    ast.Not, ast.Compare, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.Eq,
    ast.NotEq, ast.IfExp, ast.Tuple, ast.List, ast.Subscript, ast.Slice,
    ast.keyword,
)
_FORBIDDEN_NAMES = {
    "__import__", "eval", "exec", "open", "compile", "input", "globals",
    "locals", "vars", "getattr", "setattr", "delattr", "breakpoint",
    "help", "exit", "quit", "memoryview", "object", "type", "isinstance",
}


def validate(tree: ast.AST, allowed_callables: set[str]) -> None:
    """Walk the AST and reject anything outside the whitelist."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            if node.id.startswith("__") or node.id in _FORBIDDEN_NAMES:
                raise UnsafeExpressionError(f"Name '{node.id}' is not allowed.")
            continue
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name):
                if func.id not in allowed_callables:
                    raise UnsafeExpressionError(
                        f"Call to '{func.id}()' is not allowed. "
                        f"Allowed functions: {', '.join(sorted(allowed_callables))}."
                    )
            elif isinstance(func, ast.Attribute):
                # e.g. Matrix(...).T handled by engines via explicit names;
                # attribute calls like x.append() are rejected.
                raise UnsafeExpressionError("Attribute calls are not allowed.")
            else:
                raise UnsafeExpressionError("Only plain function calls are allowed.")
            continue
        if isinstance(node, ast.Attribute):
            raise UnsafeExpressionError("Attribute access (a.b) is not allowed in expressions.")
        if isinstance(node, ast.Subscript):
            # Subscripts are allowed only on plain names (vectors/matrices/variables).
            if not isinstance(node.value, ast.Name):
                raise UnsafeExpressionError("Subscript target must be a plain variable name.")
            continue
        if not isinstance(node, _ALLOWED_NODES):
            raise UnsafeExpressionError(
                f"Construct '{type(node).__name__}' is not allowed in expressions."
            )


@dataclass
class ParsedExpression:
    """Result of parsing one user line."""

    source: str                 # original user text
    normalized: str             # text after unicode normalisation
    code: ast.Expression        # validated AST (Expression node)
    assignment_target: str | None = None   # e.g. "x" in "x = 2"
    function_def: tuple[str, list[str], str] | None = None  # (name, params, body)
    free_symbols: set[str] = field(default_factory=set)
    warnings: list[str] = field(default_factory=list)  # alias corrections etc.

    def compile(self) -> types.CodeType:
        return compile(self.code, "<unicalc>", "eval")


def _free_names(tree: ast.AST) -> set[str]:
    return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}


_FUNCDEF_RE = re.compile(r"^\s*([A-Za-z_]\w*)\s*\(([^)]*)\)\s*=\s*(.+)$")
_ASSIGN_RE = re.compile(r"^\s*([A-Za-z_]\w*)\s*=(?!=)\s*(.+)$")


def parse(text: str, allowed_callables: set[str]) -> ParsedExpression:
    """Parse + validate ``text``. Raises ParseError / UnsafeExpressionError."""
    raw = text.strip()
    if not raw:
        raise ParseError("Empty expression.")
    if re.search(r"\boosolve\b", raw, re.IGNORECASE):
        raise ParseError("Token 'oosolve' is obsolete; use 'solve(expr, x)'.")
    if re.search(r"\bunorm\b", raw, re.IGNORECASE):
        raise ParseError("Token 'unorm' is obsolete; use 'norm(value)'.")
    if raw in {"oo", "∞"}:
        raise ParseError("'oo' is reserved for limits; use a finite value here.")
    warnings: list[str] = []
    # Real Python lambdas ("lambda x: ...") stay forbidden by the sandbox;
    # bare `lambda` as a *symbol name* is normalised to `lam` in normalize().
    if re.search(r"\blambda\b[^=]*:", raw):
        raise UnsafeExpressionError(
            "Python 'lambda x: ...' is not allowed in expressions. "
            "Use a named function instead: f(x) = ... (λ itself is 'lam')."
        )
    # Alias corrections worth telling the user about (oosolve was a real
    # concatenation artefact in v0.1.2 palette clicks).
    for alias, canonical in _ALIASES.items():
        if re.search(rf"\b{alias}\b", raw):
            warnings.append(f"'{alias}' interpreted as '{canonical}'.")
    function_def = None
    assignment_target = None
    # Detect assignment/function-def on the RAW text first (so `x^2` in a
    # body is normalised afterwards and `=` is never confused with `==`).
    m = _FUNCDEF_RE.match(raw)
    if m and not raw.startswith(("if", "for")):
        name, params_raw, body = m.group(1), m.group(2), m.group(3)
        params = [p.strip() for p in params_raw.split(",") if p.strip()]
        if all(re.fullmatch(r"[A-Za-z_]\w*", p) for p in params) and params:
            function_def = (name, params, body.strip())
            body_text = normalize(body.strip())
        else:
            body_text = normalize(raw)
    else:
        m2 = _ASSIGN_RE.match(raw)
        if m2:
            assignment_target, body_raw = m2.group(1), m2.group(2).strip()
            body_text = normalize(body_raw)
        else:
            body_text = normalize(raw)
    normalized = normalize(raw)

    try:
        tree = ast.parse(body_text, mode="eval")
    except SyntaxError as exc:
        raise ParseError(f"Syntax error near column {exc.offset}: {exc.msg}") from exc

    # Constants are not functions: pi()/E()/I()/oo() get a clear message
    # instead of "'pi' object is not callable".
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in ("pi", "E", "e", "I", "oo", "inf", "tau", "nan"):
                raise ParseError(
                    f"'{node.func.id}' is a constant, not a function — "
                    f"write '{node.func.id}' (without parentheses)."
                )
    validate(tree, allowed_callables)
    free = _free_names(tree)
    return ParsedExpression(
        source=raw, normalized=normalized, code=tree,
        assignment_target=assignment_target, function_def=function_def,
        free_symbols=free, warnings=warnings,
    )
