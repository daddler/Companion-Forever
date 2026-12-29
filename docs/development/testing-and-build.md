# Testing and building

## Commands

```bash
pip install -r requirements.txt   # install dependencies
python app.py                     # run the app
```

Tests live in `tests/` and run with pytest (`pip install -r
requirements-dev.txt && python -m pytest tests/ -q`). They cover the
framework-agnostic parts — config, installer, Lua/sync parsing, the
analyzer and its academy evaluation, the replay reconstruction, the
navigation registry and the Raid Center's `RaidContext` projection
(`test_raid_context.py`, Qt-free like the module it covers) — plus
`RaidDataService`'s live/archive/replay state machine and the live-update
wiring in `tests/test_live_updates.py` (the
update watch, the schedule sync's adaptive interval and change reporting,
and the one `state_changed` the sync cycle makes of it — the last of
those calls the real `_run_sync_worker()` on a `SimpleNamespace` rather
than building a `CompanionManager`), both of which need PySide6 and httpx
and `importorskip` themselves away when missing.

About thirty files **do** build widgets, all `importorskip("PySide6")`
and all running under `QT_QPA_PLATFORM=offscreen` — among them
`test_overlay_window.py`, `test_accent_follows.py`,
`test_appearance_section.py`, `test_theme_connections.py`,
`test_update_visibility.py`, and since 4.0 `test_raid_center.py`,
`test_archive_browser.py` and `test_last_pull_card.py`. They exist
because the defects they cover are invisible to every non-visual test —
a colour that silently stops following the accent, a control that's
simply not there, a `lambda` that keeps a widget alive forever, a
segfault with no Python traceback, a perspective change that quietly
loses the pull it was showing, and a header that clips its own buttons
at 1280 px. The last of those is checked as a number rather than as a
picture: `page.header.minimumSizeHint().width() <= page.header.width()`
at 1440×900, 1366×768, 1280×720 and the minimum size. Needs the Qt system libraries
(`libegl1`, `libgl1`, `libxkbcommon-x11-0`, `libxcb-cursor0` and friends)
— without them PySide6 fails to import and those files skip themselves.
There is no linter or formatter configured.

## Building distributables

```bash
./scripts/build_linux.sh          # PyInstaller build -> dist/WeintCompanion
./scripts/build_appimage.sh       # wraps the Linux build into an AppImage (requires linuxdeploy)
./scripts/build_windows.ps1       # PyInstaller + Inno Setup -> dist/WeintCompanion-Setup.exe
./scripts/build_macos.sh          # (on a Mac) PyInstaller BUNDLE -> dist/WeintCompanion-macOS.dmg
```

CI (`.github/workflows/build.yml`) builds Linux (AppImage), Windows
(Inno Setup installer) and macOS (`.dmg`, Apple Silicon) on every `v*`
tag push or manual dispatch and publishes a GitHub Release **with all
three or not at all** (`needs` plus `fail_on_unmatched_files: true`).

**macOS is a race, not a job.** GitHub regularly has no free Apple
Silicon runner; the job then waits 15 minutes and is cancelled without
running a step (almost every second release between 1.6.0 and 1.9.0).
`scripts/mac_build.py` therefore starts `.github/workflows/macos.yml` on
several runner kinds at once (Apple Silicon and Intel are separate
pools), takes the first finished build, cancels the rest and restarts
whoever got no runner, for up to 5.5 hours. A build that really fails is
tried twice per kind, then the release fails. Intel runners build the
same arm64 app: `scripts/macos_arm64_packages.sh` merges the packages
that ship per architecture, `target_arch="arm64"` in the spec picks the
arm64 half. `scripts/check_macos_app.sh` checks every binary and library
reference and the signature; the start test only runs on Apple Silicon.
`macos.yml` can only be dispatched once it is on `main`.
Dispatching `build.yml` with `probe=true` builds all three and publishes
nothing.

The Mac build is **ad-hoc signed, not notarized** (no Apple developer
account): the first launch needs right-click → *Öffnen* (or *Systemein-
stellungen → Datenschutz & Sicherheit → Trotzdem öffnen*). Self-updates
afterwards don't hit Gatekeeper again — `packaging/macos/updater.sh`
swaps the bundle from the downloaded `.dmg` and strips quarantine. UPX is
off everywhere: on macOS it breaks the signature, on Windows it makes
antivirus scanners quarantine the unsigned build. `WeintCompanion.spec` is the PyInstaller
spec (entry point `app.py`, bundles `assets/`, `resources/icons`, and the
Linux updater script; also lists `CHANGELOG.md` under `datas` — see
`../systems/update-system.md`).

The builds are **not code-signed** (no certificate, by choice: too
expensive for the user count). First-time users are guided past the
SmartScreen/Gatekeeper warnings by the download page in `site/`
(published to GitHub Pages by `.github/workflows/pages.yml`). It links
`releases/latest/download/<asset>`, so **the asset names
`WeintCompanion-Setup.exe`, `WeintCompanion-macOS.dmg` and
`WeintCompanion-x86_64.AppImage` must never change** — the page and the
in-app updater both depend on them.

## Where the tests that matter for each system live

- Theme/accent/lambda-leak tests: `tests/test_accent_follows.py`,
  `tests/test_theme_connections.py` — see `../architecture/theming.md`.
- Overlay teardown SIGSEGV guard: `tests/test_overlay_window.py` — see
  `../architecture/qt-pitfalls.md`.
- Startup popup ordering: `tests/test_startup_popups.py` — see
  `../architecture/qt-pitfalls.md`.
- `install_or_update()` result must never be discarded (AST check):
  `tests/test_install_failure.py` — see `../systems/update-system.md`.
- `RaidDataService` shutdown (segfault guard for a replay `QTimer`
  collected off-thread): autouse fixture in
  `tests/test_raid_data_service.py`.
- Lesson catalog completeness/typos, class-ability spell-ID collisions:
  `tests/test_lesson_catalog.py`, `tests/test_class_abilities.py` — see
  `../systems/weinttv-academy.md`.
- Stat-weights/QE-Live parser parity with the addon's own Lua tests:
  `tests/test_stat_weights.py`, `tests/test_qelive.py` — see
  `../systems/forever-data.md`.
