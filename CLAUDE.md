# Buscador de Códigos — CLAUDE.md

## What this project is

A Python 3 desktop app for Mercado House, a Chilean retail/wholesale business. Staff use it to:

- search product codes from supplier invoices and get their barcodes;
- prepare Excel files for mass price changes and mass article creation in the **Tivendo** POS;
- download the catalog data (articles, packs, prices/ranges, suppliers) automatically from **Defontana** with Playwright.

UI: `tkinter`/`ttk`. Data: `pandas`, `numpy`, `openpyxl`. Automation: `playwright` (async API).

- **Code:** the `buscador/` package. `buscador_codigos.py` is only the entry point. The version is `APP_VERSION` in `buscador/config.py`.
- **Launcher:** `launcher.py`, built separately. It downloads the latest GitHub release ZIP into `%LOCALAPPDATA%\BuscadorCodigos\versions\<tag>` and runs it.
- Historical versions live as git tags/releases (`v138` … `v181`), not as files.
- `AGENTS.md` holds Codex's instructions and a detailed release and incident log. Read it before touching login, downloads, the launcher or a release.

---

## Map of the code

| Module | Content |
|--------|---------|
| `buscador_codigos.py` | Entry point only: `main` and `check_installation`. PyInstaller builds from it. |
| `buscador/config.py` | `APP_VERSION`, Defontana URLs, window sizes and **every path** |
| `buscador/storage.py` | JSON files: preferences, Defontana access, last loads, suppliers |
| `buscador/protection.py` | Windows encryption (DPAPI) of the saved password |
| `buscador/text.py` | Shared text/code normalization |
| `buscador/sources.py` | `DATA_SOURCES`, one reader per source (`READERS`), `read` (always parses) and `load` (cached) |
| `buscador/cache.py` | Memory + disk cache shared by all sources |
| `buscador/articles.py` | **The only** article-list reader, article numbering, mass-creation row |
| `buscador/packs.py`, `price_ranges.py`, `suppliers.py` | Readers of the other three sources |
| `buscador/search.py` | Search engine (`Catalog`), no UI |
| `buscador/prices.py`, `pasted.py` | Price/range validation; parsing of what is pasted from Excel |
| `buscador/defontana.py` | Playwright automation: login, navigation, downloads |
| `buscador/games.py` | Mini-games opened from «Aburrido» |
| `buscador/ui/theme.py`, `widgets.py` | Styles; shared dialogs (`ask_choice` for questions with own buttons), progress, cell editor, `run_in_background`, `WizardView` |
| `buscador/ui/app.py` | `RootApp`: shared state, view switching, search loading, source updates |
| `buscador/ui/home.py`, `search_view.py`, `price_changes.py`, `article_creation.py`, `credentials.py` | One file per screen |

Rules that keep it tidy:

- `ui/` depends on the data modules, never the reverse. Data modules do not import `tkinter`.
- Use module access for shared state (`config.PREF_PATH`, `storage.load_prefs()`), not `from … import NAME`: tests patch it at the owning module.
- Before writing a helper, check `text.py`, `widgets.py` and `sources.py`. Do not add a second reader, cache, dialog or progress window.
- When a reader returns something different, raise its number in `cache.VERSIONS`.
- Do not name an attribute like a tkinter internal one (`_name`, `_root`, `_w`…).

---

## Architecture

```
RootApp (tk.Tk)
├── StartView             — 3 tasks + «Datos cargados» (4 data sources)
├── SearchView            — product code search
├── PriceChangesView      — (WizardView) mass price changes
├── ArticleCreationView   — (WizardView) mass article creation
├── ProgressDialog / UpdateDialog — loading and download progress
└── GamesWindow           — mini-games
```

`RootApp` swaps views by destroying the current frame and creating the next one. It holds `source_paths` (file in use for articles, packs and prices) and the prepared search catalog; the parsed data lives in `cache.py`.

### StartView
- Tasks: **Buscar códigos**, **Cambios masivos de precios**, **Ingreso masivo de artículos**.
- «Datos cargados» lists the four `DATA_SOURCES`. Each has its date, «Elegir archivo» and «Actualizar».
- «Actualizar todos los datos» uses one browser session, applies each successful source independently (`RootApp.run_source_job`) and can be cancelled.
- «⚙ Configuración» edits the Defontana access.

### SearchView
- Multi-code input, one per line. Options: exact match, barcode, Tivendo code, pack code.
- `Catalog.search` ranks matches with the constants at the top of `search.py`. An exact article always wins over a pack; the supplier filter applies to every step.
- At most 500 rows, trimmed only from the codes with most matches so that every code shows up.
- Window shortcuts are bound on entry and removed in `destroy`.

### PriceChangesView
- **1:** uses the saved article list. Entering the wizard never downloads anything.
- **2:** independent single-column paste boxes with one shared vertical scrollbar:
  - Barras internas | Rango inicial 1 | Rango final 1 | Precios 1, and optional range 2;
  - range 1 is always required; quantities are > 0 and ≤ 1000 (`0,001` allowed);
  - Ctrl+V pastes from the cursor row and keeps empty rows; Enter moves down; Ctrl+A selects the column;
  - multi-column clipboard content is rejected. There is deliberately no whole-table paste.
- **3:** editable preview (`rows` is the source of truth, the table only shows it), then export of the Tivendo Excel with exactly 7 columns: `COLUMNAS_TIVENDO`. If the filter hides rows, `export` asks whether to save all or only the visible ones.

