"""Locate the work-tools repo root (directory containing shared/)."""
from __future__ import annotations

from pathlib import Path
from typing import Optional


def find_repo_root(start: Optional[Path] = None) -> Path:
    """Walk parents until shared/shared_credentials.py is found."""
    here = Path(start or __file__).resolve()
    if here.is_file():
        here = here.parent
    for cand in [here, *here.parents]:
        if (cand / "shared" / "shared_credentials.py").exists():
            return cand
    raise FileNotFoundError("Could not find work-tools repo root (shared/shared_credentials.py)")


def ensure_shared_on_path(start: Optional[Path] = None) -> Path:
    """Insert repo root on sys.path and return it."""
    import sys

    root = find_repo_root(start)
    root_s = str(root)
    if root_s not in sys.path:
        sys.path.insert(0, root_s)
    shared = str(root / "shared")
    if shared not in sys.path:
        sys.path.insert(0, shared)
    return root
