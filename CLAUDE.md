# Buscador de Códigos — CLAUDE.md

## What this project is

A Python 3 desktop app for Mercado House, a Chilean retail/wholesale business. Staff use it to:

- search product codes from supplier invoices and get their barcodes;
- prepare Excel files for mass price changes and mass article creation in the **Tivendo** POS;
- download the catalog data (articles, packs, prices/ranges, suppliers) automatically from **Defontana** with Playwright.

UI: `tkinter`/`ttk`. Data: `pandas`, `numpy`, `openpyxl`. Automation: `playwright` (async API).

- **Active file:** `buscador_codigos.py`, about 7,400 lines. `APP_VERSION` near line 108 is the current release (`v176`).
- **Launcher:** `launcher.py`, built separately. It downloads the latest GitHub release ZIP into `%LOCALAPPDATA%\BuscadorCodigos\versions\<tag>` and runs it.
- Historical versions live as git tags/releases (`v138` … `v176`), not as files.
- `AGENTS.md` holds Codex's instructions and a detailed release and incident log. Read it before touching login, downloads, the launcher or a release.

---

## Map of `buscador_codigos.py`

Line numbers are approximate; use them to jump, then grep.

| Lines | Content |
|-------|---------|
| 1–250 | Version history docstring, regexes, constants, ttk styles (`_configure_ui`, `_configure_home_ui`), UI helpers (`_paste_text_column`, `_page_heading`, `_wizard_steps`) |
| 250–440 | `_LOAD_DATA_CACHE`, `SEED_EMPRESAS` (supplier seed) |
| 444–680 | Paths, prefs, credentials, last-load records, base-DB cache helpers, window geometry |
| 683–1830 | **Defontana/Tivendo automation**: exceptions, `_auto_log`, browser launch, portal login, POS/ERP navigation, source downloads, supplier category export |
| 1830–2750 | Supplier persistence, Excel parsing, `load_data`, code parsing, `transform_export`, search engine, packs and price-range loaders |
| 2747–3320 | Mini-games (`SnakeGame`/`SnakePanel`, `MemoryPanel`, `PongRound`, `InvadersRound`, `ArcadeActionPanel`, `GamesWindow`) opened from the home screen's «Aburrido» button |
| 3323 | `StartView` — home screen |
| 3534 | `SearchView` — code search |
| 4518 | `AutoBuildDBWindow` — Excel→base conversion progress dialog |
| 4622 | `RootApp` — root window, shared state, source updates, view switching |
| 5165–5243 | Price helpers (`clean_price`, `normalizar_cantidad_rango`, `preparar_fila_precio`) |
| 5243 | `TivendoWindow` — mass price change wizard |
| 6199–6316 | Article-numbering helpers |
| 6316 | `TivendoIngresoMasivoArticulosWindow` — mass article creation wizard |
| 7391 | `check_installation`, `main` |

---

## Architecture

```
RootApp (tk.Tk)
├── StartView        — 3 tasks + «Datos cargados» (4 data sources)
├── SearchView       — product code search
├── TivendoWindow    — (ttk.Frame) mass price changes wizard
├── TivendoIngresoMasivoArticulosWindow — (ttk.Frame) mass article creation wizard
├── AutoBuildDBWindow — (Toplevel) Excel→base transform progress
└── GamesWindow      — (Toplevel) mini-games
```

Views are swapped by destroying the current frame (`RootApp._clear`) and creating the next one in the same root window. `RootApp` holds the shared state: the article list path, loaded DataFrames, packs and ranges, and window geometry.

### StartView
- Tasks: **Buscar códigos**, **Cambios masivos de precios**, **Ingreso masivo de artículos**.
- «Datos cargados» lists the four `DATA_SOURCES` (`articulos`, `packs`, `precios`, `proveedores`). Each has its date, «Elegir archivo» (manual file) and «Actualizar» (automatic download).
- Checkboxes select sources for «Actualizar todos los datos». A batch uses one browser session, applies each successful source independently and can be cancelled.
- «⚙ Configuración» edits the Defontana access used by downloads.

### SearchView
- Multi-code input (one per line or comma-separated).
- Options: exact match, barcode, Tivendo code (`identificador`), pack code (with fallback to pack matches).
- Supplier combobox with live filtering (`_filter_combobox_choices`).
- Results in a `ttk.Treeview` with packs and price-range columns and an inline packs accordion.
- Copy barcodes, names and not-found codes; CSV export; right-click menu.
- Ranking comes from `_score_results` (exact > starts-with > token > contains in code > name > barcode), with an inverted index (`_build_search_index`) and difflib suggestions (`_find_fuzzy_suggestions`).