### ArticleCreationView
- **1:** article list, initial code (A + 6 digits) and optional category.
- **2:** paste Nombre, Precio, Barra interna and Cód. proveedor (a whole table is allowed here).
- **3:** editable preview and Excel with `COLUMNAS_INGRESO`. Tivendo requires at least two rows.

---

## Data loading and caches

`sources.load(key, path)` returns the parsed file: memory → disk pickle → reading it. The key is path, mtime, size and `cache.VERSIONS`. A valid download is stored in the cache when applied, so it is never read twice.

| File | Location | Purpose |
|------|----------|---------|
| `buscador_prefs.json` | `APP_DATA_DIR` (legacy fallback: app dir) | last dir, geometry, selected sources |
| `empresas.json` | `APP_DATA_DIR` (legacy fallback: app dir) | suppliers `{"id": "name"}` |
| `credenciales_auto.json` | `APP_DATA_DIR` | Defontana user and password; the password is encrypted in `password_cifrada` (DPAPI, `protection.py`). Until v178 it was plain text in `password`; `RootApp` converts it on start |
| `ultima_carga_automatica.json` | `APP_DATA_DIR` | per-source file and date of last load |
| `auto_downloads/`, `diagnosticos_auto/` | `APP_DATA_DIR` | downloaded sources, automation logs. `storage.remove_old_downloads` keeps the file in use and one backup per source |
| `fuente_<source>.pkl` | `CACHE_DIR` | cached articles, packs and prices |

`APP_DATA_DIR` = `%LOCALAPPDATA%\BuscadorCodigos`; `CACHE_DIR` = `APP_DATA_DIR\.cache`. The files `base_codigos_cache*`, `packs_cache*`, `ranges_cache*` and `bases_generadas/` belong to v176 and earlier.

---

## Automation rules (Defontana)

- Login goes through `DEFONTANA_LOGIN_URL` (`https://portal.defontana.com/login`). **Never restore the old Tivendo login URL.**
- **Never run a real-account login** or read the saved credentials for testing, unless the user explicitly authorizes it. Test with mocks or the offline headless-browser tests.
- An unconfirmed result after «Confirmar», or an account-verification screen, stops retries without clearing the saved password. Only an explicit rejection raises `TivendoLoginError`; the name is historical.
- Punto de Ventas and the ERP download at the same time, each in its own tab (`download_module`). Wrap any click or tab opening/closing that can overlap with the other module in `_auto_tab_turn()`: the browser loses clicks while another tab opens. Never hold that turn while waiting for a file.
- Reuse already-open pages and sessions. Register download listeners before clicking Exportar. Clean up listeners and tasks on success, error and cancellation.
- Never replace existing data with an invalid downloaded workbook.
- The ERP redirects to `/PaginaNoEncontrada` any screen missing from the menu of that user. Suppliers therefore try every route in `ERP_ARTICULOS_RUTAS` plus the «Artículos» links of the menu. It also goes back to `#/Home` by itself shortly after starting, discarding the screen just opened: `_auto_wait_erp_home` waits for it and `_auto_keep_erp_route` opens the screen again. Open ERP screens by route, not through the menu: its texts repeat (for example «Lista de Precios») and get covered.

---

## Threading

Heavy work goes through `widgets.run_in_background(widget, work, done)`: `work` runs in a thread and `done(result, error)` runs in the UI. **Never touch tkinter widgets from `work`.** Playwright runs its own asyncio loop there.

---

## Tests

Use the build venv (`build/venv-v176/Scripts/python.exe`, Python 3.13.17); plain `python` may lack the dependencies. `tools/__init__.py` points `LOCALAPPDATA` to a temporary folder, so tests never touch the user's data. They use hidden windows and no browser or network:

```
python -m unittest tools.test_search tools.test_price_ranges_paste tools.test_price_changes tools.test_bulk_workflows.SecuenciaTests tools.test_bulk_workflows.DescargaTests tools.test_defontana_login tools.test_defontana_portal tools.test_source_navigation tools.test_source_update_control tools.test_launcher tools.test_snake_game tools.test_provider_sync tools.test_credentials_settings tools.test_installation_check
```

It takes about 40 s; run several modules in parallel processes to finish sooner.

- `tools.test_bulk_workflows.InterfazTests` opens windows off screen to check sizes and visibility.
- `python -m tools.test_auto_parallel_browser` (full update), `tools.test_auto_source_browser`, `tools.test_auto_defontana_login_browser` and `tools.test_auto_sales_navigation` use an isolated headless Edge with all requests intercepted (no network, no credentials).
- Run `tools.test_launcher` before any change to `launcher.py`.

---

## Build and release

- Each version has a `BuscadorCodigos-vNNN.spec`; only the current one is kept (older ones are in the Git history). It is a PyInstaller **onedir** build (exe + `_internal/`), zipped for the GitHub release. `BuscadorCodigosLauncher.spec` builds the launcher.
- v176 and later build from `build/venv-v176` with hashes pinned in `requirements-build-v176.lock`; see `docs/compilacion-v176.md` and `docs/compilacion-v177.md`.
- `tools/prepare_vNNN_release.py` and `tools/publish_vNNN_release.py` are per-release scripts. Since v177, the prepare script compares the packaged code with `buscador_codigos.py` and every module of `buscador/`; copy that one for new versions.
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

- Don't read the whole project each session. Use the map above, grep, and read only what you need.
- Don't put code back into `buscador_codigos.py` or create `buscador_codigos_vNN.py` copies; use tags/releases.
- When bumping the version, update `APP_VERSION` in `buscador/config.py`, add the new `.spec`, and keep `README.md` / `AGENTS.md` consistent.
