#!/usr/bin/env python3
"""Entry point so `python3 run_launcher.py` works from repo root."""
import runpy
from pathlib import Path

runpy.run_path(str(Path(__file__).resolve().parent / "launcher" / "launcher.py"), run_name="__main__")
