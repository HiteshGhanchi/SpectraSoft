"""Locate bundled files both when run from source and when packed as an .exe."""

from __future__ import annotations

import sys
from pathlib import Path


def resource_path(relative: str) -> Path:
    """Path of a bundled file (assets, import_data) under the project or the exe bundle."""
    base = getattr(sys, "_MEIPASS", None)
    root = Path(base) if base else Path(__file__).resolve().parents[1]
    return root / relative
