"""Clickable symbol palette specification (single source of truth).

Each entry: ``(label, insert_text, cursor_offset)`` where ``cursor_offset``
is how many characters from the *end* of the inserted text the caret should
sit (0 = after the text).  E.g. ``sqrt(`` with offset 1 puts the caret
between ``(`` and ``)`` once the closing paren is inserted as part of the
template ``sqrt()``.

Tabs mirror calculator menus:
    Analyse   — calculus: derivative, integral, limit, sum, product…
    Algèbre   — algebra: sqrt, powers, factor, solve, matrix…
    Géométrie — geometry/graph helpers: vectors, norms, angles…
    Grecs/Logique — Greek letters, relations, logic…
    Clavier   — NumWorks/TI-style quick keys (digits stay on keyboard)

The TUI renders these as clickable buttons (Textual Button widgets);
mouse clicks insert text at the caret without leaving the input line.
Keyboard equivalents are documented in README and work everywhere.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SymbolEntry:
    label: str        # shown on the button
    insert: str       # text inserted at caret
    caret_back: int = 0   # chars to move caret left after insertion


# Each tab: list of rows; each row is a list of entries (rendered as a row of buttons).
# v0.1.3: templates carry meaningful prefixes (diff(expr, x)…) so repeated
# clicks build *complete* calls; the TUI adds a smart separator between
# insertions (see tui/app.py:_smart_separator).  The old "→" button that
# inserted a literal "->" (the v0.1.2 pollution bug) is gone.
PALETTE_TABS: dict[str, list[list[SymbolEntry]]] = {
    "Analyse": [
        [SymbolEntry("d/dx", "diff(expr, x)", 3), SymbolEntry("∫", "integrate(expr, x)", 3),
         SymbolEntry("∫ₐᵇ", "integrate(expr, x, 0, 1)", 9), SymbolEntry("lim", "limit(expr, x, 0)", 5)],
        [SymbolEntry("Σ", "summation(expr, k, 0, 10)", 12), SymbolEntry("Π", "Product(expr, k, 0, 10)", 12),
         SymbolEntry("√", "sqrt()", 1), SymbolEntry("xⁿ", "**", 0)],
        [SymbolEntry("eˣ", "exp()", 1), SymbolEntry("ln", "ln()", 1),
         SymbolEntry("log₁₀", "log10()", 1), SymbolEntry("∞", "oo", 0)],
    ],
    "Algèbre": [
        [SymbolEntry("solve", "solve(expr, x)", 3), SymbolEntry("factor", "factor()", 1),
         SymbolEntry("expand", "expand()", 1), SymbolEntry("simplify", "simplify()", 1)],
        [SymbolEntry("Matrix", "Matrix([[]])", 3), SymbolEntry("det", "det()", 1),
         SymbolEntry("inv", "inv()", 1), SymbolEntry("ᵀ transpose", "transpose()", 1)],
        [SymbolEntry("π", "pi", 0), SymbolEntry("e", "E", 0),
         SymbolEntry("i", "I", 0), SymbolEntry("√2", "sqrt(2)", 0)],
    ],
    "Géométrie": [
        [SymbolEntry("x→", "x", 0), SymbolEntry("⃗u", "u", 0),
         SymbolEntry("‖u‖ norm", "norm()", 1), SymbolEntry("θ", "theta", 0)],
        [SymbolEntry("sin", "sin()", 1), SymbolEntry("cos", "cos()", 1),
         SymbolEntry("tan", "tan()", 1), SymbolEntry("atan2", "atan2(,)", 2)],
        [SymbolEntry("plot y=", "plot ", 0), SymbolEntry("polar r=", "polar ", 0),
         SymbolEntry("param", "param ", 0), SymbolEntry("implicit", "implicit ", 0)],
    ],
    "Grecs/Logique": [
        [SymbolEntry("α", "alpha", 0), SymbolEntry("β", "beta", 0),
         SymbolEntry("γ", "gamma", 0), SymbolEntry("λ", "lambda", 0)],
        [SymbolEntry("Δ", "Delta", 0), SymbolEntry("Ω", "Omega", 0),
         SymbolEntry("≤", "<=", 0), SymbolEntry("≥", ">=", 0)],
        [SymbolEntry("≠", "!=", 0), SymbolEntry("∧ and", " and ", 0),
         SymbolEntry("∨ or", " or ", 0), SymbolEntry("¬ not", "not ", 0)],
    ],
    "Clavier TI/NumWorks": [
        [SymbolEntry("Ans", "Ans", 0), SymbolEntry("x,T,θ,n", "x", 0),
         SymbolEntry("sto→", " = ", 0), SymbolEntry("2nd", "", 0)],
        [SymbolEntry("sin⁻¹", "asin()", 1), SymbolEntry("cos⁻¹", "acos()", 1),
         SymbolEntry("tan⁻¹", "atan()", 1), SymbolEntry("π", "pi", 0)],
        [SymbolEntry("⌫ efface", "", 0), SymbolEntry("(", "(", 0),
         SymbolEntry(")", ")", 0), SymbolEntry(",", ",", 0)],
    ],
}

# Keyboard shortcuts that mirror the palette (handled by the TUI/CLI):
KEYBOARD_SHORTCUTS: dict[str, str] = {
    "ctrl+s": "sqrt() with caret inside",
    "ctrl+i": "integrate(expr, x) template, caret on 'expr'",
    "ctrl+d": "diff(expr, x) template, caret on 'expr'",
    "ctrl+l": "limit(expr, x, 0) template, caret on 'expr'",
    "ctrl+p": "pi",
    "alt+o": "oo (infinity)",
    "ctrl+shift+s": "summation template",
    "ctrl+enter": "evaluate line",
    "ctrl+q": "quit TUI",
    "f1..f5": "switch palette tab",
}
