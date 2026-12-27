"""Desmos-style multi-curve scene: layers, parameters (sliders), analysis.

A :class:`Scene` owns an ordered list of layers (curves), a window, and the
session reference.  Curves are stored as *declarative specs* (kind +
expression text + variable) and rebuilt from the session on every render —
that is what makes sliders work: ``/set a 3`` updates the session variable
``a`` and every curve mentioning ``a`` re-evaluates with the new value.

Analysis helpers (roots / intersections / extrema) work on the *numeric*
callables built by :mod:`.curves`, scanning the current window.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from typing import Any

from ..plot.terminal_plot import Curve, PlotSpec
from .curves import cartesian_curve, implicit_curve, parametric_curve, polar_curve, sequence_curve
from .session import Session


@dataclass
class Layer:
    kind: str                      # cartesian|polar|parametric|implicit|sequence
    expr: str = ""                 # main expression text
    var: str = "x"
    fx_text: str = ""              # parametric only
    fy_text: str = ""
    label: str = ""
    color: str = ""
    visible: bool = True

    def build(self, session: Session) -> Curve:
        if self.kind == "cartesian":
            c = cartesian_curve(self.expr, self.var, session, label=self.label or f"y={self.expr}")
        elif self.kind == "polar":
            c = polar_curve(self.expr, self.var, session, label=self.label or f"r={self.expr}")
        elif self.kind == "parametric":
            c = parametric_curve(self.fx_text, self.fy_text, self.var, session,
                                 label=self.label or f"({self.fx_text}, {self.fy_text})")
        elif self.kind == "implicit":
            c = implicit_curve(self.expr, session, label=self.label or self.expr)
        elif self.kind == "sequence":
            c = sequence_curve(self.expr, self.var, session, label=self.label or f"u({self.var})={self.expr}")
        else:
            raise ValueError(f"Unknown layer kind: {self.kind!r}")
        c.color = self.color
        c.visible = self.visible
        c.source = self.expr or f"({self.fx_text}, {self.fy_text})"
        return c

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind, "expr": self.expr, "var": self.var,
            "fx": self.fx_text, "fy": self.fy_text, "label": self.label,
            "color": self.color, "visible": self.visible,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Layer":
        return cls(
            kind=d.get("kind", "cartesian"), expr=d.get("expr", ""), var=d.get("var", "x"),
            fx_text=d.get("fx", ""), fy_text=d.get("fy", ""), label=d.get("label", ""),
            color=d.get("color", ""), visible=bool(d.get("visible", True)),
        )


@dataclass
class Scene:
    session: Session
    layers: list[Layer] = field(default_factory=list)
    x_min: float = -10.0
    x_max: float = 10.0
    y_min: float = -10.0
    y_max: float = 10.0
    title: str = ""

    # -- layer management ----------------------------------------------------
    def add_layer(self, layer: Layer) -> int:
        self.layers.append(layer)
        return len(self.layers)  # 1-based index

    def remove_layer(self, index1: int) -> Layer:
        if not (1 <= index1 <= len(self.layers)):
            raise IndexError(f"No layer #{index1} (scene has {len(self.layers)} layer(s)).")
        return self.layers.pop(index1 - 1)

    def clear(self) -> None:
        self.layers.clear()

    def get(self, index1: int) -> Layer:
        if not (1 <= index1 <= len(self.layers)):
            raise IndexError(f"No layer #{index1} (scene has {len(self.layers)} layer(s)).")
        return self.layers[index1 - 1]

    # -- rendering -------------------------------------------------------------
    def to_spec(self, width: int = 96, height: int = 24) -> PlotSpec:
        curves = [layer.build(self.session) for layer in self.layers]
        return PlotSpec(
            x_min=self.x_min, x_max=self.x_max, y_min=self.y_min, y_max=self.y_max,
            width=width, height=height, title=self.title or "scene", curves=curves,
        )

    def window_text(self) -> str:
        return f"x ∈ [{self.x_min:g}, {self.x_max:g}]   y ∈ [{self.y_min:g}, {self.y_max:g}]"

    def list_text(self) -> str:
        if not self.layers:
            return "(scene empty — /plot sin(x) or /plot add cos(x) to start)"
        lines = [f"Scene ({len(self.layers)} layer(s)) — {self.window_text()}"]
        for i, layer in enumerate(self.layers, start=1):
            state = "visible" if layer.visible else "hidden"
            color = f" color={layer.color}" if layer.color else ""
            src = layer.expr or f"({layer.fx_text}, {layer.fy_text})"
            lines.append(f"  {i}. [{layer.kind}] {src}  ({state}{color})")
        return "\n".join(lines)

    # -- parameters ------------------------------------------------------------
    def set_param(self, name: str, value: float) -> str:
        self.session.set_var(name, value)
        return f"{name} = {value:g} (sliders re-evaluate on next render)"

    def step_param(self, name: str, delta: float) -> str:
        current = self.session.variables.get(name, 0.0)
        try:
            current_f = float(current)  # type: ignore[arg-type]
        except Exception:
            current_f = 0.0
        new = current_f + delta
        self.session.set_var(name, new)
        return f"{name}: {current_f:g} → {new:g}"

    # -- analysis ---------------------------------------------------------------
    def _numeric_cartesian(self, layer: Layer):
        curve = layer.build(self.session)
        return curve.func  # f(var) -> float

    def roots(self, index1: int, samples: int = 800) -> list[float]:
        """Approximate zeros of a cartesian layer by sign-change + bisection."""
        layer = self.get(index1)
        if layer.kind != "cartesian":
            raise ValueError(f"Layer #{index1} is {layer.kind}; /roots needs a cartesian curve.")
        f = self._numeric_cartesian(layer)
        roots: list[float] = []
        xs = [self.x_min + (self.x_max - self.x_min) * i / (samples - 1) for i in range(samples)]
        prev_x: float | None = None
        prev_y: float | None = None
        for x in xs:
            try:
                y = float(f(x))
            except Exception:
                prev_x = prev_y = None
                continue
            if not math.isfinite(y):
                prev_x = prev_y = None
                continue
            if prev_y is not None and prev_y == 0.0:
                roots.append(prev_x)  # type: ignore[arg-type]
            elif prev_y is not None and prev_y * y < 0:
                lo, hi = prev_x, x  # type: ignore[assignment]
                flo = prev_y
                for _ in range(60):
                    mid = (lo + hi) / 2
                    try:
                        fm = float(f(mid))
                    except Exception:
                        break
                    if flo * fm <= 0:
                        hi = mid
                    else:
                        lo, flo = mid, fm
                roots.append((lo + hi) / 2)
            prev_x, prev_y = x, y
        # dedupe near-identical roots
        out: list[float] = []
        for r in roots:
            if not out or abs(r - out[-1]) > 1e-6:
                out.append(r)
        return out

    def extrema(self, index1: int, samples: int = 800) -> list[tuple[str, float, float]]:
        """Local minima/maxima of a cartesian layer on the window."""
        layer = self.get(index1)
        if layer.kind != "cartesian":
            raise ValueError(f"Layer #{index1} is {layer.kind}; /extrema needs a cartesian curve.")
        f = self._numeric_cartesian(layer)
        xs = [self.x_min + (self.x_max - self.x_min) * i / (samples - 1) for i in range(samples)]
        ys: list[float | None] = []
        for x in xs:
            try:
                y = float(f(x))
                ys.append(y if math.isfinite(y) else None)
            except Exception:
                ys.append(None)
        out: list[tuple[str, float, float]] = []
        for i in range(1, len(xs) - 1):
            if ys[i - 1] is None or ys[i] is None or ys[i + 1] is None:
                continue
            if ys[i] > ys[i - 1] and ys[i] >= ys[i + 1]:
                out.append(("max", xs[i], ys[i]))  # type: ignore[arg-type]
            elif ys[i] < ys[i - 1] and ys[i] <= ys[i + 1]:
                out.append(("min", xs[i], ys[i]))  # type: ignore[arg-type]
        return out

    def intersect(self, i1: int, i2: int, samples: int = 800) -> list[tuple[float, float]]:
        """Intersection points of two cartesian layers (sign change of f-g)."""
        l1, l2 = self.get(i1), self.get(i2)
        if l1.kind != "cartesian" or l2.kind != "cartesian":
            raise ValueError("/intersect needs two cartesian curves.")
        f = self._numeric_cartesian(l1)
        g = self._numeric_cartesian(l2)
        xs = [self.x_min + (self.x_max - self.x_min) * i / (samples - 1) for i in range(samples)]
        pts: list[tuple[float, float]] = []
        prev_x: float | None = None
        prev_d: float | None = None
        for x in xs:
            try:
                d = float(f(x)) - float(g(x))
            except Exception:
                prev_x = prev_d = None
                continue
            if not math.isfinite(d):
                prev_x = prev_d = None
                continue
            if prev_d is not None and prev_d * d < 0:
                lo, hi = prev_x, x  # type: ignore[assignment]
                dlo = prev_d
                for _ in range(60):
                    mid = (lo + hi) / 2
                    try:
                        dm = float(f(mid)) - float(g(mid))
                    except Exception:
                        break
                    if dlo * dm <= 0:
                        hi = mid
                    else:
                        lo, dlo = mid, dm
                xm = (lo + hi) / 2
                try:
                    pts.append((xm, float(f(xm))))
                except Exception:
                    pass
            prev_x, prev_d = x, d
        return pts

    # -- serialization -----------------------------------------------------------
    def to_json(self) -> str:
        data = {
            "x_min": self.x_min, "x_max": self.x_max,
            "y_min": self.y_min, "y_max": self.y_max,
            "title": self.title,
            "parameters": {k: v for k, v in self.session.variables.items()
                           if isinstance(v, (int, float))},
            "layers": [layer.to_dict() for layer in self.layers],
        }
        return json.dumps(data, indent=2, ensure_ascii=False)

    @classmethod
    def from_json(cls, text: str, session: Session) -> "Scene":
        data = json.loads(text)
        scene = cls(session=session, x_min=data.get("x_min", -10.0), x_max=data.get("x_max", 10.0),
                    y_min=data.get("y_min", -10.0), y_max=data.get("y_max", 10.0),
                    title=data.get("title", ""))
        for name, value in (data.get("parameters") or {}).items():
            session.set_var(name, value)
        for ld in data.get("layers") or []:
            scene.layers.append(Layer.from_dict(ld))
        return scene