### TivendoWindow — mass price changes
- **A:** uses the saved article list. Entering the wizard never downloads anything.
- **B:** independent single-column paste boxes, centered, sharing one vertical scrollbar:
  - columns: Barras internas | Rango inicial 1 | Rango final 1 | Precios 1;
  - optional range 2: Rango inicial 2 | Rango final 2 | Precios 2;
  - range 1 is always required; quantities are > 0 and ≤ 1000 (`0,001` allowed);
  - Ctrl+V pastes from the cursor row and keeps empty rows; Enter moves down; Ctrl+A selects the column;
  - multi-column clipboard content is rejected. There is deliberately no whole-table paste.
- **C:** editable preview, then export of the Tivendo Excel with exactly 7 columns: `Código, RangoInicial1, RangoFinal1, Precio1, RangoInicial2, RangoFinal2, Precio2`.

### TivendoIngresoMasivoArticulosWindow — mass article creation
- **Step 1:** initial identifier (e.g. `A020267`) and supplier.
- **Step 2:** paste Nombre, Precio, CodBarraInt and CodBarraExt.
- **Step 3:** preview and generate the Excel.
- Codes are validated against the catalog and auto-incremented with `incrementar_codigo_identificador`, `buscar_siguiente_codigo_disponible` and `calcular_secuencia_articulos`.

---

## Data loading and caches

`load_data(path)` resolves the article list in this order: in-memory `_LOAD_DATA_CACHE` → disk pickle and meta, keyed by path and mtime → reading Excel/CSV and normalizing it. It adds helper columns (`_codigo_lc`, `_codigo_ws`, `_nombre_lc`, `_codigo_tokens`, `_codigo_tokens_norm`, …).

Packs and price ranges use `_load_cached_side_data` with their own pkl and meta pairs.

| File | Location | Purpose |
|------|----------|---------|
| `buscador_prefs.json` | app dir (`HERE`) | last dir, geometry, search options |
| `empresas.json` | `APP_DATA_DIR` (legacy fallback: app dir) | suppliers `{"id": "name"}` |
| `credenciales_auto.json` | `APP_DATA_DIR` | Defontana user/password (**plain text**) |
| `ultima_carga_automatica.json` | `APP_DATA_DIR` | per-source file and date of last load |
| `auto_downloads/`, `diagnosticos_auto/` | `APP_DATA_DIR` | downloaded sources, automation logs |
| `base_codigos_cache.pkl` + `_meta.json` | `CACHE_DIR` | article DataFrame |
| `packs_cache.*`, `ranges_cache.*` | `CACHE_DIR` | packs and ranges |
| `bases_generadas/MH_TMP_BASE_<stem>.xlsx` | `CACHE_DIR` | output of `AutoBuildDBWindow` |

`APP_DATA_DIR` = `%LOCALAPPDATA%\BuscadorCodigos`; `CACHE_DIR` = `APP_DATA_DIR\.cache`.

---

## Automation rules (Defontana)

- Login goes through `DEFONTANA_LOGIN_URL` (`https://portal.defontana.com/login`). **Never restore the old Tivendo login URL.**
- **Never run a real-account login** or read the saved credentials for testing, unless the user explicitly authorizes it. Test with mocks or the offline headless-browser tests.
- An unconfirmed result after «Confirmar», or an account-verification screen, stops retries without clearing the saved password. Only an explicit rejection raises `TivendoLoginError`; the name is historical.
- Reuse already-open pages and sessions. Register download listeners before clicking Exportar. Clean up listeners and tasks on success, error and cancellation.
- Never replace existing data with an invalid downloaded workbook.

---

## Threading

Heavy I/O (Excel loads, DB build, Playwright downloads) runs in `threading.Thread(daemon=True)`; Playwright runs its own asyncio loop there. Results return to the UI with `root.after(0, callback)`. **Never touch tkinter widgets from a worker thread.**

---

## Tests

Use the build venv (`build/venv-v176/Scripts/python.exe`, Python 3.13.17); plain `python` may lack the dependencies. The headless suite takes about 6 s and opens no windows, browsers or network connections:

```
python -m unittest tools.test_price_ranges_paste tools.test_price_changes tools.test_bulk_workflows.SecuenciaTests tools.test_bulk_workflows.DescargaTests tools.test_defontana_login tools.test_source_navigation tools.test_source_update_control tools.test_launcher tools.test_snake_game tools.test_provider_sync tools.test_credentials_settings tools.test_installation_check
```

