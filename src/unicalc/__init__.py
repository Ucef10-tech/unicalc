"""Unicalc — unified CAS / numeric / plotting CLI + TUI.

Layers (see README.md for the full architecture rationale):
    core/     expression parser, safe evaluation, history, config, slash commands
    engines/  isolated adapters: sympy_engine, numpy_engine, octave_bridge,
              sage_bridge, emu_launcher
    plot/     terminal (Braille) preview + Matplotlib HD export
    tui/      Textual app with a clickable symbol palette

Heavy engines (sympy/scipy/matplotlib/octave/sage) are imported lazily so
that `unicalc --help` / TUI startup stay instant.
"""

__version__ = "0.1.8"
__all__ = ["__version__"]
