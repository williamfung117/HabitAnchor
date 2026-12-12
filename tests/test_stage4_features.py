"""Unit tests for Stage 4: safe URL launcher, countdown state, and tray icon generation."""

from __future__ import annotations

import pytest

from src.core.launcher import open_task_urls
from src.tray.system_tray import create_default_tray_image
from src.ui.countdown import CountdownState, format_capsule_text, format_mm_ss


class TestSafeLauncher:
    def test_opens_valid_https_urls(self) -> None:
        dispatched: list[str] = []
        opened = open_task_urls(
            ["https://mail.yahoo.com", "https://mail.google.com"],
            opener=lambda u: dispatched.append(u) or True,
        )
        assert opened == ["https://mail.yahoo.com", "https://mail.google.com"]
        assert dispatched == opened

    def test_blocks_non_https_urls(self) -> None:
        dispatched: list[str] = []
        with pytest.raises(ValueError, match="Blocked non-HTTPS URL"):
            open_task_urls(
                ["http://insecure.example.com"],
                opener=lambda u: dispatched.append(u) or True,
            )
        assert dispatched == []


class TestCountdownState:
    def test_format_mm_ss(self) -> None:
        assert format_mm_ss(300) == "05:00"
        assert format_mm_ss(65) == "01:05"
        assert format_mm_ss(0) == "00:00"
        assert format_mm_ss(-10) == "00:00"

    def test_start_pause_reset_and_complete(self) -> None:
        timer = CountdownState(duration_seconds=3)
        assert timer.remaining_seconds == 3
        assert timer.tick() is False  # Not started yet

        timer.start()
        assert timer.tick() is False
        assert timer.remaining_seconds == 2

        timer.pause()
        assert timer.tick() is False
        assert timer.remaining_seconds == 2

        timer.start()
        assert timer.tick() is False
        assert timer.remaining_seconds == 1
        assert timer.tick() is True  # Reached 00:00
        assert timer.remaining_seconds == 0
        assert timer.running is False

        timer.reset()
        assert timer.remaining_seconds == 3


def test_default_tray_icon_renders_valid_rgba_image() -> None:
    img = create_default_tray_image(size=64)
    assert img.size == (64, 64)
    assert img.mode == "RGBA"


def test_capsule_text_switches_to_countdown_when_timer_running() -> None:
    assert format_capsule_text(1, 3, active_timer_seconds=None) == "⚓ 核心 1/3"
    assert format_capsule_text(1, 3, active_timer_seconds=298) == "⏱ 04:58"