- `tools.test_bulk_workflows.InterfazTests` opens windows. Run it only for a visual check.
- `tools.test_auto_source_browser` and `tools.test_auto_defontana_login_browser` use an isolated headless browser with all requests intercepted (no network, no credentials).
- Run `tools.test_launcher` before any change to `launcher.py`.

---

## Build and release

- Each version has a `BuscadorCodigos-vNNN.spec`. It is a PyInstaller **onedir** build (exe + `_internal/`), zipped for the GitHub release. `BuscadorCodigosLauncher.spec` builds the launcher.
- v176 builds from `build/venv-v176` with hashes pinned in `requirements-build-v176.lock`; see `docs/compilacion-v176.md`.
- `tools/prepare_vNNN_release.py` and `tools/publish_vNNN_release.py` are per-release scripts.
- `--check-installation <new.json>` verifies the packaged imports and an Excel round trip without UI, network or credentials.
- Before publishing:
  - test the real ZIP with launcher 1.0 and 1.1, both with an existing installation and with none;
  - upload it as a draft release first;
  - publish only the exact EXE the user tested.
- Defender has quarantined some builds (v170, v171, v175). Never restore, run or publish a blocked build, change antivirus exclusions, or make cosmetic binary variants to get a clean scan. See `docs/incidente-defender-v175.md`.
- Publishing releases and creating tags are outward-facing: confirm with the user first. Pushing finished work to `master` is part of the normal workflow (see Git).

---

## Git and working alongside Codex

The user alternates between Claude Code and Codex on this same project. **`origin/master` on GitHub is the single source of truth**: whatever is not pushed there does not exist for the other agent. Both agents follow the same protocol (also in `AGENTS.md`).

**`ESTADO_PROYECTO.md` (repo root) is the shared progress log.** It has three parts: «Ahora mismo» (published version, code version, work in progress, agreed next step), «Pendientes e ideas», and «Bitácora» (newest entry first). It is written in Spanish for the user.

**When the user says "baja la última versión" (or starts a session):**
1. `git status`. If there are uncommitted changes, stop and tell the user what they are. Never discard, stash-drop or overwrite them; they may be the other agent's unfinished work.
2. Save the current commit (`OLD=$(git rev-parse HEAD)`), then `git fetch --all --tags --prune`, `git switch master` and `git pull --ff-only`.
3. Read `ESTADO_PROYECTO.md`, then `git log --format='%h %ad %an %s' --date=short $OLD..HEAD` and `git diff --stat $OLD..HEAD`.
4. Give the user a short summary in Spanish:
   - current version and last commit;
   - what changed since the last sync, and which agent did it;
   - what is in progress or pending;
   - the agreed next step.

   If a commit is missing from the Bitácora, say so and summarize it from the commit itself.

**When a task is finished:**
1. Run the headless tests (see Tests).
2. Update `ESTADO_PROYECTO.md`:
   - add a Bitácora entry at the top: date · Claude · short commit, then what was done and why, the tests and their result, and what is pending;
   - refresh «Ahora mismo»;
   - add or remove items in «Pendientes e ideas».
3. Commit the change and `ESTADO_PROYECTO.md` together on `master`, with a clear message saying what changed and why. In the Bitácora, write «(este commit)» as the hash.
4. `git push origin master` right away, so the other agent can pull it.
5. If the push is rejected, run `git pull --rebase`. If that conflicts, stop and ask the user.
6. If the user stops mid-task, still commit and push the work in progress, with «En curso» in «Ahora mismo» describing exactly where it stopped. If the code is not in a working state, ask the user before pushing it.

**Rules:**
- Never force-push `master` or rewrite its history.
- A short branch is fine for an experiment, but merge it into `master` and push before handing the work back.
- Old `codex/*` branches are historical; new work goes to `master`.
- Tags, GitHub releases and deletions of branches, tags or releases still need explicit user confirmation.
- `buscador_codigos_experimento_acordeon.py` is an old, untracked experiment. Ignore it unless asked.

---

## What NOT to do

- Don't read the whole source file each session. Use the map above, grep, and read only the relevant ranges.
- Don't create `buscador_codigos_vNN.py` copies; use tags/releases.
- Keep each cache's `.pkl` and `_meta.json` in sync.
- `ConvertView` and `ProvidersView` were removed. Conversion lives in `AutoBuildDBWindow`/`transform_export`, and suppliers are managed through the «Proveedores» data source.
- When bumping the version, update `APP_VERSION`, add the new `.spec`, and keep `README.md` / `AGENTS.md` consistent.
