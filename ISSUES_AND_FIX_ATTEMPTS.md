# Issues and Fix Attempts — Work Tools / Combined Launcher

Consult this file before attempting fixes to avoid repeating failed approaches.

## 2026-07-25 — Sync Call Widget memory fixes (3.0.1)

### Issue
- Standalone `combined_call_widget` got long-run memory fixes; launcher still had 3.0.0 copy.

### Methods Tried
1. **Copied `combined_widget.py`, `ssh_lookup.py`, `scraper.py` into `apps/call_widget/`**  
   - Result: source matches; left launcher `credentials.py` alone (shared bootstrap).
2. **Bumped `manifest.json` call_widget version to `3.0.1`**  
   - Result: ready for `app/call_widget/v3.0.1` release tag / coworker update check.

### Notes
- Coworkers only get the binary update after tag push + CI release build.

## 2026-07-24 — MF Deliveries silent auto-connect

### Issue
- Want auto SSH connect on open when shared creds prefill fields; no error dialog if connect fails or fields empty.

### Methods Tried
1. **Prefill then `root.after` → `connect_ssh(silent=True)` in a background thread**  
   - Result: success updates UI to Connected; failure leaves Ready / Not Connected with no messagebox. Manual Connect still shows errors.

## 2026-07-24 — Monorepo + GitHub auto-update (Linux first)

### Issue
- Need a hand-offable bundle and per-app updates from GitHub without rebuilding everything.

### Methods Tried
1. **Monorepo under this folder** (`launcher/`, `shared/`, `apps/*`, `manifest.json`)  
   - Result: source runs via `python3 run_launcher.py`; paths no longer depend on sibling `coding stuff/` projects.
2. **Updater via GitHub Releases API + `manifest.json` asset**  
   - Result: daily check + Check/Install buttons; downloads only changed AppImages into `dist/apps/<id>/`.
3. **PyInstaller onefile renamed to `*-x86_64.AppImage` + Actions on tags**  
   - Result: packaging script + `.github/workflows/release-linux.yml` for `app/*/v*`, `launcher/v*`, `bundle/v*`.
4. **Public repo, `github_owner` in `repo_config.json` / `manifest.json`**  
   - Result: must set owner before update checks work (`CHANGE_ME` placeholder).

### Notes
- Windows/Mac deferred (Phase 2).
- Private GitHub not supported in Phase 1 (no token flow).
- Onefile binaries are ELF GUIs labeled `.AppImage` for manifest compatibility; full appimagetool wrap can be added later if FUSE/AppImage desktop integration is required.

## 2026-07-24 — Initial launcher build

### Issue
- Need one GUI that launches work tools and centralizes shared SSH credentials.

### Methods Tried
1. **Tkinter launcher + shared credentials** — done.
2. **Wire apps to shared keyring** — done (copied into `apps/`).
3. **Call Widget via `start_widget.sh`** — source/dev only; packaged builds use `main.py` / AppImage.

### Notes
- Phone Lookup not included.
