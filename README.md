# Unicalc

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](https://www.python.org/)
[![Tests](https://img.shields.io/badge/Tests-49%20passed-brightgreen.svg)](tests/test_unicalc.py)
[Arch Linux](https://archlinux.org/) / [CachyOS](https://cachyos.org/)

A fast **CLI + TUI scientific calculator** in Python uniting symbolic computer algebra (**SymPy**), numerical computing (**NumPy / SciPy**), a Desmos-style multi-layer graphing scene, ClassWiz-inspired natural multi-line formatting, external bridges (**GNU Octave**, **SageMath**), and a **TI toolchain launcher** (**tiemu**, **tilp**) in a single workflow.

![Unicalc plot preview](demo_plot.png)

---

## Highlights (v0.1.8)

- **100% transparent, dynamic ANSI TUI theme**: No hardcoded hex backgrounds or permanent orange borders (`#111214`, `#1c2329`, fixed accent fills). Uses semantic terminal ANSI styles (`ansi_default`, `ansi_bright_black`, `ansi_blue`, `ansi_cyan`) so the UI adapts automatically whenever **Caelestia** (`default` / `dynamic`) regenerates colors from a new wallpaper.
- **Collapsible palette & `rulc`-inspired layout**: Toggle the 5-tab symbol palette with `F6` or `Ctrl+B`, fine box borders, dotted center axes (`┊` / `┄`), explicit axis bounds, compact layer legend (`●` / `○`), intersection/extrema markers, and balanced `history` / `memory` panes.
- **Reliable Textual palette insertion**: Literal cursor insertion with selection replacement, smart separators, complete templates (`diff(expr, x)`, `integrate(expr, x, 0, 1)`, `solve(expr, x)`), `Ctrl+U` / reset controls, and automated `Pilot` tests.
- **Normalization & guardrails**: Explicit aliases (`oosolve` → `solve`, `unorm` → `norm`, `lambda` → `lam`, `array()` → `Matrix` in CAS) with warnings; clear rejection of `pi()` / `E()` / `oo()` (constants, not functions) and raw Python `lambda`.
- **ClassWiz-style display**: Exact form, multi-line natural rendering, floating-point evaluation, and copyable LaTeX (`/tex`, `/copy tex`, `/copy display`).
- **Desmos-style multi-curve scene**: `/plot add`, `list`, `show`, `toggle`, `solo`, `edit`, `color`, `remove`, `clear`, sliders (`/set`, `/step`), analysis (`/roots`, `/intersect`, `/extrema`), navigation (`/zoom`, `/pan`), and full JSON import/export (`/export scene.json`, `/import`).
- **Robust plotting & portable tests**: Vertical asymptote breaks (`tan(x)`, `1/x`), removable discontinuity markers, and `pathlib`-based test paths (49 passing tests).

---

## Installation (Arch Linux / CachyOS · `fish`)

No `cd` step is required:

```fish
set -l ROOT "$HOME/unicalc"

# Optional system dependencies (core works without them)
sudo pacman -S --needed python python-pip wl-clipboard
# sudo pacman -S --needed octave sagemath

# Clone repository (or extract a release archive into "$ROOT")
git clone [https://github.com/Ucef10-tech/unicalc.git](https://github.com/Ucef10-tech/unicalc.git) "$ROOT"

# Isolated virtual environment + editable install
python3 -m venv "$ROOT/.venv.fish"
"$ROOT/.venv.fish/bin/python" -m pip install --upgrade pip
"$ROOT/.venv.fish/bin/pip" install -e "$ROOT"
"$ROOT/.venv.fish/bin/pip" install pytest pytest-asyncio

# Global symlink
mkdir -p ~/.local/bin
ln -sfn "$ROOT/.venv.fish/bin/unicalc" ~/.local/bin/unicalc
fish_add_path ~/.local/bin

# Verification
unicalc --version
unicalc doctor
"$ROOT/.venv.fish/bin/python" -m pytest "$ROOT/tests" -q
```

### Download & Install Latest Release (`fish`)

Pull the latest GitHub release (`releases/latest`), preferring a `.tar.gz` release asset with a `tarball_url` fallback, then reinstall into `$HOME/unicalc/.venv.fish`:

```fish
function unicalc_install_latest
    set -l REPO "Ucef10-tech/unicalc"
    set -l API "[https://api.github.com/repos/$REPO/releases/latest](https://api.github.com/repos/$REPO/releases/latest)"
    set -l ROOT "$HOME/unicalc"
    set -l TMP (mktemp -d)

    set -l META (curl -fsSL -H "Accept: application/vnd.github+json" "$API")
    or begin
        echo "Error: failed to fetch latest GitHub release metadata." >&2
        rm -rf "$TMP"
        return 1
    end

    set -l TAG (printf '%s' "$META" | python3 -c "import sys, json; d=json.load(sys.stdin); print(d.get('tag_name',''))")
    set -l ASSET_URL (printf '%s' "$META" | python3 -c "import sys, json; d=json.load(sys.stdin); assets=[a for a in d.get('assets',[]) if a.get('name','').endswith('.tar.gz')]; print(assets[0]['browser_download_url'] if assets else d.get('tarball_url',''))")

    echo "Latest release: $TAG"
    set -l ARCHIVE "$TMP/unicalc-latest.tar.gz"
    curl -fL "$ASSET_URL" -o "$ARCHIVE"

    mkdir -p "$ROOT"
    set -l SRC "$TMP/src"
    mkdir -p "$SRC"
    tar -xzf "$ARCHIVE" -C "$SRC"

    set -l TOP (find "$SRC" -mindepth 1 -maxdepth 1 -type d | head -n 1)
    if test -n "$TOP"
        rsync -a --exclude='.venv.fish' --exclude='.git' "$TOP/" "$ROOT/"
    end

    if not test -d "$ROOT/.venv.fish"
        python3 -m venv "$ROOT/.venv.fish"
    end
    "$ROOT/.venv.fish/bin/python" -m pip install --upgrade pip
    "$ROOT/.venv.fish/bin/pip" install -e "$ROOT"

    mkdir -p "$HOME/.local/bin"
    ln -sfn "$ROOT/.venv.fish/bin/unicalc" "$HOME/.local/bin/unicalc"
    fish_add_path "$HOME/.local/bin"

    rm -rf "$TMP"
    unicalc --version
end
```

---

## Quick Usage

### CLI

```fish
unicalc                                         # Interactive TUI (clickable palette)
unicalc repl                                    # Line REPL (scripts / pipes)
unicalc calc "diff(x^3 - 2*x, x)"               # One-shot CAS
unicalc calc --num "det(array([[1,2],[3,4]]))"  # Numerical
unicalc solve "x^2 - 4" x
unicalc plot "sin(x)" --xrange=-10..10 --export plot.png
unicalc doctor
unicalc emu status
```

### TUI / REPL Commands

```text
diff(x^3 - 2*x, x)
/cas integrate x^2 x
/cas limit sin(x)/x x 0
/plot add sin(x)
/plot add cos(x)
/intersect 1 2
/set a 2
/step a 0.5
/zoom -5..5 -2..2
/export plot.png
/export scene.json
/import scene.json
/tex
/copy tex
```

### TUI Keybindings

| Shortcut | Action |
|---|---|
| `Ctrl+Enter` | Evaluate current input |
| `Ctrl+U` | Clear input line |
| `Ctrl+S` / `Ctrl+I` / `Ctrl+D` / `Ctrl+L` | Insert `sqrt()` / `integrate(,,)` / `diff(,,)` / `limit(,,)` |
| `Ctrl+P` | Insert `pi` |
| `F1`–`F5` | Switch palette tabs |
| `F6` / `Ctrl+B` | Toggle palette visibility |
| `Ctrl+Q` | Quit |

---

## Architecture & XDG Paths

- **Core**: `src/unicalc/core/` (`parser.py`, `palette.py`, `natural.py`, `scene.py`, `commands.py`, `timeout.py`, `history.py`, `session.py`, `curves.py`, `exceptions.py`).
- **Engines**: `src/unicalc/engines/` (`sympy_engine.py`, `numpy_engine.py`, `octave_bridge.py`, `sage_bridge.py`, `emu_launcher.py`, `base.py`).
- **Plotting & UI**: `src/unicalc/plot/` (`terminal_plot.py`, `mpl_plot.py`) and `src/unicalc/tui/app.py` (Textual).
- **Config**: `~/.config/unicalc/config.toml`
- **History**: `~/.local/share/unicalc/history.sqlite3`
- **Logs**: `~/.local/state/unicalc/logs/`

---

## Security & Honest Limits

- **AST sandbox**: No raw `eval`; AST nodes and functions are validated against an allowlist with an empty `__builtins__` namespace and Linux `fork` timeouts (`SIGTERM`/`SIGKILL`). `/octave` and `/sage` remain trusted external bridges.
- **TI emulation**: `tiemu` and `tilp` are detected and launched when installed; proprietary ROM dumps are never bundled or downloaded.
- **3D & terminal protocols**: Interactive GeoGebra-style 3D and native Sixel/Kitty inline protocols are out of scope; use JSON/SVG/PNG exports.

---

## License

Released under the **MIT** license — see [LICENSE](LICENSE).

---

## Changelog

- **v0.1.8**: 100% transparent ANSI TUI theme (`ansi_default`, `ansi_bright_black`, `ansi_blue`, `ansi_cyan`) compatible with Caelestia (`default` / `dynamic`), collapsible palette (`F6` / `Ctrl+B`), fine `rulc` axes (`┊` / `┄`), panel headers, responsive button sizing, and portable `pathlib` test paths (49 tests).
- **v0.1.7**: `rulc` / Unicalc visual fusion — dominant fine-bordered `plot` pane, readable axes and bounds, balanced `history` / `memory` panes, adaptive transparent-terminal styling, removal of permanent orange borders, Braille aspect-ratio checks, compact multi-layer legend, and extra `Pilot`/layout tests.
- **v0.1.6**: Smart-separator palette insertion, normalized aliases (`oosolve`, `unorm`, `lambda` → `lam`, `array()` → `Matrix`, explicit `pi()` rejection), multi-line ClassWiz display, full Desmos multi-curve scene (`/set`, `/step`, `/roots`, `/intersect`, `/extrema`, `/plot solo|edit|color|toggle`), `/import`, `/prec`, full JSON export, `doctor` TI section deduplication, and one-shot CLI vs. slash scene command hints (43 tests).
- **v0.1.5**: Literal cursor-aware palette insertion, alias normalization, ClassWiz display, Desmos multi-curve scene, vertical asymptote breaks and discontinuity markers, LaTeX/clipboard export, and `Pilot` tests (40 tests).
- **v0.1.4**: Hardened expression/scene serialization and error reporting across slash commands, export/import workflows, and external bridge timeouts.
- **v0.1.3**: Refined Braille rendering stability, axis/tick formatting, and `doctor` / `emu status` diagnostics ahead of multi-layer scene work.
- **v0.1.2**: Fixed-width palette buttons (14 cells, left-aligned) and input padding so the cursor no longer hides the placeholder.
- **v0.1.1**: Fixed-height palette, live insertion preview bar (`inserted: ... → ...`), shorter placeholder, and `Ctrl+P` → `pi` (Textual command palette disabled).
- **v0.1.0**: Initial release — SymPy CAS, NumPy/SciPy numerical engine, Octave/Sage bridges, `tiemu`/`tilp` launcher, Braille + Matplotlib plotting, clickable palette, and SQLite history (21 tests).
