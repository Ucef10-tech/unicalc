"""Natural (ClassWiz-style) multi-line rendering of SymPy values.

Given a SymPy object, produce a small ASCII/Unicode block:

    1/2 + sqrt(2)     ──►     1      √2
                              ─ + ──
                              2

Matrices render as bracketed rows.  This is a *display* helper only: it
never affects evaluation, and falls back to ``str(value)`` for anything it
does not understand (honest degradation, no fake pretty-printing).

Supported: Rational (a/b), Add of terms with / and sqrt, sqrt/pow with
rational exponent, Matrix/MutableDenseMatrix, Integer, Float, Symbol,
Mul/Pow basics.  Everything else -> one-line string.
"""

from __future__ import annotations

from typing import Any


def _is_sp(v: Any) -> bool:
    try:
        import sympy as sp

        return isinstance(v, sp.Basic)
    except Exception:
        return False


class _Block:
    """A rectangle of text lines (all same width)."""

    def __init__(self, lines: list[str]) -> None:
        w = max((len(x) for x in lines), default=0)
        self.lines = [x.ljust(w) for x in lines]
        self.width = w
        self.height = len(self.lines)

    @classmethod
    def one(cls, text: str) -> "_Block":
        return cls([text])

    @classmethod
    def frac(cls, num: "_Block", den: "_Block") -> "_Block":
        w = max(num.width, den.width)
        bar = "─" * max(w, 1)
        def _center(b: _Block) -> list[str]:
            pad = (w - b.width) // 2
            return [" " * pad + line + " " * (w - b.width - pad) for line in b.lines]
        return cls(_center(num) + [bar] + _center(den))

    @classmethod
    def beside(cls, blocks: list["_Block"], gap: int = 1) -> "_Block":
        if not blocks:
            return cls.one("")
        h = max(b.height for b in blocks)
        lines: list[str] = []
        for i in range(h):
            parts = []
            for b in blocks:
                # vertical centering
                top = (h - b.height) // 2
                idx = i - top
                parts.append(b.lines[idx] if 0 <= idx < b.height else " " * b.width)
            lines.append((" " * gap).join(parts))
        return cls(lines)

    def text(self) -> str:
        return "\n".join(line.rstrip() for line in self.lines)


def _render(v: Any) -> _Block:
    import sympy as sp

    if isinstance(v, sp.Integer):
        return _Block.one(str(v))
    if isinstance(v, sp.Rational):
        if v.q == 1:
            return _Block.one(str(v.p))
        return _Block.frac(_Block.one(str(abs(v.p))), _Block.one(str(v.q))) if v.p >= 0 else _Block.one(f"-{abs(v.p)}/{v.q}")
    if isinstance(v, sp.Float):
        return _Block.one(f"{float(v):.10g}")
    if isinstance(v, sp.Symbol):
        return _Block.one(v.name)
    if isinstance(v, sp.Pow):
        base, exp = v.args
        # sqrt(x) is Pow(x, 1/2) in SymPy canonical form.
        if exp.is_Rational and exp.p == 1 and exp.q == 2:
            inner = _render(base)
            top = "‾" * inner.width
            return _Block(["√" + top] + [" " + line for line in inner.lines])
        b = _render(base)
        e = _render(exp)
        # exponent as superscript-ish small block placed top-right
        sup = _Block([line for line in e.lines])
        return _Block.beside([b, sup])
    if isinstance(v, sp.Mul):
        factors = list(v.args)
        # Rational coefficient -> stacked fraction: (p/q) * rest
        coeff = sp.Integer(1)
        rest = []
        for f in factors:
            if isinstance(f, sp.Rational) and not isinstance(f, sp.Integer):
                coeff = f
            else:
                rest.append(f)
        if isinstance(coeff, sp.Rational) and coeff.q != 1:
            num_blocks = [_render(coeff.p)] + [_render(r) for r in rest]
            num = _Block.beside(num_blocks, gap=0) if num_blocks else _Block.one("1")
            den = _render(coeff.q)
            return _Block.frac(num, den)
        blocks: list[_Block] = []
        for f in factors:
            blocks.append(_render(f))
        return _Block.beside(blocks, gap=0)
    if isinstance(v, sp.Add):
        terms = list(v.args)
        blocks = []
        for i, t in enumerate(terms):
            tb = _render(t)
            if i > 0:
                sign = "+" if not _is_negative(t) else "−"
                tb = _Block.beside([_Block.one(sign), tb], gap=0) if sign == "−" else _Block.beside([_Block.one("+"), tb], gap=0)
            blocks.append(tb)
        # Join horizontally would overflow; Add is usually read left-to-right
        # on one conceptual line.  Beside-join works when heights match.
        return _Block.beside(blocks, gap=1)
    if isinstance(v, (sp.Matrix, sp.MutableDenseMatrix, sp.ImmutableMatrix)):
        rows = []
        for r in range(v.rows):
            cells = [_render(v[r, c]) for c in range(v.cols)]
            rows.append(_Block.beside(cells, gap=2))
        if not rows:
            return _Block.one("[]")
        # stack rows vertically with brackets
        lines: list[str] = []
        for ri, rb in enumerate(rows):
            for li, line in enumerate(rb.lines):
                left = "⎡" if li == 0 and ri == 0 else ("⎢" if li == 0 else ("⎣" if li == rb.height - 1 and ri == len(rows) - 1 else "⎢"))
                right = "⎤" if li == 0 and ri == 0 else ("⎥" if li == 0 else ("⎦" if li == rb.height - 1 and ri == len(rows) - 1 else "⎥"))
                lines.append(f"{left} {line} {right}")
        return _Block(lines)
    # Fallback: plain string (never crash, never fake)
    return _Block.one(str(v))


def _is_negative(v: Any) -> bool:
    try:
        import sympy as sp

        if isinstance(v, sp.Mul):
            return any(f.is_number and f.is_negative for f in v.args)
        return bool(v.is_negative)
    except Exception:
        return False


def natural_display(value: Any) -> str:
    """Multi-line natural rendering, or '' when not applicable/worthwhile."""
    if not _is_sp(value):
        return ""
    try:
        import sympy as sp

        if isinstance(value, (sp.Integer, sp.Float, sp.Symbol)):
            return ""  # single-line already; no block needed
        if isinstance(value, sp.Rational) and value.q == 1:
            return ""
        # Work on the exact form: SymPy may have folded 1/2 into Float 0.5
        # inside an Add (e.g. 1/2 + sqrt(2) -> 0.5 + sqrt(2)); rationalize
        # pure-number coefficients back so fractions render stacked.
        exact = value
        try:
            exact = sp.nsimplify(value, rational=True)
        except Exception:
            exact = value
        block = _render(exact)
        txt = block.text()
        # Only return multi-line (or sqrt-containing) renderings; otherwise
        # the one-line form is clearer and we avoid noise.
        if "\n" not in txt and "√" not in txt and "─" not in txt:
            return ""
        return txt
    except Exception:
        return ""
