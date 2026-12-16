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

    def test_empty_state_file_recovers_gracefully(self, tmp_path: Path) -> None:
        store = self._make_store(tmp_path)
        state_path = store.config.paths.state_file_path
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text("", encoding="utf-8")

        state = store.load_or_rollover(now=datetime(2026, 12, 12, 10, 0))
        assert state.logical_date == "2026-12-12"
        assert state.core_progress == "0/3"
        assert len(state.remaining_core_titles) == 3

    def test_external_mobile_edit_persists_updated_progress_even_before_goal_met(self, tmp_path: Path) -> None:
        store = self._make_store(tmp_path)
        now = datetime(2026, 12, 12, 10, 0)
        store.toggle_task("check_emails", now=now)

        # Simulate iOS Shortcut adding 2nd task without updating core_progress/remaining_core_titles
        state_path = store.config.paths.state_file_path
        raw = json.loads(state_path.read_text(encoding="utf-8"))
        raw["completed_ids"] = ["check_emails", "typing_practice"]
        state_path.write_text(json.dumps(raw), encoding="utf-8")

        synced = store.sync_external_changes(now=now)
        assert synced.core_progress == "2/3"
        assert synced.remaining_core_titles == ["閱讀英文遊戲新聞"]

        # Verify updated summary was written back to disk for iOS Shortcut A to read
        on_disk = json.loads(state_path.read_text(encoding="utf-8"))
        assert on_disk["core_progress"] == "2/3"
        assert on_disk["remaining_core_titles"] == ["閱讀英文遊戲新聞"]

    def test_mobile_completion_while_pc_offline_preserves_and_increments_streak_on_rollover(
        self, tmp_path: Path
    ) -> None:
        store = self._make_store(tmp_path)
        state_path = store.config.paths.state_file_path

        # Day 1 (Dec 12): completed on PC -> streak 1
        day1 = datetime(2026, 12, 12, 10, 0)
        store.toggle_task("typing_practice", now=day1)
        store.toggle_task("check_emails", now=day1)
        store.toggle_task("gaming_news", now=day1)

        # Day 2 (Dec 13): PC boots and rolls over (streak still 1, completed_ids [])
        day2_morning = datetime(2026, 12, 13, 9, 0)
        store.load_or_rollover(now=day2_morning)

        # Later on Day 2, PC is OFF; user finishes all 3 core tasks on iPhone
        # (iOS Shortcut only writes completed_ids, not streak_days/last_completed_date)
        raw = json.loads(state_path.read_text(encoding="utf-8"))
        raw["completed_ids"] = ["typing_practice", "check_emails", "gaming_news"]
        state_path.write_text(json.dumps(raw), encoding="utf-8")

        # Day 3 (Dec 14): PC boots -> must credit Day 2 (streak becomes 2), NOT reset to 0!
        day3_morning = datetime(2026, 12, 14, 9, 0)
        rolled = store.load_or_rollover(now=day3_morning)
        assert rolled.logical_date == "2026-12-14"
        assert rolled.streak_days == 2
        assert rolled.last_completed_date == "2026-12-13"

        # Completing Day 3 -> streak becomes 3!
        store.toggle_task("typing_practice", now=day3_morning)
        store.toggle_task("check_emails", now=day3_morning)
        day3_done = store.toggle_task("gaming_news", now=day3_morning)
        assert day3_done.streak_days == 3

    def test_mobile_self_rollover_with_prev_day_preserves_today_and_credits_yesterday(
        self, tmp_path: Path
    ) -> None:
        store = self._make_store(tmp_path)
        state_path = store.config.paths.state_file_path

        # Day 1 (Dec 13): completed on PC -> streak 1
        day1 = datetime(2026, 12, 13, 10, 0)
        store.toggle_task("typing_practice", now=day1)
        store.toggle_task("check_emails", now=day1)
        store.toggle_task("gaming_news", now=day1)

        # Day 2 (Dec 14) finished on iPhone while PC was off; then on Day 3 (Dec 15) morning,
        # iPhone detects new logical day, stashes Day 2 in prev_day, and records 1 new check-in
        # (also testing iOS Shortcuts serializing a 1-item list as a plain string!).
        mobile_payload = {
            "logical_date": "2026-12-15",
            "completed_ids": "typing_practice",
            "streak_days": 1,
            "last_completed_date": "2026-12-13",
            "prev_day": {
                "logical_date": "2026-12-14",
                "completed_ids": ["typing_practice", "check_emails", "gaming_news"],
            },
        }
        state_path.write_text(json.dumps(mobile_payload), encoding="utf-8")

        # Day 3 evening: PC finally boots!
        day3_evening = datetime(2026, 12, 15, 18, 30)
        state = store.load_or_rollover(now=day3_evening)

        assert state.logical_date == "2026-12-15"
        assert state.completed_ids == ["typing_practice"]
        assert state.core_progress == "1/3"
        assert state.streak_days == 2
        assert state.last_completed_date == "2026-12-14"
        assert state.prev_day is None

        archive = store.load_archive()
        assert any(r["logical_date"] == "2026-12-14" and r["goal_met"] is True for r in archive)
        on_disk = json.loads(state_path.read_text(encoding="utf-8"))
        assert "prev_day" not in on_disk
        assert state_path.stat().st_size < 1024

    def test_external_mobile_edit_reconciles_streak_and_stays_under_1kb(self, tmp_path: Path) -> None:
        store = self._make_store(tmp_path)
        now = datetime(2026, 12, 12, 10, 0)
        store.load_or_rollover(now=now)

        # Simulate iOS Shortcuts / Android MacroDroid adding all 3 core IDs without updating streak
        state_path = store.config.paths.state_file_path
        raw = json.loads(state_path.read_text(encoding="utf-8"))
        raw["completed_ids"] = ["typing_practice", "check_emails", "gaming_news"]
        state_path.write_text(json.dumps(raw), encoding="utf-8")

        synced = store.sync_external_changes(now=now)
        assert synced.streak_days == 1
        assert synced.core_progress == "3/3"
        assert synced.remaining_core_titles == []
        assert state_path.stat().st_size < 1024

