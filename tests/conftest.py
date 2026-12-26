"""Isolate the SQLite file before main.py loads settings."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

_DIR = tempfile.TemporaryDirectory()
_ROOT = Path(_DIR.name)
os.environ["RESEARCH_DB"] = str(_ROOT / "research.sqlite")
os.environ["EXPERIMENTS_DIR"] = str(_ROOT / "runs")
os.environ["RESEARCH_SYNC_JOBS"] = "1"
