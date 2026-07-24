#!/usr/bin/env python3
"""Fetch manifest from GitHub Releases and download per-app assets."""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

USER_AGENT = "work-tools-launcher/1.0"


@dataclass
class UpdateInfo:
    app_id: str
    name: str
    local_version: str
    remote_version: str
    asset_name: str
    download_url: Optional[str]


def repo_root() -> Path:
    here = Path(__file__).resolve().parent
    for cand in [here, *here.parents]:
        if (cand / "manifest.json").exists() and (cand / "shared").is_dir():
            return cand
    raise FileNotFoundError("work-tools root not found")


def state_path() -> Path:
    cfg = Path.home() / ".config" / "work-tools"
    cfg.mkdir(parents=True, exist_ok=True)
    return cfg / "state.json"


def load_state() -> Dict[str, Any]:
    path = state_path()
    if not path.exists():
        return {"last_check": 0, "installed": {}}
    try:
        return json.loads(path.read_text())
    except (json.JSONDecodeError, OSError):
        return {"last_check": 0, "installed": {}}


def save_state(state: Dict[str, Any]) -> None:
    state_path().write_text(json.dumps(state, indent=2) + "\n")


def load_local_manifest() -> Dict[str, Any]:
    return json.loads((repo_root() / "manifest.json").read_text())


def load_repo_config() -> Tuple[str, str]:
    root = repo_root()
    cfg_path = root / "repo_config.json"
    owner = "CHANGE_ME"
    repo = "work-tools"
    if cfg_path.exists():
        data = json.loads(cfg_path.read_text())
        owner = data.get("github_owner", owner)
        repo = data.get("github_repo", repo)
    # Prefer values from local manifest if present
    man = load_local_manifest()
    owner = man.get("github_owner", owner)
    repo = man.get("github_repo", repo)
    return owner, repo


def _http_json(url: str) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode())


def _http_download(url: str, dest: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=120) as resp, open(dest, "wb") as out:
        shutil.copyfileobj(resp, out)


def fetch_latest_release() -> Dict[str, Any]:
    owner, repo = load_repo_config()
    if owner == "CHANGE_ME":
        raise RuntimeError(
            "Set github_owner in repo_config.json (or manifest.json) to your GitHub username."
        )
    url = f"https://api.github.com/repos/{owner}/{repo}/releases/latest"
    return _http_json(url)


def _asset_map(release: Dict[str, Any]) -> Dict[str, str]:
    """Map asset filename -> browser_download_url."""
    out: Dict[str, str] = {}
    for asset in release.get("assets") or []:
        name = asset.get("name")
        url = asset.get("browser_download_url")
        if name and url:
            out[name] = url
    return out


