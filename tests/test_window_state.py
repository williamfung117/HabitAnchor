"""Unit tests for Stage 3: window geometry math and capsule coordinate persistence."""

from __future__ import annotations

from pathlib import Path

from src.ui.window_state import (
    UIStateStore,
    WorkArea,
    clamp_position,
    compute_centered_position,
    compute_default_capsule_position,
)


def test_centered_position_respects_taskbar_work_area() -> None:
    # 1920x1080 screen with 40px taskbar at bottom -> work area height = 1040
    work_area = WorkArea(left=0, top=0, right=1920, bottom=1040)
    x, y = compute_centered_position(work_area, win_w=440, win_h=420)
    assert (x, y) == (740, 310)


def test_clamp_position_keeps_offscreen_capsule_visible() -> None:
    work_area = WorkArea(left=0, top=0, right=1920, bottom=1040)
    # Simulate a coordinate saved from a disconnected second monitor (x=2500)
    x, y = clamp_position(work_area, x=2500, y=-50, win_w=152, win_h=44)
    assert (x, y) == (1768, 0)


def test_default_capsule_docks_bottom_right() -> None:
    work_area = WorkArea(left=0, top=0, right=1920, bottom=1040)
    x, y = compute_default_capsule_position(work_area, win_w=152, win_h=44, margin=24)
    assert (x, y) == (1744, 972)


def test_ui_state_store_persists_capsule_coordinates(tmp_path: Path) -> None:
    store = UIStateStore(tmp_path / "ui_state.json")
    assert store.load_capsule_position() is None

    store.save_capsule_position(1600, 820)
    assert store.load_capsule_position() == (1600, 820)
