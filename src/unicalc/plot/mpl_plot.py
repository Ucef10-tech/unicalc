"""Matplotlib HD rendering/export (lazy import, Agg-safe by default).

Modes:
* ``export_matplotlib(spec, path)`` — write PNG/SVG/PDF (headless-safe).
* ``show_matplotlib(spec)`` — open an interactive window when a display is
  available (Wayland/X11); falls back to a clear message otherwise.
* ``spec_to_json(spec)`` — portable JSON description (hybrid bridge to
  external geometry tools / web viewers); no geometry is faked.

Kitty/Sixel inline graphics are intentionally *not* reimplemented here:
terminals that support them render PNG bytes from ``export_matplotlib``
via their own mechanisms (e.g. ``kitten icat``).  The Braille preview is
the universal in-terminal fallback.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from .terminal_plot import Curve, PlotSpec, _linspace


def _sample_curve(curve: Curve, spec: PlotSpec) -> tuple[list[float], list[float]]:
    xs: list[float] = []
    ys: list[float] = []
    if curve.kind == "cartesian":
        for x in _linspace(spec.x_min, spec.x_max, 800):
            try:
                y = float(curve.func(x))
            except Exception:
                continue
            if math.isfinite(y):
                xs.append(x)
                ys.append(y)
    elif curve.kind == "parametric":
        assert curve.fx is not None and curve.fy is not None
        for t in _linspace(0.0, 2 * math.pi, 800):
            try:
                x, y = float(curve.fx(t)), float(curve.fy(t))
            except Exception:
                continue
            if math.isfinite(x) and math.isfinite(y):
                xs.append(x)
                ys.append(y)
    elif curve.kind == "polar":
        for t in _linspace(0.0, 2 * math.pi, 800):
            try:
                r = float(curve.func(t))
            except Exception:
                continue
            if math.isfinite(r):
                xs.append(r * math.cos(t))
                ys.append(r * math.sin(t))
    elif curve.kind == "sequence":
        for n in range(61):
            try:
                y = float(curve.func(float(n)))
            except Exception:
                continue
            if math.isfinite(y):
                xs.append(float(n))
                ys.append(y)
    elif curve.kind == "implicit":
        # Contour via Matplotlib itself (no sampling needed here).
        pass
    return xs, ys


def export_matplotlib(spec: PlotSpec, path: str | Path) -> Path:
    """Export `spec` to PNG/SVG/PDF (format from suffix). Returns the path."""
    import matplotlib  # lazy

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt  # lazy

    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(10, 6))
    for idx, curve in enumerate(spec.curves, start=1):
        if not curve.visible:
            continue
        label = f"{idx}. {curve.label or curve.kind}"
        color = curve.color or None
        if curve.kind == "implicit":
            import numpy as np

            xs = np.linspace(spec.x_min, spec.x_max, 400)
            ys = np.linspace(spec.y_min, spec.y_max, 400)
            X, Y = np.meshgrid(xs, ys)
            Z = np.empty_like(X)
            for i in range(X.shape[0]):
                for j in range(X.shape[1]):
                    try:
                        Z[i, j] = float(curve.func(float(X[i, j]), float(Y[i, j])))
                    except Exception:
                        Z[i, j] = np.nan
            ax.contour(X, Y, Z, levels=[0], colors=[color or "tab:blue"])
        elif curve.kind == "sequence":
            xs, ys = _sample_curve(curve, spec)
            ax.plot(xs, ys, "o-", label=label, color=color)
        else:
            xs, ys = _sample_curve(curve, spec)
            ax.plot(xs, ys, label=label, color=color)
        if curve.holes:
            hx, hy = zip(*curve.holes)
            ax.scatter(hx, hy, facecolors="white", edgecolors=color or "tab:blue",
                       zorder=5, label=f"{idx}. removable discontinuity")
    ax.set_xlim(spec.x_min, spec.x_max)
    ax.set_ylim(spec.y_min, spec.y_max)
    ax.axhline(0, color="black", linewidth=0.8)
    ax.axvline(0, color="black", linewidth=0.8)
    ax.grid(True, alpha=0.3)
    ax.set_aspect("equal", adjustable="box")
    if spec.title:
        ax.set_title(spec.title)
    if spec.curves:
        ax.legend()
    fig.tight_layout()
    fig.savefig(out)
    plt.close(fig)
    return out


def show_matplotlib(spec: PlotSpec) -> str:
    """Open an interactive window if possible; return a status message."""
    import matplotlib  # lazy

    backend = matplotlib.get_backend().lower()
    if backend == "agg":
        return ("No GUI backend available (Agg/headless). "
                "Export instead: /export plot.png  — or run under Wayland/X11 for a window.")
    import matplotlib.pyplot as plt

    for curve in spec.curves:
        if curve.kind == "implicit":
            return "Interactive window not supported for implicit curves; use /export."
        xs, ys = _sample_curve(curve, spec)
        plt.plot(xs, ys, label=curve.label or curve.kind)
    plt.xlim(spec.x_min, spec.x_max)
    plt.ylim(spec.y_min, spec.y_max)
    plt.axhline(0, color="black", linewidth=0.8)
    plt.axvline(0, color="black", linewidth=0.8)
    plt.grid(True, alpha=0.3)
    if spec.title:
        plt.title(spec.title)
    if spec.curves:
        plt.legend()
    plt.show()
    return "Interactive Matplotlib window shown."


def spec_to_json(spec: PlotSpec) -> str:
    """Portable JSON snapshot (hybrid bridge; curves are sampled points)."""
    data: dict = {
        "x_min": spec.x_min, "x_max": spec.x_max,
        "y_min": spec.y_min, "y_max": spec.y_max,
        "title": spec.title,
        "curves": [],
    }
    for curve in spec.curves:
        xs, ys = _sample_curve(curve, spec)
        data["curves"].append({
            "kind": curve.kind, "label": curve.label,
            "points": [[round(x, 6), round(y, 6)] for x, y in zip(xs, ys)],
        })
    return json.dumps(data, indent=2, ensure_ascii=False)
