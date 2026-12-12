"""Path resolution helpers supporting both source execution and PyInstaller --onefile."""

from __future__ import annotations

import sys
from pathlib import Path


def is_frozen() -> bool:
    """Return True when running inside a PyInstaller bundled executable."""
    return bool(getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"))


def get_bundle_dir() -> Path:
    """Read-only directory containing bundled templates/assets (sys._MEIPASS when frozen)."""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS")).resolve()
    return Path(__file__).resolve().parent.parent.parent


def get_app_dir() -> Path:
    """Writable directory beside the executable (or project root in dev mode)."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent.parent


def get_config_paths() -> tuple[Path, Path]:
    """Return (writable_config_path, readonly_example_template_path)."""
    return get_app_dir() / "config.json", get_bundle_dir() / "config.example.json"


def get_ui_state_path() -> Path:
    """Return local writable path for window/capsule UI coordinates."""
    return get_app_dir() / "data" / "ui_state.json"
