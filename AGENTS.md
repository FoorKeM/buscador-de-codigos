# Buscador de Códigos — AGENTS.md

## What this project is

A Python 3 desktop app (`tkinter`/`ttk`, `pandas`, `openpyxl`, Playwright) for a Chilean retail/wholesale business. Staff use it to search product codes and to prepare mass price changes and mass article creation for the **Tivendo** POS.

**`CLAUDE.md` is the shared technical guide**: code map, screens, data files, tests, build and release. Read it first; it applies to Codex too. This file adds the Git protocol and the detailed incident and release log.

## Code map

| Module | Content |
|--------|---------|
| `buscador_codigos.py` | Entry point only: `main` and `check_installation`. PyInstaller builds from it. |
| `buscador/config.py` | `APP_VERSION`, Defontana URLs, window sizes and **every path** |
| `buscador/storage.py` | JSON files: preferences, Defontana access, last loads, suppliers |
| `buscador/text.py` | Shared text/code normalization |
| `buscador/sources.py` | `DATA_SOURCES`, one reader per source (`READERS`), `read` (always parses) and `load` (cached) |
| `buscador/cache.py` | Memory + disk cache shared by all sources |
| `buscador/articles.py` | **The only** article-list reader, article numbering, mass-creation row |
| `buscador/packs.py`, `price_ranges.py`, `suppliers.py` | Readers of the other three sources |
| `buscador/search.py` | Search engine (`Catalog`), no UI |
| `buscador/prices.py`, `pasted.py` | Price/range validation; parsing of what is pasted from Excel |
| `buscador/defontana.py` | Playwright automation: login, navigation, downloads |
| `buscador/games.py` | Mini-games opened from «Aburrido» |
| `buscador/ui/theme.py`, `widgets.py` | Styles; shared dialogs, progress, cell editor, `run_in_background`, `WizardView` |
| `buscador/ui/app.py` | `RootApp`: shared state, view switching, search loading, source updates |
| `buscador/ui/home.py`, `search_view.py`, `price_changes.py`, `article_creation.py`, `credentials.py` | One file per screen |

- `ui/` depends on the data modules, never the reverse. Data modules do not import `tkinter`.
- Use module access for shared state (`config.PREF_PATH`, `storage.load_prefs()`), not `from … import NAME`: tests patch it at the owning module.
- Before writing a helper, check `text.py`, `widgets.py` and `sources.py`. Do not add a second reader, cache, dialog or progress window.
- When a reader returns something different, raise its number in `cache.VERSIONS`.
- Do not name an attribute like a tkinter internal one (`_name`, `_root`, `_w`…).

Tests (with `build/venv-v176/Scripts/python.exe`):

```
python -m unittest tools.test_search tools.test_price_ranges_paste tools.test_price_changes tools.test_bulk_workflows.SecuenciaTests tools.test_bulk_workflows.DescargaTests tools.test_defontana_login tools.test_defontana_portal tools.test_source_navigation tools.test_source_update_control tools.test_launcher tools.test_snake_game tools.test_provider_sync tools.test_credentials_settings tools.test_installation_check
```

---

## Downloads and login: history and rules

Names in this log may refer to the single file used until v176. The automation now lives in `buscador/defontana.py`, with the same function names.

The supplier row downloads the Categorías workbook from ERP Digital or imports the same workbook manually. Both validate the workbook and replace the supplier list in `empresas.json` by ID without merging the seed. Automatic downloads are temporary.

Automatic-download navigation must reuse an already-open page from the same
session once its expected host and visible work menu are ready, including pages
opened during a previous attempt. While that module loads, avoid reopening its
portal card. A login page is not a ready module and must not block reopening it.
POS export progress names the current step, and failed-source details remain
visible while other sources continue. Diagnostic log lines include timestamp,
app version and process ID. Log locations omit queries and OAuth fragments, and
diagnostics read control labels rather than credential fields.

