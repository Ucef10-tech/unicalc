"""Plotting: instant terminal (Braille) preview + Matplotlib HD export."""

from .terminal_plot import Curve, PlotSpec, render_terminal
from .mpl_plot import export_matplotlib

__all__ = ["Curve", "PlotSpec", "render_terminal", "export_matplotlib"]
