"""Unit tests for Stage 5: source vs PyInstaller frozen path resolution."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from src.core.paths import get_app_dir, get_bundle_dir, get_config_paths, is_frozen


def test_source_mode_uses_project_root() -> None:
    assert is_frozen() is False
    config_path, example_path = get_config_paths()
    assert config_path.name == "config.json"
    assert example_path.name == "config.example.json"
    assert example_path.exists()
    assert get_app_dir() == get_bundle_dir()


def test_frozen_mode_separates_meipass_from_exe_dir(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_meipass = tmp_path / "_MEI12345"
    fake_exe_dir = tmp_path / "release_folder"
    fake_meipass.mkdir()
    fake_exe_dir.mkdir()
    fake_exe = fake_exe_dir / "HabitAnchor.exe"

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(fake_meipass), raising=False)
    monkeypatch.setattr(sys, "executable", str(fake_exe))

    assert is_frozen() is True
    assert get_bundle_dir() == fake_meipass.resolve()
    assert get_app_dir() == fake_exe_dir.resolve()

    config_path, example_path = get_config_paths()
    assert config_path == fake_exe_dir.resolve() / "config.json"
    assert example_path == fake_meipass.resolve() / "config.example.json"
