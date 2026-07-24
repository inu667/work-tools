# Work Tools

Linux-first monorepo: one launcher, shared SSH credentials, and five work apps.  
Coworkers can download a release zip **or** clone this repo. Updates come from **GitHub Releases** (one app at a time).

## What’s included

| App | Source |
|-----|--------|
| Call Widget | `apps/call_widget/` |
| Make Pretty | `apps/make_pretty/` |
| MF Deliveries | `apps/mfdeliveries/` |
| White / Blacklist | `apps/white_blacklist/` |
| Richard’s Scripts | `apps/richards_scripts/` |
| Launcher | `launcher/` |
| Shared SSH | `shared/shared_credentials.py` |

## First-time setup (you)

1. Create a **public** GitHub repo named `work-tools` (or change the name in config).
2. Set your username in both:
   - [`repo_config.json`](repo_config.json)
   - [`manifest.json`](manifest.json) (`github_owner`)
3. Push this tree to GitHub.
4. Tag a full bundle build:

```bash
git tag bundle/v1.0.0
git push origin bundle/v1.0.0
```

GitHub Actions builds Linux binaries and attaches them to the Release (including `manifest.json` and `work-tools-linux-x86_64.zip`).

## Hand a folder to a coworker

1. Open the latest **Release** on GitHub.
2. Download `work-tools-linux-x86_64.zip` (or individual `*.AppImage` files).
3. Unzip somewhere permanent.
4. Run:

```bash
python3 run_launcher.py
```

Or, if AppImages were built, run the launcher binary under `dist/apps/launcher/`.

**Needs:** Linux desktop with a working keyring (GNOME/KDE) for stored SSH passwords. Source mode also needs `python3-tk` and the deps in each app’s `requirements.txt`.

## Run from source (development)

```bash
cd work-tools
python3 run_launcher.py
```

The launcher prefers a packaged AppImage under `dist/apps/<id>/` when present; otherwise it starts the Python entry listed in `manifest.json`.

## Shared SSH

Use **Set SSH** / **Clear SSH** in the launcher. Apps prefer this shared keyring store.

## Updates (coworkers)

In the launcher:

- **Check for updates** — queries GitHub Releases / `manifest.json`
- **Install updates** — downloads only the changed AppImages into `dist/apps/<id>/`
- Automatic check **once per day** on startup

## Publish an update for one app

1. Bump version by tagging (CI also writes the version into `manifest.json` for that app):

```bash
git tag app/call_widget/v3.0.1
git push origin app/call_widget/v3.0.1
```

Other apps are unchanged. Coworkers who click **Check for updates** only see Call Widget as outdated.

| Tag pattern | Builds |
|-------------|--------|
| `app/<id>/vX.Y.Z` | That app only |
| `launcher/vX.Y.Z` | Launcher only |
| `bundle/vX.Y.Z` | Everything + zip |

Valid `<id>` values: `call_widget`, `make_pretty`, `mfdeliveries`, `white_blacklist`, `richards_scripts`.

## Local packaging (optional)

```bash
./packaging/build_linux.sh              # all
./packaging/build_linux.sh make_pretty  # one app
```

Artifacts land in `dist/apps/` and `dist/work-tools-linux-x86_64.zip`.

## Phase 2 (later)

Windows and macOS self-contained builds using the same `manifest.json` with platform-specific asset names.
