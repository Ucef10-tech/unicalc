"""Textual TUI for Unicalc.

Layout (top to bottom):
    Header          — title + engine status (Octave/Sage/tiemu detection)
    Tabbed palette  — clickable symbol buttons (Analyse, Algèbre, Géométrie,
                      Grecs/Logique, Clavier TI/NumWorks).  Clicking inserts
                      text at the caret of the input line below.
    Output log      — scrolling RichLog with results / plots
    Input line      — the calculator line (Enter evaluates)
    Footer          — key hints

Mouse support is Textual's own (SGR mouse tracking handled by the library);
no hand-rolled ANSI parsing is needed, which keeps Kitty/Foot/WezTerm/
Alacritty behaviour consistent.  Keyboard shortcuts mirror the palette
(see core.palette.KEYBOARD_SHORTCUTS).
"""

from __future__ import annotations

import os
from typing import Any

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, Footer, Header, Input, RichLog, Static, TabbedContent, TabPane

from ..core.commands import CommandContext, handle_command
from ..core.history import HistoryStore
from ..core.palette import PALETTE_TABS, SymbolEntry
from ..core.session import AppConfig, Session, load_config


class UnicalcApp(App):
    """Unified CAS / numeric / plotting TUI."""

    TITLE = "Unicalc — CAS · Numérique · Graphes · TI"
    SUB_TITLE = "palette cliquable — cliquez un symbole pour l'insérer"
    # Free ctrl+p for "insert pi": Textual's default command-palette
    # binding (ctrl+p) would otherwise shadow our insert_pi action.
    ENABLE_COMMAND_PALETTE = False

    BINDINGS = [
        Binding("ctrl+enter", "submit", "Evaluate", show=True),
        Binding("ctrl+q", "quit_app", "Quit", show=True),
        Binding("ctrl+s", "insert_sqrt", "√", show=False),
        Binding("ctrl+i", "insert_integrate", "∫", show=False),
        Binding("ctrl+d", "insert_diff", "d/dx", show=False),
        Binding("ctrl+l", "insert_limit", "lim", show=False),
        Binding("ctrl+u", "clear_line", "Clear line", show=True),
        Binding("ctrl+b", "toggle_palette", "Palette", show=True),
        Binding("ctrl+p", "insert_pi", "π", show=False),
        Binding("f1", "tab_0", "Analyse", show=False),
        Binding("f2", "tab_1", "Algèbre", show=False),
        Binding("f3", "tab_2", "Géométrie", show=False),
        Binding("f4", "tab_3", "Grecs/Logique", show=False),
        Binding("f5", "tab_4", "Clavier", show=False),
        Binding("f6", "toggle_palette", "Palette", show=True),
    ]

    CSS = """
    Screen, Header, Footer, #plot, #workbench, #history, #output, #memory,
    #palette, #palette TabPane, #palette Vertical, #palette Horizontal,
    #palette-preview, #inputrow, #expr, #status { background: transparent; }
    Screen { layout: vertical; color: ansi_default; }
    #plot { height: 1fr; min-height: 5; border: solid ansi_bright_black; padding: 0 1; }
    #workbench { height: 4; }
    #history { width: 3fr; border: solid ansi_bright_black; }
    #history-title { height: 1; padding: 0 1; color: ansi_bright_black; }
    #output { height: 1fr; padding: 0 1; }
    #memory { width: 2fr; border: solid ansi_bright_black; padding: 0 1; }
    #palette { height: auto; min-height: 5; max-height: 12; border: solid ansi_bright_black; }
    #palette TabPane { padding: 0; }
    #palette Vertical { height: auto; align-horizontal: left; }
    #palette Horizontal { height: 3; }
    #palette Button { width: 14; min-width: 14; max-width: 14; height: 3; min-height: 3; margin: 0 1 0 0; color: ansi_default; background: transparent; border: solid ansi_bright_black; }
    #palette Button:focus, #palette Button:hover { color: ansi_cyan; border: solid ansi_cyan; }
    #palette Tab { color: ansi_default; background: transparent; }
    #palette Tab.-active { color: ansi_cyan; }
    #palette.collapsed { display: none; }
    #palette-preview { height: 1; padding: 0 1; color: ansi_bright_black; }
    #inputrow { height: 3; }
    #input-label { width: 8; padding: 1 0 0 1; color: ansi_bright_black; }
    #expr { width: 1fr; padding: 0 0 0 1; border: solid ansi_bright_black; }
    #expr:focus { border: solid ansi_cyan; }
    #clear-line { width: 16; color: ansi_default; background: transparent; border: solid ansi_bright_black; }
    #clear-line:focus, #clear-line:hover { color: ansi_blue; border: solid ansi_blue; }
    #status { height: 1; }
    Screen.compact #palette Button { width: 12; min-width: 12; max-width: 12; }
    Screen.compact #plot { min-height: 4; }
    Screen.compact #workbench { height: 3; }
    """

    def __init__(self, config: AppConfig | None = None, session: Session | None = None,
                 history: HistoryStore | None = None, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.config = config or load_config()
        self.session = session or Session(
            timeout=self.config.timeout, angle_mode=self.config.angle_mode,
            precision=self.config.precision,
            history_enabled=self.config.history_enabled,
        )
        self.history = history
        self.ctx = CommandContext(session=self.session, config=self.config, history=history)
        self._tab_index = 0
        self._palette_collapsed = False
        self._terminal_name = self._detect_terminal()

    @staticmethod
    def _detect_terminal() -> str:
        """Detect the terminal profile without requiring compositor-specific APIs."""
        if os.environ.get("CAELESTIA") or os.environ.get("CAELESTIA_SESSION"):
            return "caelestia"
        if os.environ.get("KITTY_WINDOW_ID"):
            return "kitty"
        if os.environ.get("WEZTERM_PANE"):
            return "wezterm"
        if os.environ.get("ALACRITTY_SOCKET"):
            return "alacritty"
        return os.environ.get("TERM", "terminal").split("-")[0]

    # -- layout ------------------------------------------------------------
    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        yield Static("plot\naucune courbe · utilisez /plot ou /plot add", id="plot")
        with Horizontal(id="workbench"):
            with Vertical(id="history"):
                yield Static("history", id="history-title")
                yield RichLog(id="output", highlight=True, markup=True)
            yield Static("memory\n────────\n(no variables)", id="memory")
        with TabbedContent(id="palette"):
            for tab_name, rows in PALETTE_TABS.items():
                with TabPane(tab_name):
                    with Vertical():
                        for row in rows:
                            with Horizontal():
                                for entry in row:
                                    yield Button(entry.label, id=f"sym-{abs(hash((tab_name, entry.label, entry.insert))) % 10**8}")
        yield Static("", id="palette-preview")
        with Horizontal(id="inputrow"):
            yield Static("input", id="input-label")
            yield Input(placeholder="expr…  ex: diff(x^3, x)  ·  /plot sin(x)  ·  /help", id="expr")
            yield Button("Clear / Reset", id="clear-line", variant="warning")
        yield Static(self._status_text(), id="status")
        yield Footer()

    def on_mount(self) -> None:
        self.query_one("#plot", Static).border_title = "plot"
        out = self.query_one("#output", RichLog)
        out.write("[bold green]Unicalc prêt.[/] Tapez une expression, /help pour les commandes, ou cliquez la palette.")
        out.write("Moteurs lourds (SymPy/SciPy/Matplotlib) se chargent à la demande — démarrage instantané.")
        self.query_one("#expr", Input).focus()
        self._refresh_panels()

    def on_resize(self, event) -> None:
        """Adapt button widths to the real terminal rather than a fixed PC size."""
        compact = event.size.width < 110 or event.size.height < 32
        if compact:
            self.screen.add_class("compact")
        else:
            self.screen.remove_class("compact")

    def _refresh_panels(self) -> None:
        """Refresh the compact plot and memory inspectors without extra noise."""
        try:
            from ..plot.terminal_plot import render_terminal
            plot = self.query_one("#plot", Static)
            if self.ctx.last_plot is not None:
                plot.update(render_terminal(self.ctx.last_plot))
            variables = self.session.variables
            scene = self.ctx.scene
            lines = ["memory", "────────"]
            if variables:
                lines.extend(f"{k} = {v}" for k, v in sorted(variables.items()))
            else:
                lines.append("(no variables)")
            if scene is not None:
                lines.append(f"window: {scene.x_min:g}..{scene.x_max:g}")
                lines.append(f"layers: {len(scene.layers)}")
            lines.append(f"engine: {self.session.mode}")
            self.query_one("#memory", Static).update("\n".join(lines))
        except Exception:
            pass

    def _status_text(self) -> str:
        from ..engines import emu_launcher, octave_bridge, sage_bridge

        oct_ok = octave_bridge.is_available(self.config.octave_bin)
        sage_ok = sage_bridge.is_available(self.config.sage_bin)
        tools = emu_launcher.detect_tools(self.config.tiemu_bin, self.config.tilp_bin)
        ti = "tiemu✓" if tools["tiemu"].available else "tiemu✗"
        tp = "tilp✓" if tools["tilp"].available else "tilp✗"
        return (f"mode={self.session.mode}  angle={self.session.angle_mode}  "
                f"timeout={self.session.timeout:g}s  precision={self.session.precision}  "
                f"octave={'✓' if oct_ok else '✗'}  sage={'✓' if sage_ok else '✗'}  "
                f"{ti} {tp}   ·   /help /plot /export")

    def _refresh_status(self) -> None:
        self.query_one("#status", Static).update(self._status_text())

    # -- palette insertion ---------------------------------------------------
    @staticmethod
    def _smart_separator(before: str, insert: str, after: str) -> str:
        """Separator between existing text and a palette insertion (v0.1.3).

        Fixes the v0.1.2 wild concatenation ("oosolve(,,)", "sqrt()**ln()"):
        * empty neighbours -> no separator;
        * before ends with operator/opening/separator -> no separator;
        * both sides are identifier-ish (letter/digit/)/]) -> ", " when the
          caret sits inside a call's argument list, else "*"/space logic:
          two juxtaposed function templates get ", " if the previous char
          context looks like arguments, otherwise a single space is never
          inserted — instead templates are joined with ", " only inside
          parentheses, and with "*" between value-like tokens.
        The rule is deliberately simple and total: it never glues two
        identifiers into one ("oo"+"solve" -> "oo*solve" is still wrong
        maths, but it is *readable* and the parser alias fix repairs the
        historical "oosolve" artefact with a warning).
        """
        if not before or not insert:
            return ""
        last = before[-1]
        first = insert[0] if insert else ""
        if last in "(+-*/^,=<>! " or first in "+-*/^,)<>=!":
            return ""
        # Inside a call argument list (unbalanced '(' to the left): ", "
        if before.count("(") > before.count(")"):
            return ", "
        # Value followed by value: explicit multiplication reads best.
        if (last.isalnum() or last in ")]") and (first.isalpha() or first == "("):
            return "*"
        return ""

    def _insert_at_caret(self, text: str, caret_back: int = 0) -> None:
        if not text:
            return
        inp = self.query_one("#expr", Input)
        pos = inp.cursor_position
        value = inp.value
        before, after = value[:pos], value[pos:]
        # Palette insertion is literal: never invent multiplication or
        # separators, and replace only the active selection when present.
        selection = getattr(inp, "selection", None)
        start = getattr(selection, "start", pos)
        end = getattr(selection, "end", pos)
        if start > end:
            start, end = end, start
        before, after = value[:start], value[end:]
        inp.value = before + text + after
        sep = ""
        inp.focus()
        caret = max(0, start + len(text) - caret_back)
        inp.cursor_position = caret
        # Button activation may restore focus after the handler returns;
        # restore the insertion point on the next refresh as well.
        self.call_after_refresh(lambda: self._restore_caret(caret))
        # Immediate visual feedback (v0.1.0 looked like clicks did nothing
        # when the insertion happened mid-line): show what was inserted and
        # the resulting line in the preview strip above the output log.
        try:
            self.query_one("#palette-preview", Static).update(
                f"inséré : {sep + text!r}   →   {inp.value}"
            )
        except Exception:
            pass

    def _restore_caret(self, position: int) -> None:
        inp = self.query_one("#expr", Input)
        inp.focus()
        inp.cursor_position = min(position, len(inp.value))

    # -- evaluation ----------------------------------------------------------
    def on_input_submitted(self, event: Input.Submitted) -> None:
        self._evaluate(event.value)

    def action_submit(self) -> None:
        inp = self.query_one("#expr", Input)
        self._evaluate(inp.value)

    def _evaluate(self, text: str) -> None:
        out = self.query_one("#output", RichLog)
        if not text.strip():
            return
        out.write(f"[bold cyan]›[/] {text}")
        result = handle_command(self.ctx, text)
        out.write(result)
        self._refresh_panels()
        self._refresh_status()
        if self.ctx.should_quit:
            self.exit()

    # -- key actions ---------------------------------------------------------
    def action_insert_sqrt(self) -> None:
        self._insert_at_caret("sqrt()", 1)

    def action_insert_integrate(self) -> None:
        self._insert_at_caret("integrate(expr, x)", 3)

    def action_insert_diff(self) -> None:
        self._insert_at_caret("diff(expr, x)", 3)

    def action_insert_limit(self) -> None:
        self._insert_at_caret("limit(expr, x, 0)", 5)

    def action_insert_pi(self) -> None:
        self._insert_at_caret("pi", 0)

    def action_clear_line(self) -> None:
        inp = self.query_one("#expr", Input)
        inp.value = ""
        inp.focus()
        inp.cursor_position = 0
        try:
            self.query_one("#palette-preview", Static).update("ligne effacée · champ vide")
        except Exception:
            pass

    def action_toggle_palette(self) -> None:
        """Show or hide the palette so the plot can use the full terminal."""
        self._palette_collapsed = not self._palette_collapsed
        palette = self.query_one("#palette")
        preview = self.query_one("#palette-preview", Static)
        if self._palette_collapsed:
            palette.add_class("collapsed")
            preview.display = False
        else:
            palette.remove_class("collapsed")
            preview.display = True

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "clear-line":
            self.action_clear_line()
            return
        # Find the SymbolEntry for this button by reverse lookup.
        pressed_id = event.button.id or ""
        for tab_name, rows in PALETTE_TABS.items():
            for row in rows:
                for entry in row:
                    expected = f"sym-{abs(hash((tab_name, entry.label, entry.insert))) % 10**8}"
                    if pressed_id == expected:
                        self._insert_at_caret(entry.insert, entry.caret_back)
                        return

    def _switch_tab(self, idx: int) -> None:
        tabs = self.query_one(TabbedContent)
        panes = list(PALETTE_TABS.keys())
        if 0 <= idx < len(panes):
            tabs.active = panes[idx]
            self._tab_index = idx

    def action_tab_0(self) -> None:
        self._switch_tab(0)

    def action_tab_1(self) -> None:
        self._switch_tab(1)

    def action_tab_2(self) -> None:
        self._switch_tab(2)

    def action_tab_3(self) -> None:
        self._switch_tab(3)

    def action_tab_4(self) -> None:
        self._switch_tab(4)

    def action_quit_app(self) -> None:
        self.exit()


def run_tui(config: AppConfig | None = None) -> int:
    """Launch the TUI. Returns process exit code."""
    cfg = config or load_config()
    history = None
    if cfg.history_enabled:
        try:
            history = HistoryStore()
        except Exception:
            history = None
    app = UnicalcApp(config=cfg, history=history)
    app.run()
    if history is not None:
        history.close()
    return 0
