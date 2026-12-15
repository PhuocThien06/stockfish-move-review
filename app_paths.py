"""Resolve user data and engine locations for source and frozen builds."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def app_home() -> Path:
    """Keep existing project data when frozen in release/, allow portable clones."""
    configured = os.environ.get("STOCKFISH_REVIEW_HOME")
    if configured:
        return Path(configured).expanduser().resolve()

    if getattr(sys, "frozen", False):
        executable_dir = Path(sys.executable).resolve().parent
        if executable_dir.parent.parent.name == "release-builds":
            return executable_dir.parent.parent.parent
        if executable_dir.parent.name == "release":
            return executable_dir.parent.parent
        return executable_dir

    return Path(__file__).resolve().parent
