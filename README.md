# Unicalc

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](https://www.python.org/)
[![Platform: Arch Linux / CachyOS](https://img.shields.io/badge/Platform-Arch%20%7C%20CachyOS-1793D1.svg)](https://archlinux.org/)

Calculatrice scientifique **CLI + TUI** en Python réunissant dans un seul flux de travail : calcul formel (**SymPy**), calcul numérique (**NumPy / SciPy**), scène multi-courbes façon Desmos, rendu naturel multi-lignes, ponts externes (**GNU Octave**, **SageMath**) et lanceur d'outils TI (**tiemu**, **tilp**).

![Aperçu du tracé Unicalc](demo_plot.png)

---

## Points forts de la v0.1.5

- **Palette Textual fiabilisée** : insertion littérale au curseur avec remplacement de la sélection, séparateur intelligent, templates complets (`diff(expr, x)`, `integrate(expr, x, 0, 1)`, `solve(expr, x)`), `Ctrl+U` / réinitialisation et tests automatisés `Pilot`.
- **Normalisation & garde-fous** : alias explicites (`oosolve` → `solve`, `unorm` → `norm`, `lambda` → `lam`, `array()` → `Matrix` en CAS) avec avertissement ; rejet clair de `pi()` / `E()` / `oo()` (constantes, pas des fonctions) et du `lambda` Python brut.
- **Affichage ClassWiz** : forme exacte, rendu naturel multi-lignes, valeur flottante et export LaTeX (`/tex`, `/copy tex`, `/copy display`).
- **Scène multi-courbes (style Desmos)** : `/plot add`, `list`, `show`, `toggle`, `solo`, `edit`, `color`, `remove`, `clear`, sliders (`/set`, `/step`), analyse (`/roots`, `/intersect`, `/extrema`), navigation (`/zoom`, `/pan`) et import/export JSON complet (`/export scene.json`, `/import`).
- **Tracé piégeux maîtrisé** : coupure des asymptotes verticales (`tan(x)`, `1/x`) et marqueurs de discontinuités amovibles.

---

## Installation (Arch Linux / CachyOS · `fish`)

Aucune étape `cd` n'est nécessaire :

```fish
set -l ROOT $HOME/unicalc

# Dépendances système optionnelles
sudo pacman -S --needed python python-pip wl-clipboard
# sudo pacman -S --needed octave sagemath

# Environnement virtuel isolé + installation éditable
python3 -m venv "$ROOT/.venv.fish"
"$ROOT/.venv.fish/bin/pip" install -e "$ROOT"
"$ROOT/.venv.fish/bin/pip" install pytest pytest-asyncio

# Lien global
mkdir -p ~/.local/bin
ln -sfn "$ROOT/.venv.fish/bin/unicalc" ~/.local/bin/unicalc
fish_add_path ~/.local/bin

# Vérifications
unicalc --version
unicalc doctor
"$ROOT/.venv.fish/bin/python" -m pytest "$ROOT/tests" -q
```

---

## Utilisation rapide

### CLI

```fish
unicalc                                         # TUI interactive (palette cliquable)
unicalc repl                                    # REPL ligne (scripts / pipes)
unicalc calc "diff(x^3 - 2*x, x)"               # CAS one-shot
unicalc calc --num "det(array([[1,2],[3,4]]))"  # Numérique
unicalc solve "x^2 - 4" x
unicalc plot "sin(x)" --xrange=-10..10 --export graphe.png
unicalc doctor
unicalc emu status
```

### Commandes TUI / REPL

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
/export graphe.png
/export scene.json
/import scene.json
/tex
/copy tex
```

### Raccourcis TUI

| Raccourci | Action |
|---|---|
| `Ctrl+Entrée` | Évaluer la ligne |
| `Ctrl+U` | Vider la ligne de saisie |
| `Ctrl+S` / `Ctrl+I` / `Ctrl+D` / `Ctrl+L` | `sqrt()` / `integrate(,,)` / `diff(,,)` / `limit(,,)` |
| `Ctrl+P` | Insérer `pi` |
| `F1`–`F5` | Onglets de la palette |
| `Ctrl+Q` | Quitter |

---

## Architecture & chemins XDG

- **Cœur** : `src/unicalc/core/` (`parser.py`, `palette.py`, `natural.py`, `scene.py`, `commands.py`, `timeout.py`, `history.py`).
- **Moteurs** : `src/unicalc/engines/` (`sympy_engine.py`, `numpy_engine.py`, `octave_bridge.py`, `sage_bridge.py`, `emu_launcher.py`).
- **Graphiques & UI** : `src/unicalc/plot/` (Braille + Matplotlib) et `src/unicalc/tui/app.py` (Textual).
- **Configuration** : `~/.config/unicalc/config.toml`
- **Historique** : `~/.local/share/unicalc/history.sqlite3`
- **Journaux** : `~/.local/state/unicalc/logs/`

---

## Sécurité & limites connues

- **Sandbox AST** : pas d'`eval` brut ; liste blanche de nœuds/fonctions, `__builtins__` vide et timeout par `fork` (`SIGTERM`/`SIGKILL`) sous Linux. Les ponts `/octave` et `/sage` restent des modes externes de confiance.
- **Émulation TI** : `tiemu` et `tilp` sont détectés/lancés s'ils sont installés ; aucune ROM propriétaire n'est fournie.
- **3D & protocoles terminaux** : pas de 3D interactive type GeoGebra ni de Sixel/Kitty natif ; utiliser l'export JSON/SVG/PNG.

---

## Changelog

- **v0.1.5** : insertion palette littérale au curseur, normalisation d'alias, affichage ClassWiz, scène Desmos complète, coupure d'asymptotes / marqueurs de discontinuités, tests `Pilot` (40 tests).
- **v0.1.2** : boutons de palette à largeur fixe (14 cellules) et padding d'entrée.
- **v0.1.1** : palette à hauteur fixe, bandeau de prévisualisation et `Ctrl+P` → `pi`.
- **v0.1.0** : version initiale (CAS, NumPy/SciPy, Octave/Sage, Braille/Matplotlib, SQLite).

## Licence

Distribué sous licence **MIT** — voir [LICENSE](LICENSE).