Local v175 changes the authentication entry point to
`https://portal.defontana.com/login`, using its labelled email/password fields
and Confirmar button. The portal dashboard must show module controls before
authentication is considered successful. Do not restore the Tivendo login URL:
the user reports its authentication is failing and explicitly forbids live
login attempts, including attempts with saved credentials. Test with mocks or
an offline, isolated headless browser whose requests are fulfilled locally.
Reuse a portal session that redirects to the dashboard while the form loads.
After clicking Confirmar, an unconfirmed result or account verification must
stop automatic retries without clearing the saved password. Only an explicit
credential rejection uses TivendoLoginError (retained internal error name).
The same stop rule applies when company selection includes suppliers; that
fallback must not submit credentials again. Source-download retries remain.
`tools.test_defontana_login` and `tools.test_auto_defontana_login_browser` cover
these paths without real credentials. The latter sets the browser offline and
blocks service workers, in addition to intercepting all page requests.
Local v175 validation: 119 unit tests and seven offline browser scenarios
passed. No real-account login was attempted and no saved credentials were
read for testing. The executable matched the final source; a custom Defender
scan recorded zero v175 detections (not a runtime safety guarantee). Its SHA-256
is `cf04fd3ca4d054c99bbcf06bb919e212f5c1ae8fbbca285693c4f084dbbe2c6a`.
This build is local for user testing; v174 remains the published release.
The user subsequently reported Defender quarantining v175 on 2026-11-20.
Local records confirm Trojan:Win32/Bearfoos.A!ml (ThreatID 2147731250) during
execution, followed by successful remediation; the distribution EXE is absent.
The initial clean custom scan did not predict that detection. Do not restore,
execute or publish the blocked build, change antivirus exclusions, or generate
cosmetic binary variants to get a clean scan. No real login attempts are
authorized. See `docs/incidente-defender-v175.md` for the read-only comparison
and evidence; the underlying cause and any false-positive determination remain
unconfirmed.

The user explicitly authorized installing official Python 3.13.17 as a build
tool under `build/toolchain-v176`, without replacing the existing Python or
changing Defender. Local v176 keeps the portal-login implementation and builds
in the independent `build/venv-v176` environment. Installer SHA-256 and PSF
Authenticode signature were checked, and all 17 package artifacts were checked
against PyPI. `requirements-build-v176.lock` fixes their versions and hashes.
This is a clean toolchain build, not a restoration of the quarantined v175.
The app still ships as one onedir package for the existing launcher.
`--check-installation <new-json-path>` verifies imports and an in-memory Excel
round trip before RootApp is constructed. It does not start a browser, create
windows, read credentials or connect to services. Tests cover this entry point.
The v176 source passed 121 unit tests and seven offline browser login scenarios
on Python 3.13.17; the compiled EXE also completed that hidden installation check.
The post-execution Defender query recorded zero v176 detections and the EXE
remained present with SHA-256
`0eef8d9d721b38edd5be782c1432a085045b54600faf58c27f7412888d062f31`.
This does not settle the v175 classification or guarantee later detections.
Keep real-account login testing pending unless the user authorizes it.
The user subsequently confirmed v176 works correctly and authorized its
official publication. Release that exact tested EXE; do not rebuild it during
publication. Verify the full ZIP with launcher 1.0 and 1.1, both with an existing
v174 installation and with the old executable absent, before publishing.

The user confirmed the local v173 article fix worked on the first attempt.
Local v174 applies phase diagnostics and incomplete-screen recovery to prices
and suppliers as well. Packs shares the article helper; test both sections.
Prices reuse an open report, reload an incomplete form once, and wait for its
configured list options. Keep listening for downloads on the original page
while handling an export popup: confirmation may download on either page.
Register listeners before clicking Exportar, wait for the download to finish
before closing export popups, and remove listeners/cancel confirmation tasks
on success, error and cancellation.
Supplier recovery also reloads when the master is open but Categorías is
missing; do not reload after cancellation or replace data with an invalid Excel.
`tools.test_source_navigation` covers these cases without UI. The optional
`python -m tools.test_auto_source_browser` uses an isolated headless Edge and
intercepts all requests with synthetic pages/workbooks; it never signs in.
Local v174 validation: 107 headless unit tests passed, plus four synthetic price
export flows and the supplier iframe/Excel flow in headless Edge. The packaged
code matched the final source. A Defender custom scan recorded zero detections
for that distribution. The user subsequently confirmed all four real-account
updates worked correctly and authorized publishing v174. A custom scan alone
does not establish runtime Defender behavior. Executable SHA-256:
`7c897e43ddddde7331fb25443cf1f84cff6eb0250ff5e27362b6e16d7249ee0d`.

