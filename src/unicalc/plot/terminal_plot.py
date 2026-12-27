"""Instant terminal preview using Unicode Braille (2×4 dots per cell).

A Braille cell encodes a 2-wide × 4-tall dot matrix, so a ``W×H`` character
grid gives ``2W × 4H`` effective pixels — smooth enough for a live preview,
zoom/pan feedback and slider scrubbing, with zero external dependencies.
HD rendering (Matplotlib, axes, export) lives in :mod:`.mpl_plot`.

Curve kinds supported
---------------------
* ``cartesian``  y = f(x)
* ``parametric`` x = fx(t), y = fy(t)
* ``polar``      r = f(θ)
* ``implicit``   f(x, y) = 0  (marching-squares-lite: sign-change scan)
* ``sequence``   u(n) points (n integer), drawn as markers/segments
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable

# Braille dot bit masks per (dx, dy) within a cell, dy=0 is top row.
_BRAILLE_BITS = {
    (0, 0): 0x01, (0, 1): 0x02, (0, 2): 0x04, (0, 3): 0x40,
    (1, 0): 0x08, (1, 1): 0x10, (1, 2): 0x20, (1, 3): 0x80,
}


@dataclass
class Curve:
    kind: str                                   # cartesian|parametric|polar|implicit|sequence
    func: Callable[..., float]                  # f(x) / f(t)->(x,y) helpers pre-bound
    label: str = ""
    fx: Callable[[float], float] | None = None  # parametric x(t)
    fy: Callable[[float], float] | None = None  # parametric y(t)
    color: str = ""                             # hex color for HD export (Desmos-style layers)
    visible: bool = True                        # hidden layers stay in the scene
    source: str = ""                            # original expression text (for scene.json)
    holes: list[tuple[float, float]] = field(default_factory=list)  # removable discontinuities


@dataclass
class PlotSpec:
    x_min: float = -10.0
    x_max: float = 10.0
    y_min: float = -10.0
    y_max: float = 10.0
    width: int = 96        # characters
    height: int = 24       # characters
    title: str = ""
    show_axes: bool = True
    # Approximate physical width/height ratio of one terminal character.
    # This keeps circles and slopes visually faithful in Braille output.
    cell_aspect: float = 0.5
    curves: list[Curve] = field(default_factory=list)

    def zoom(self, factor: float) -> "PlotSpec":
        cx, cy = (self.x_min + self.x_max) / 2, (self.y_min + self.y_max) / 2
        hw = (self.x_max - self.x_min) / 2 * factor
        hh = (self.y_max - self.y_min) / 2 * factor
        return PlotSpec(cx - hw, cx + hw, cy - hh, cy + hh,
                        self.width, self.height, self.title, self.show_axes,
                        self.cell_aspect, self.curves)

    def pan(self, dx_frac: float, dy_frac: float) -> "PlotSpec":
        dx = dx_frac * (self.x_max - self.x_min)
        dy = dy_frac * (self.y_max - self.y_min)
        return PlotSpec(self.x_min + dx, self.x_max + dx, self.y_min + dy, self.y_max + dy,
                        self.width, self.height, self.title, self.show_axes,
                        self.cell_aspect, self.curves)


class _Canvas:
    def __init__(self, spec: PlotSpec) -> None:
        self.spec = spec
        self.pw = spec.width * 2          # pixel width
        self.ph = spec.height * 4         # pixel height
        self.grid: list[list[int]] = [[0] * spec.width for _ in range(spec.height)]

    def _plot_pixel(self, px: int, py: int) -> None:
        if 0 <= px < self.pw and 0 <= py < self.ph:
            cx, cy = px // 2, py // 4
            self.grid[cy][cx] |= _BRAILLE_BITS[(px % 2, py % 4)]

    def plot_point(self, x: float, y: float) -> None:
        s = self.spec
        if not (math.isfinite(x) and math.isfinite(y)):
            return
        # Fit both ranges to one mathematical scale. Horizontal dot pixels
        # are compressed by the terminal cell aspect, so a circle remains a
        # circle instead of becoming an ellipse.
        xr = max(abs(s.x_max - s.x_min), 1e-12)
        yr = max(abs(s.y_max - s.y_min), 1e-12)
        aspect = max(float(s.cell_aspect), 0.1)
        scale = min((self.pw * aspect - 1) / xr, (self.ph - 1) / yr)
        cx = (s.x_min + s.x_max) / 2
        cy = (s.y_min + s.y_max) / 2
        px = int(self.pw / 2 + (x - cx) * scale / aspect)
        py_top = int(self.ph / 2 - (y - cy) * scale)
        self._plot_pixel(px, py_top)

    def plot_segment(self, x1: float, y1: float, x2: float, y2: float) -> None:
        # Dense enough sampling avoids gaps on steep slopes (bounded cost).
        steps = 64
        for i in range(steps + 1):
            t = i / steps
            self.plot_point(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t)

    def render(self) -> str:
        s = self.spec
        lines: list[str] = []
        if s.title:
            lines.append(s.title)
        # Keep the compact interval summary for scripts, while adding the
        # rulc-like edge labels that remain readable inside a bordered TUI.
        lines.append(f"y = {s.y_max:g}   │   x ∈ [{s.x_min:g}, {s.x_max:g}]")
        x_axis_col = None
        y_axis_row = None
        if s.show_axes and s.x_min <= 0 <= s.x_max:
            x_axis_col = round((0 - s.x_min) / max(s.x_max - s.x_min, 1e-12) * (s.width - 1))
        if s.show_axes and s.y_min <= 0 <= s.y_max:
            y_axis_row = round((s.y_max - 0) / max(s.y_max - s.y_min, 1e-12) * (s.height - 1))
        for row_index, row in enumerate(self.grid):
            chars = [chr(0x2800 + bits) for bits in row]
            # Thin rulc-style glyphs are used only on empty cells, so a
            # curve's Braille point always remains more important than axes.
            if x_axis_col is not None and y_axis_row == row_index:
                if not s.curves:
                    chars = ["┄"] * len(chars)
                else:
                    chars = ["┄" if char == "\u2800" else char for char in chars]
                if chars[x_axis_col] == "┄":
                    chars[x_axis_col] = "┼"
            elif x_axis_col is not None and chars[x_axis_col] == "\u2800":
                chars[x_axis_col] = "┊"
            lines.append("".join(chars))
        lines.append(f"y = {s.y_min:g}   │   x = {s.x_min:g}                              x = {s.x_max:g}   x")
        if s.curves:
            legend = "  ".join(
                f"{'●' if c.visible else '○'} {c.label or c.kind}"
                for i, c in enumerate(s.curves)
            )
            lines.append(legend)
        return "\n".join(lines)


def _draw_axes(canvas: _Canvas) -> None:
    s = canvas.spec
    if s.x_min <= 0 <= s.x_max:
        for y in _linspace(s.y_min, s.y_max, canvas.ph):
            canvas.plot_point(0.0, y)
    if s.y_min <= 0 <= s.y_max:
        for x in _linspace(s.x_min, s.x_max, canvas.pw):
            canvas.plot_point(x, 0.0)


def _linspace(a: float, b: float, n: int) -> list[float]:
    if n <= 1:
        return [a]
    step = (b - a) / (n - 1)
    return [a + i * step for i in range(n)]


def _safe(fn: Callable[[float], float], v: float) -> float | None:
    try:
        r = float(fn(v))
    except Exception:
        return None
    return r if math.isfinite(r) else None


def render_terminal(spec: PlotSpec) -> str:
    """Render all curves of `spec` to a Braille string (instant preview)."""
    canvas = _Canvas(spec)
    if spec.show_axes:
        _draw_axes(canvas)
    s = spec
    for curve in spec.curves:
        if not curve.visible:
            continue
        if curve.kind == "cartesian":
            xs = _linspace(s.x_min, s.x_max, max(spec.width * 4, 200))
            prev: tuple[float, float] | None = None
            for x in xs:
                y = _safe(curve.func, x)
                if y is None or not (s.y_min - 5 * (s.y_max - s.y_min) <= y <= s.y_max + 5 * (s.y_max - s.y_min)):
                    prev = None
                    continue
                # A jump close to the visible height is an asymptote, not a
                # segment.  This dynamic threshold avoids tan(x)/1/x spikes.
                jump_limit = max(0.75 * abs(s.y_max - s.y_min), 1.0)
                if prev is not None and abs(y - prev[1]) <= jump_limit:
                    canvas.plot_segment(prev[0], prev[1], x, y)
                else:
                    canvas.plot_point(x, y)
                prev = (x, y)
        elif curve.kind == "parametric":
            assert curve.fx is not None and curve.fy is not None
            ts = _linspace(0.0, 2 * math.pi, 400)
            prev = None
            for t in ts:
                x, y = _safe(curve.fx, t), _safe(curve.fy, t)
                if x is None or y is None:
                    prev = None
                    continue
                if prev is not None:
                    canvas.plot_segment(prev[0], prev[1], x, y)
                else:
                    canvas.plot_point(x, y)
                prev = (x, y)
        elif curve.kind == "polar":
            ts = _linspace(0.0, 2 * math.pi, 400)
            prev = None
            for t in ts:
                r = _safe(curve.func, t)
                if r is None:
                    prev = None
                    continue
                x, y = r * math.cos(t), r * math.sin(t)
                if prev is not None:
                    canvas.plot_segment(prev[0], prev[1], x, y)
                else:
                    canvas.plot_point(x, y)
                prev = (x, y)
        elif curve.kind == "implicit":
            # f(x,y)=0: scan a grid, plot cells whose corners change sign.
            nx, ny = 120, 60
            xs = _linspace(s.x_min, s.x_max, nx)
            ys = _linspace(s.y_min, s.y_max, ny)
            vals: dict[tuple[int, int], float | None] = {}
            for j, y in enumerate(ys):
                for i, x in enumerate(xs):
                    try:
                        v = float(curve.func(x, y))
                        vals[(i, j)] = v if math.isfinite(v) else None
                    except Exception:
                        vals[(i, j)] = None
            for j in range(ny - 1):
                for i in range(nx - 1):
                    quad = [vals.get((i, j)), vals.get((i + 1, j)), vals.get((i, j + 1)), vals.get((i + 1, j + 1))]
                    if any(v is None for v in quad):
                        continue
                    signs = {(v > 0) for v in quad if v is not None}
                    if len(signs) == 2:
                        canvas.plot_point((xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2)
        elif curve.kind == "sequence":
            n_max = 60
            prev = None
            for n in range(n_max + 1):
                y = _safe(curve.func, float(n))
                if y is None:
                    prev = None
                    continue
                canvas.plot_point(float(n), y)
                if prev is not None:
                    canvas.plot_segment(prev[0], prev[1], float(n), y)
                prev = (float(n), y)
        else:
            raise ValueError(f"Unknown curve kind: {curve.kind!r}")
    return canvas.render()