def fetch_remote_manifest(release: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Load manifest.json from the latest release assets, else fall back to raw main."""
    release = release or fetch_latest_release()
    assets = _asset_map(release)
    if "manifest.json" in assets:
        req = urllib.request.Request(assets["manifest.json"], headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode())

    owner, repo = load_repo_config()
    raw = f"https://raw.githubusercontent.com/{owner}/{repo}/main/manifest.json"
    req = urllib.request.Request(raw, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode())


def installed_version(app_id: str, local_manifest: Dict[str, Any]) -> str:
    state = load_state()
    installed = state.get("installed") or {}
    if app_id in installed:
        return str(installed[app_id])
    if app_id == "launcher":
        return str(local_manifest.get("launcher", "0.0.0"))
    apps = local_manifest.get("apps") or {}
    if app_id in apps:
        return str(apps[app_id].get("version", "0.0.0"))
    return "0.0.0"


def compare_semver(a: str, b: str) -> int:
    """Return -1 if a<b, 0 if equal, 1 if a>b. Non-numeric parts compared as strings."""

    def parts(v: str) -> List:
        out = []
        for p in v.split("."):
            try:
                out.append(int(p))
            except ValueError:
                out.append(p)
        return out

    pa, pb = parts(a), parts(b)
    n = max(len(pa), len(pb))
    pa += [0] * (n - len(pa))
    pb += [0] * (n - len(pb))
    for x, y in zip(pa, pb):
        if type(x) is not type(y):
            x, y = str(x), str(y)
        if x < y:
            return -1
        if x > y:
            return 1
    return 0


def find_updates(force_network: bool = True) -> Tuple[List[UpdateInfo], Optional[str]]:
    """
    Returns (list of available updates, error message or None).
    """
    local = load_local_manifest()
    try:
        release = fetch_latest_release()
        remote = fetch_remote_manifest(release)
        assets = _asset_map(release)
    except Exception as exc:  # noqa: BLE001 — surface to UI
        return [], str(exc)

    state = load_state()
    state["last_check"] = int(time.time())
    save_state(state)

    updates: List[UpdateInfo] = []

    # Launcher
    remote_launcher = str(remote.get("launcher", "0.0.0"))
    local_launcher = installed_version("launcher", local)
    if compare_semver(local_launcher, remote_launcher) < 0:
        asset = "WorkToolsLauncher-x86_64.AppImage"
        updates.append(
            UpdateInfo(
                app_id="launcher",
                name="Launcher",
                local_version=local_launcher,
                remote_version=remote_launcher,
                asset_name=asset,
                download_url=assets.get(asset),
            )
        )

    remote_apps = remote.get("apps") or {}
    for app_id, meta in remote_apps.items():
        remote_ver = str(meta.get("version", "0.0.0"))
        local_ver = installed_version(app_id, local)
        if compare_semver(local_ver, remote_ver) < 0:
            asset_name = meta.get("asset") or f"{app_id}-x86_64.AppImage"
            updates.append(
                UpdateInfo(
                    app_id=app_id,
                    name=meta.get("name") or app_id,
                    local_version=local_ver,
                    remote_version=remote_ver,
                    asset_name=asset_name,
                    download_url=assets.get(asset_name),
                )
            )

    return updates, None


def should_auto_check(seconds: int = 86400) -> bool:
    state = load_state()
    last = int(state.get("last_check") or 0)
    return (time.time() - last) >= seconds


def apps_runtime_dir() -> Path:
    """Where downloaded AppImages live (beside repo or in dist/)."""
    root = repo_root()
    dist = root / "dist" / "apps"
    dist.mkdir(parents=True, exist_ok=True)
    return dist


def apply_update(info: UpdateInfo, progress=None) -> Path:
    """Download asset into dist/apps/<id>/ and record installed version. Returns path to binary."""
    if not info.download_url:
        raise RuntimeError(f"No download URL for {info.asset_name} in the latest release.")

    dest_dir = apps_runtime_dir() / info.app_id
    dest_dir.mkdir(parents=True, exist_ok=True)
    final = dest_dir / info.asset_name

    with tempfile.TemporaryDirectory(prefix="work-tools-upd-") as tmp:
        tmp_path = Path(tmp) / info.asset_name
        if progress:
            progress(f"Downloading {info.asset_name}...")
        _http_download(info.download_url, tmp_path)
        os.chmod(tmp_path, 0o755)
        # Atomic-ish replace
        if final.exists():
            final.unlink()
        shutil.move(str(tmp_path), str(final))

    state = load_state()
    installed = state.setdefault("installed", {})
    installed[info.app_id] = info.remote_version
    save_state(state)

    # Keep local manifest in sync for this app when possible
    try:
        man_path = repo_root() / "manifest.json"
        man = json.loads(man_path.read_text())
        if info.app_id == "launcher":
            man["launcher"] = info.remote_version
        elif info.app_id in (man.get("apps") or {}):
            man["apps"][info.app_id]["version"] = info.remote_version
        man_path.write_text(json.dumps(man, indent=2) + "\n")
    except OSError:
        pass

    return final


def resolve_launch_path(app_id: str, entry: str) -> Tuple[str, List[str]]:
    """
    Return (cwd_or_hint, argv) for launching an app.
    Prefer packaged AppImage in dist/apps/<id>/, else source entry under apps/<id>/.
    """
    root = repo_root()
    dist_dir = apps_runtime_dir() / app_id
    if dist_dir.is_dir():
        images = sorted(dist_dir.glob("*.AppImage"))
        if images:
            return str(dist_dir), [str(images[0])]

    src = root / "apps" / app_id / entry
    if not src.exists():
        raise FileNotFoundError(f"App not found: {src}")
    return str(src.parent), ["python3", str(src)]
