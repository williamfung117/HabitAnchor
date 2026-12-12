"""Unit tests for Stage 2: logical day engine, config bootstrapping, and storage."""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

import pytest

from src.core.config import is_safe_https_url, load_config
from src.core.storage import HabitStateStore
from src.core.time_engine import get_logical_date, get_logical_date_str, seconds_until_next_reset


class TestTimeEngine:
    def test_0359_belongs_to_previous_logical_day(self) -> None:
        dt = datetime(2026, 12, 12, 3, 59, 59)
        assert get_logical_date(now=dt, reset_time_str="04:00") == date(2026, 12, 11)

    def test_0400_starts_new_logical_day(self) -> None:
        dt = datetime(2026, 12, 12, 4, 0, 0)
        assert get_logical_date(now=dt, reset_time_str="04:00") == date(2026, 12, 12)

    def test_custom_reset_time_for_prototype_testing(self) -> None:
        assert get_logical_date_str(now=datetime(2026, 12, 12, 14, 29), reset_time_str="14:30") == "2026-12-11"
        assert get_logical_date_str(now=datetime(2026, 12, 12, 14, 30), reset_time_str="14:30") == "2026-12-12"

    def test_seconds_until_next_reset(self) -> None:
        assert seconds_until_next_reset(now=datetime(2026, 12, 12, 3, 59, 0), reset_time_str="04:00") == 60.0
        assert seconds_until_next_reset(now=datetime(2026, 12, 12, 4, 0, 0), reset_time_str="04:00") == 86400.0


class TestConfigSecurityAndBootstrap:
    def test_auto_copies_example_config_when_missing(self, tmp_path: Path) -> None:
        example = Path("config.example.json")
        target = tmp_path / "config.json"
        assert not target.exists()

        cfg = load_config(config_path=target, example_path=example)
        assert target.exists()
        assert cfg.day_reset_time == "04:00"
        assert cfg.min_core_tasks_for_silent == 3

    def test_rejects_non_https_urls(self, tmp_path: Path) -> None:
        assert is_safe_https_url("https://mail.google.com") is True
        assert is_safe_https_url("http://insecure.example.com") is False
        assert is_safe_https_url("file:///C:/Windows/System32") is False

        bad_cfg = tmp_path / "config.json"
        data = json.loads(Path("config.example.json").read_text(encoding="utf-8"))
        data["immediate_tasks"][0]["urls"] = ["http://not-https.example.com"]
        bad_cfg.write_text(json.dumps(data), encoding="utf-8")

        with pytest.raises(ValueError, match="Unsafe or non-HTTPS URL"):
            load_config(config_path=bad_cfg, example_path=Path("config.example.json"))


class TestHabitStateStore:
    def _make_store(self, tmp_path: Path) -> HabitStateStore:
        cfg = load_config(config_path=tmp_path / "config.json", example_path=Path("config.example.json"))
        return HabitStateStore(cfg)

    def test_silent_mode_and_force_override(self, tmp_path: Path) -> None:
        store = self._make_store(tmp_path)
        t = datetime(2026, 12, 12, 9, 0)

        state = store.load_or_rollover(now=t)
        assert store.should_show_window(state) is True

        store.toggle_task("typing_practice", now=t)
        store.toggle_task("check_emails", now=t)
        state = store.toggle_task("gaming_news", now=t)

        assert state.streak_days == 1
        assert store.should_show_window(state, force=False) is False
        assert store.should_show_window(state, force=True) is True

    def test_rollover_archives_previous_day_and_keeps_cloud_state_under_1kb(self, tmp_path: Path) -> None:
        store = self._make_store(tmp_path)

        day1 = datetime(2026, 12, 12, 10, 0)
        store.toggle_task("typing_practice", now=day1)
        store.toggle_task("check_emails", now=day1)
        store.toggle_task("gaming_news", now=day1)

        # 03:59 next morning is still logical day 2026-12-12
        late_night = datetime(2026, 12, 13, 3, 59)
        still_day1 = store.load_or_rollover(now=late_night)
        assert still_day1.logical_date == "2026-12-12"
        assert len(still_day1.completed_ids) == 3

        # 04:00 triggers rollover to 2026-12-13, archives 2026-12-12, preserves streak
        day2 = datetime(2026, 12, 13, 4, 0)
        rolled = store.load_or_rollover(now=day2)
        assert rolled.logical_date == "2026-12-13"
        assert rolled.completed_ids == []
        assert rolled.streak_days == 1

        archive = store.load_archive()
        assert len(archive) == 1
        assert archive[0]["logical_date"] == "2026-12-12"
        assert archive[0]["goal_met"] is True

        # Slim cloud JSON must remain strictly under 1 KB
        state_bytes = store.config.paths.state_file_path.stat().st_size
        assert state_bytes < 1024

    def test_streak_resets_when_a_full_logical_day_is_missed(self, tmp_path: Path) -> None:
        store = self._make_store(tmp_path)
        day1 = datetime(2026, 12, 12, 10, 0)
        store.toggle_task("typing_practice", now=day1)
        store.toggle_task("check_emails", now=day1)
        store.toggle_task("gaming_news", now=day1)

        # Skip Dec 13 completely; launch on Dec 14 -> streak resets to 0
        day3 = datetime(2026, 12, 14, 9, 0)
        rolled = store.load_or_rollover(now=day3)
        assert rolled.streak_days == 0
