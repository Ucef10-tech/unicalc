# Unicalc — CAS, numérique, graphes et émulation TI dans un seul terminal

**Changelog**

* **v0.1.8** — thème TUI 100 % transparent et ANSI (`ansi_default`, `ansi_bright_black`, `ansi_blue`, `ansi_cyan`) pour suivre Caelestia sans couleurs hexadécimales figées ; palette repliable avec `F6`/`Ctrl+B`, boutons lisibles et adaptatifs, axes rulc fins `┊`/`┄`, titres de panneaux et chemins de tests portables avec `pathlib`. La suite compte 49 tests.
* **v0.1.7** — fusion visuelle rulc/Unicalc : cadre plot dominant à bordure fine, axes et bornes lisibles, historique et mémoire équilibrés, fond adaptatif compatible avec les terminaux transparents, palette compacte et statut sans cadres orange permanents ; contrôle des proportions Braille renforcé, légende multi-calques compacte et tests Pilot/layout supplémentaires. La cible d’installation est [Arch Linux](https://archlinux.org/) / [CachyOS](https://cachyos.org/) avec `fish`, Python 3.10+ et `$HOME/unicalc`.
* **v0.1.6** — **insertion palette propre** : séparateur intelligent entre insertions successives (plus de collage `oosolve(,,)`, plus de préfixe `->` parasite — les flèches sont de la notation, jamais des opérateurs), templates complets (`diff(expr, x)`, `integrate(expr, x, 0, 1)`, `solve(expr, x)`…) avec caret sur le premier argument ; **alias normalisés** : `oosolve`→`solve`, `unorm`→`norm`, `lambda`→`lam` (symbole λ, le vrai `lambda x: …` Python reste rejeté par la sandbox), `pi()` rejeté avec message clair (« constante, pas une fonction »), `array()` accepté en CAS comme alias de `Matrix`, avertissements d'alias affichés dans le résultat ; **affichage ClassWiz** : forme exacte → rendu naturel multi-lignes (fractions superposées, racines `√‾`, matrices entre crochets) → valeur flottante → LaTeX copiable (`/tex`, `/copy tex` via wl-copy/xclip/xsel si présents) ; **scène multi-courbes Desmos** : `/plot add/list/show/remove/clear/color/toggle`, sliders `/set` + `/step` réévalués dynamiquement, analyse `/roots`, `/intersect`, `/extrema`, fenêtre `/zoom` + `/pan`, export HD avec légende/couleurs par calque et `/export scene.json` (état complet : calques, fenêtre, paramètres) ; 43 tests.
* **v0.1.2** (retours d'usage TUI, capture v0.1.1) — boutons de la palette ramenés à une largeur fixe type calculatrice (14 cellules, alignés à gauche) au lieu de s'étirer sur tout l'écran sur les grands terminaux ; padding à gauche de la ligne d'expression pour que le curseur ne masque plus la première lettre du placeholder.
* **v0.1.1** (retours d'usage TUI) — palette à hauteur fixe (plus de grand vide à droite/sous les boutons, les rangées occupent toute la largeur) ; bandeau de prévisualisation « inséré : … → ligne complète » sous la palette pour confirmer chaque clic ; placeholder de la ligne d'expression raccourci (plus tronqué) ; `Ctrl+P` insère de nouveau `pi` (palette de commandes Textual désactivée dans l'app).
* **v0.1.0** — première version : CAS SymPy, numérique NumPy/SciPy, ponts Octave/Sage, lanceur tiemu/tilp, tracés Braille + export Matplotlib, palette cliquable, historique SQLite, 21 tests.

Outil CLI + TUI ultra-rapide qui fédère, dans un seul workflow :

1. **Calcul formel (CAS)** : SymPy — dérivées, intégrales, limites, équations, factorisation, matrices symboliques, LaTeX copiable.
2. **Calcul numérique matriciel** : NumPy/SciPy — algèbre linéaire, racines (Brent/fsolve), intégration numérique (quad), mode degrés.
3. **Ponts externes** : GNU Octave et SageMath en sous-processus (détection automatique, messages clairs si absents).
4. **Émulation TI** : détection/lancement de `tiemu` et `tilp` (ROM dumps fournis par l'utilisateur — voir « Limites honnêtes »).
5. **Géométrie dynamique / tracé** : aperçu terminal instantané en Braille (cartésien, paramétrique, polaire, implicite, suites), zoom/pan, sliders via variables, export Matplotlib HD (PNG/SVG/PDF) et pont JSON.
6. **Palette de symboles cliquable** dans la TUI (Textual) : onglets *Analyse, Algèbre, Géométrie, Grecs/Logique, Clavier TI/NumWorks*, insertion au curseur, raccourcis clavier équivalents.

---

## 1. Choix d'architecture (justification)

| Décision | Choix | Pourquoi |
|---|---|---|
| Langage hôte | **Python 3.10+** | SymPy/NumPy/SciPy/Matplotlib sont Python-natifs ; zéro IPC pour le cœur. Rust/Ratatui + worker Python ajouterait une frontière IPC fragile pour aucun gain décisif ici (le goulot est le CAS, pas l'affichage). |
| TUI | **Textual** | Widgets boutons cliquables + gestion souris SGR intégrée (Kitty, Foot, WezTerm, Alacritty…), pas de parsing ANSI maison. |
| Aperçu graphe | **Braille Unicode** (2×4 pts/cellule) | Instantané, universel, zéro dépendance. Le HD (fenêtre, axes, export) est délégué à Matplotlib. |
| Octave / Sage / tiemu | **Sous-processus** | Détection `shutil.which`, timeout, logs dans `~/.local/state/unicalc/logs/`. Absents ⇒ erreur explicite, le reste continue. |
| Sécurité | **AST whitelist** (`core/parser.py`) | Aucun `eval` brut : parse → validation des nœuds → compilation → évaluation dans un namespace explicite. Timeout par processus enfant fork (`SIGTERM`/`SIGKILL`). |
| Historique | **SQLite** (stdlib) | Persistant, cherchable (`/history`), zéro serveur. |
| Config | **XDG** + `config.toml` (tomllib) | `~/.config/unicalc/config.toml`, données `~/.local/share/unicalc/`, état/logs `~/.local/state/unicalc/`. |
| Lazy imports | partout | `unicalc --version
unicalc --help` et le démarrage TUI n'importent ni SymPy, ni SciPy, ni Matplotlib. |

**Protocole IPC** : il n'y en a pas pour le cœur (in-process). Les moteurs externes communiquent par stdin/stdout de sous-processus avec timeout — simple, inspectable, sans daemon à maintenir.

## 2. Arborescence

```
unicalc/
├── pyproject.toml            # deps, entry point `unicalc`, config pytest
├── README.md                 # ce fichier (guide complet)
├── src/unicalc/
│   ├── cli.py                # CLI : TUI par défaut, repl, calc, plot, diff…
│   ├── core/
│   │   ├── parser.py         # normalisation Unicode + sandbox AST whitelist
│   │   ├── session.py        # Session, AppConfig, chemins XDG
│   │   ├── history.py        # SQLite persistant
│   │   ├── timeout.py        # timeout par processus enfant (fork)
│   │   ├── palette.py        # spécification palette cliquable (source unique)
│   │   ├── curves.py         # fabrique de courbes + tableau de variations
│   │   ├── natural.py        # rendu naturel ClassWiz (fractions/racines multi-lignes)
│   │   └── scene.py          # scène multi-calques Desmos (sliders, analyse, JSON)
│   │   └── commands.py       # routeur slash partagé CLI/TUI (/mode /plot…)
│   ├── engines/
│   │   ├── sympy_engine.py   # CAS exact (+ diff/integrate/limit/solve)
│   │   ├── numpy_engine.py   # NumPy/SciPy (racines, quad, degrés)
│   │   ├── octave_bridge.py  # pont Octave (détection + timeout + logs)
│   │   ├── sage_bridge.py    # pont SageMath (détection + timeout + logs)
│   │   └── emu_launcher.py   # détection/lancement tiemu & tilp
│   ├── plot/
│   │   ├── terminal_plot.py  # aperçu Braille (5 types de courbes, zoom/pan)
│   │   └── mpl_plot.py       # export HD + fenêtre + pont JSON
│   └── tui/
│       └── app.py            # Textual : palette cliquable, log, input, statut
└── tests/test_unicalc.py     # 43 tests : parsing, CAS, numérique, timeout, scène, TUI…
```

Configuration XDG :

```
~/.config/unicalc/config.toml        # timeout, mode par défaut, binaires…
~/.local/share/unicalc/history.sqlite3
~/.local/state/unicalc/logs/         # octave.log, sage.log, tiemu.log, tilp.log
```

Exemple `config.toml` :

```toml
timeout = 10.0
default_mode = "cas"
angle_mode = "rad"
plot_width = 96
plot_height = 24
octave_bin = "octave"
sage_bin = "sage"
tiemu_bin = "tiemu"
tilp_bin = "tilp"
```

## 3. Installation & usage

Installation cible : **Arch Linux / CachyOS**, shell **fish** bienvenu.
Aucun `cd` n'est nécessaire : toutes les commandes utilisent des chemins absolus explicites.

```fish
# 1) Dépendances système optionnelles (Arch/CachyOS) — jamais requises par le cœur
sudo pacman -S python python-pip
sudo pacman -S octave              # calcul matriciel Octave (optionnel)
sudo pacman -S sagemath            # algèbre avancée (optionnel, lourd ~plusieurs Go)
sudo pacman -S tiemu tilp          # émulation/liaison TI (AUR si absent des dépôts officiels ; ROM à fournir)
sudo pacman -S wl-clipboard        # optionnel : /copy tex|display sous Wayland (xclip/xsel acceptés aussi)

# 2) Environnement virtuel + installation éditable (fish)
set ROOT $HOME/unicalc
python3 -m venv "$ROOT/.venv.fish"
source "$ROOT/.venv.fish/bin/activate.fish"
python -m pip install -e "$ROOT"
python -m pip install pytest

# 3) Vérification exacte
python -m pytest "$ROOT/tests" -q
unicalc --version
unicalc doctor
unicalc
```

Une fois le venv activé dans fish (`source …/activate.fish`), les formes courtes fonctionnent :

```fish
unicalc                          # TUI interactive (palette cliquable)
unicalc repl                     # REPL ligne (pipes/scripts OK)
unicalc calc "diff(x^3-2*x, x)"  # one-shot CAS
unicalc calc --num "det(array([[1,2],[3,4]]))"
unicalc plot "sin(x)" --xrange=-10..10 --export graphe.png
unicalc diff "x^3" x
unicalc solve "x^2-4" x
unicalc doctor                   # rapport de détection des moteurs
unicalc emu status               # rapport tiemu/tilp
```

### Dans la TUI / le REPL

```
› 2+3*4                     → 14
› x^3-2*x                   → x**3 - 2*x
› diff(x^3-2*x, x)          → 3*x**2 - 2
› /cas integrate x^2 x      → x**3/3
› /cas limit sin(x)/x x 0   → 1
› /cas solve x^2-4 x        → -2, 2
› f(x) = x^2+1              → fonction stockée
› f(4)                      → 17
› a = 5                     → variable a
› /plot sin(x) x=-10..10    → aperçu Braille
› /plot polar r=1+0.5*cos(t)
› /plot param x=cos(t) y=sin(t)
› /plot implicit x^2+y^2-1
› /plot seq 1+1/n
› /table x^2 x -2..2        → valeurs + signe de f′
› /mode num                 → moteur NumPy (degrés via /angle deg)
› /num root x^2-2 x 1       → √2 ≈ 1.41421356237 (SciPy)
› /octave A=[1 2;3 4]; det(A)   → -2   (si Octave installé)
› /sage factor(x^2-1)           → (x-1)(x+1)  (si Sage installé)
› /emu status               → détection tiemu/tilp
› /tex                      → LaTeX du dernier résultat CAS (copiable)
› /copy tex                 → copie le LaTeX (wl-copy/xclip/xsel si présents, sinon affiche le texte)
› /copy display             → copie le rendu naturel ClassWiz
› 1/2 + sqrt(2)             → forme exacte, rendu naturel multi-lignes, valeur flottante
› /export graphe.svg        → export Matplotlib du dernier /plot
› /vars  /clear  /history  /timeout 15  /angle deg  /help  /quit
```

### Scène multi-courbes (style Desmos, v0.1.6)

```
› /plot add sin(x)          → ajoute un calque cartésien (couleur auto)
› /plot add cos(x)          → deuxième courbe superposée
› /plot list                → calques numérotés (● visible / ○ masqué)
› /plot show                → ré-affiche la scène complète
› /plot toggle 1            → masque/affiche le calque 1
› /plot color 2 red         → couleur du calque 2
› /plot remove 1            → supprime le calque 1
› /plot clear               → vide la scène
› a = 1                     → paramètre slider…
› /plot add sin(a*x)        → …réévalué dynamiquement
› /set a 2                  → fixe le paramètre a
› /step a 0.5               → incrémente a de 0.5 (slider pas à pas)
› /roots 1                  → racines numériques du calque 1
› /intersect 1 2            → intersections des calques 1 et 2
› /extrema 1                → extrema locaux du calque 1
› /zoom -5..5 -2..2         → fenêtre d'affichage de la scène
› /pan 1 0                  → décalage de fenêtre
› /export graphe.png        → HD avec légende/grille/couleurs par calque
› /export scene.json        → état complet (calques, fenêtre, paramètres) rechargeable
```

Types de calques : cartésien (`/plot add f(x)`), polaire, paramétrique, implicite et suites via les mêmes formes que `/plot` simple.

Notation acceptée : `^` pour la puissance, `π θ √ ∫ Σ ∞ ≤ ≥ ≠ × ÷`, exposants Unicode (`x²`), multiplication implicite numérique (`2π`, `2(x+1)`), `e`/`E` = constante d'Euler en CAS.
Alias normalisés (avec avertissement dans le résultat) : `oosolve`→`solve`, `unorm`→`norm`, `lambda`→`lam` (symbole λ ; le vrai `lambda x: …` Python est rejeté par la sandbox), `array()` = `Matrix` en CAS comme en numérique. `pi()`/`E()`/`oo()` sont rejetés : ce sont des constantes, pas des fonctions.

### Palette cliquable & raccourcis

La TUI affiche 5 onglets de boutons (Textual gère la souris SGR — aucun parsing ANSI maison). Un clic insère le symbole **au curseur**, avec templates (`sqrt()`, `integrate(,,)`) et caret repositionné. Équivalents clavier :

| Raccourci | Action |
|---|---|
| `Ctrl+Entrée` | évaluer la ligne |
| `Ctrl+S` / `Ctrl+I` / `Ctrl+D` / `Ctrl+L` | `sqrt()` / `integrate(,,)` / `diff(,,)` / `limit(,,)` |
| `Ctrl+P` | `pi` |
| `F1`…`F5` | onglet palette Analyse/Algèbre/Géométrie/Grecs/Clavier |
| `Ctrl+Q` | quitter |

La spécification complète (mapping souris, templates, offsets de caret) vit dans `core/palette.py` — source unique pour TUI et documentation.

## 4. Tests

```fish
# Depuis le dossier du projet (venv activé) :
python -m pytest tests/ -q

# Sans cd, avec chemins explicites (fish) :
set ROOT $HOME/unicalc
"$ROOT/.venv.fish/bin/python" -m pytest "$ROOT/tests" -q
"$ROOT/.venv.fish/bin/unicalc" --version
"$ROOT/.venv.fish/bin/unicalc" doctor
```

Couvre : normalisation Unicode, sandbox AST (rejet `__import__`, attributs, lambdas…), assignations/fonctions utilisateur, dérivées/intégrales/limites/équations CAS, matrices NumPy + mode degrés, racines/intégration SciPy, timeout effectif (< 3 s pour un calcul de 5 s), commandes slash de bout en bout, les 5 types de courbes Braille, zoom/pan, exports PNG/JSON, détection Octave/Sage/tiemu/tilp absents (erreurs claires, aucun crash), historique SQLite, alias v0.1.6 (`oosolve`/`unorm`/`lambda`, rejet `pi()`), séparateur intelligent de palette, rendu naturel ClassWiz, scène multi-calques (`/set`, `/step`, `/roots`, `/intersect`, `/extrema`, `/plot color|toggle|remove|solo|edit`, `/import`, `/prec`, export JSON complet), layout Pilot, thème ANSI transparent, axes fins et palette repliable v0.1.8. Les 21 tests d'origine sont préservés ; la suite compte **49 tests**.

## 5. Limites honnêtes (ce qui n'est pas répliqué — et l'architecture hybride)

* **ROM TI / émulation cycle-faithful** : les firmwares TI sont propriétaires. Unicalc ne les fournit ni ne les télécharge. `tiemu` reste l'émulateur de référence ; Unicalc le détecte, le lance détaché avec la ROM de l'utilisateur et journalise la sortie. L'*expérience* calculatrice (palette, graphes, CAS) est reproduite nativement.
* **Géométrie 3D type GeoGebra** : hors périmètre CLI fidèle. Le pont propre est **export JSON/SVG** (`/export courbe.json`, PNG/SVG/PDF Matplotlib) vers un outil externe (GeoGebra, viewer web), sans prétendre faire de la 3D dans le terminal.
* **Kitty/Sixel inline** : non réimplémentés (chaque terminal a son protocole) ; l'aperçu Braille universel + PNG exportés (affichables via `kitten icat` etc.) couvrent le besoin sans couplage.
* **Sage au démarrage** : le premier appel peut prendre 10–60 s (imports Sage) — Unicalc applique un timeout ≥ 60 s en mode Sage et l'indique dans les notes.
* **Mode Octave/Sage (`/mode`)** : envoie du code au moteur externe ; c'est un mode « puissance de confiance », comme un script que vous écrivez. Le CAS/numérique, eux, passent par la sandbox AST whitelist.
* **Timeout** : processus enfant fork + `SIGTERM`/`SIGKILL` sous Linux (fiable). Hors Linux/fork, repli best-effort documenté dans `core/timeout.py`.

## 6. Sécurité

* Aucun `eval` de texte brut : AST validée contre une whitelist (nœuds, noms, appels autorisés), namespace explicite, `__builtins__` vide.
* Rejets explicites : `__import__`, attributs (`a.b`), appels d'attributs, lambdas, compréhensions, dunders…
* Timeout dur sur les calculs symboliques lourds ; sous-processus externes toujours avec timeout + logs.


### v0.1.8

Cette version fusionne la sobriété visuelle de rulc avec la palette fonctionnelle d’Unicalc : fond transparent, couleurs ANSI du terminal, bordures fines, plot dominant avec bornes lisibles, panneaux `history`/`memory` équilibrés et palette repliable par `F6` ou `Ctrl+B`. Les boutons affichent toujours leur libellé et changent automatiquement de largeur selon la taille réelle du terminal (Caelestia/Kitty/WezTerm/Alacritty). Les repères Braille affichent les bornes et une légende compacte `●`/`○` pour les calques actifs/masqués.

### v0.1.6

Cette version ajoute l’insertion littérale au curseur, la coupure des asymptotes, les marqueurs de discontinuités, `/plot solo`, `/plot edit`, `/import`, `/prec`, la multiplication implicite, `unicalc --version`, la déduplication de `doctor` et la distinction CLI one-shot / commandes scène slash.