---

## Launcher recovery and release checks

The launcher is a separate executable built from `launcher.py`. Its
`launcher_state.json` records a version tag. A saved tag does not prove that the
application executable still exists.

The 2026-11-11 incident exposed a launcher 1.0 defect. When the saved tag matched
the latest release but the local executable was absent, it skipped downloading
and showed «Sin versión disponible». This behavior was reproduced. The initial
cause of the affected users' missing files was not established.

- Launcher 1.1 downloads when the release tag changes **or** the local executable
  is missing. Preserve both conditions.
- Release v167 recovered existing launcher 1.0 installations by presenting a new
  release tag. This was tested with the original launcher from commit
  `d4e0a62`, including an absent installation and a directory containing only
  `_internal`.
- An application ZIP does not replace the user's launcher executable. Distinguish
  recovery through a newer release from upgrading the launcher itself.
- Before a launcher change, run `python -m unittest tools.test_launcher`. It
  covers first launch, missing or incomplete local installations, recovery through
  a newer release, normal updates, reuse of an installed version, and offline use.
  Use temporary directories and mocked UI so staff can keep working.
- Before publication, test the actual ZIP with the distributed launcher's
  installation function in a temporary directory. Check that the packaged code
  matches the release source and that the existing launcher detects the release.
- Upload and verify the complete application ZIP in a draft release before
  making it the latest public release. Prefer recovery through the usual access
  point over asking staff to delete configuration files.
- On 2026-11-12 Defender quarantined the local v170 executable as
  `Trojan:Win32/Bearfoos.A!ml`. This has not been confirmed as a false positive.
  The 566 PyInstaller package files matched the official 6.22.3 Windows wheel,
  and a Defender scan of v170's `_internal` directory reported no additional
  detections. Keep this distinct from an approval of the blocked executable.
  At the user's explicit request, local v171 was built with the UI changes.
  Its source matched the packaged code, all 96 automated tests passed, and a
  complete Defender custom scan reported zero detections for its distribution
  directory. The v171 executable's SHA-256 is
  `57c5b75f1c486be5fe4a5c2f4f016ad5e907e6fa89d7408b2c0152b6b42a4c91`.
  These results apply to that build and do not reclassify the v170 detection.
  The user subsequently reported Defender blocking v171 as well. Defender
  records include its executable and a process. The clean custom scan did not
  predict that later detection.
  Local v172 removes the separate credential-checking browser sessions, the
  Mercado House account setup, and automatic startup prompts. Its settings
  button edits the existing Tivendo access, which is used during data updates.
  It retains the article-navigation repair and retry/cancel controls.
  All 88 tests passed and a custom scan reported zero v172 detections. Its
  executable SHA-256 is
  `95d5ae2935169db06b5fb15486abea33196954221f2da45deba2ec513cf8f00a`.
  Runtime behavior with Defender remains to be confirmed by the user. Do not
  declare this incident resolved solely from another clean custom scan.
  Record the security review and scan results before declaring a replacement safe.

---

## Git and working alongside Claude Code

The user alternates between Codex and Claude Code on this same project. **`origin/master` on GitHub is the single source of truth**: whatever is not pushed there does not exist for the other agent. Claude Code follows the same protocol (see `CLAUDE.md`).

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
1. Run the headless tests.
2. Update `ESTADO_PROYECTO.md`:
   - add a Bitácora entry at the top: date · Codex · short commit, then what was done and why, the tests and their result, and what is pending;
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
- `CLAUDE.md` is Claude Code's guide to the same codebase. When architecture changes, keep it and this file consistent.

