"""Separated storage layer: slim cloud state (< 1 KB) + local history archive."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from src.core.config import AppConfig
from src.core.time_engine import get_logical_date_str


@dataclass
class HabitState:
    logical_date: str
    completed_ids: list[str] = field(default_factory=list)
    streak_days: int = 0
    last_completed_date: str | None = None
    updated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "logical_date": self.logical_date,
            "completed_ids": list(self.completed_ids),
            "streak_days": self.streak_days,
            "last_completed_date": self.last_completed_date,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> HabitState:
        return cls(
            logical_date=str(data["logical_date"]),
            completed_ids=list(data.get("completed_ids", [])),
            streak_days=int(data.get("streak_days", 0)),
            last_completed_date=data.get("last_completed_date"),
            updated_at=str(data.get("updated_at", "")),
        )


def _atomic_write_json(target_path: Path, payload: dict[str, Any], *, compact: bool = False) -> None:
    """Write JSON via temp file + os.replace to avoid corruption during cloud sync."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    serialized = (
        json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        if compact
        else json.dumps(payload, ensure_ascii=False, indent=2)
    )
    fd, tmp_name = tempfile.mkstemp(dir=target_path.parent, suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(serialized)
        os.replace(tmp_path, target_path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


class HabitStateStore:
    """Manages today's slim state file and rolls over past days to local archive."""

    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self._core_task_ids = {task.id for task in config.immediate_tasks}

    def count_completed_core_tasks(self, state: HabitState) -> int:
        return sum(1 for task_id in state.completed_ids if task_id in self._core_task_ids)

    def should_show_window(self, state: HabitState, *, force: bool = False) -> bool:
        """Return False if today's minimum core tasks are met and --force is not set."""
        if force:
            return True
        return self.count_completed_core_tasks(state) < self.config.min_core_tasks_for_silent

    def load_or_rollover(self, now: datetime | None = None) -> HabitState:
        """Load current state; if logical day changed, archive yesterday and reset."""
        current_dt = now if now is not None else datetime.now()
        today_str = get_logical_date_str(now=current_dt, reset_time_str=self.config.day_reset_time)
        state_path = self.config.paths.state_file_path

        if not state_path.exists():
            fresh = HabitState(
                logical_date=today_str,
                completed_ids=[],
                streak_days=0,
                last_completed_date=None,
                updated_at=current_dt.isoformat(timespec="seconds"),
            )
            self._save_state(fresh)
            return fresh

        existing = HabitState.from_dict(json.loads(state_path.read_text(encoding="utf-8")))
        if existing.logical_date == today_str:
            return existing

        # Archive the previous logical day locally before resetting slim cloud state
        self._append_to_archive(existing)

        new_streak = existing.streak_days
        if existing.last_completed_date:
            gap_days = (date.fromisoformat(today_str) - date.fromisoformat(existing.last_completed_date)).days
            if gap_days > 1:
                new_streak = 0
        else:
            new_streak = 0

        rolled = HabitState(
            logical_date=today_str,
            completed_ids=[],
            streak_days=new_streak,
            last_completed_date=existing.last_completed_date,
            updated_at=current_dt.isoformat(timespec="seconds"),
        )
        self._save_state(rolled)
        return rolled

    def toggle_task(self, task_id: str, now: datetime | None = None) -> HabitState:
        """Toggle a task's completion status for the current logical day and persist."""
        current_dt = now if now is not None else datetime.now()
        state = self.load_or_rollover(now=current_dt)

        if task_id in state.completed_ids:
            state.completed_ids.remove(task_id)
        else:
            state.completed_ids.append(task_id)

        self._recalculate_streak_for_today(state)
        state.updated_at = current_dt.isoformat(timespec="seconds")
        self._save_state(state)
        return state

    def load_archive(self) -> list[dict[str, Any]]:
        archive_path = self.config.paths.archive_file_path
        if not archive_path.exists():
            return []
        raw = json.loads(archive_path.read_text(encoding="utf-8"))
        return list(raw.get("records", []))

    def _recalculate_streak_for_today(self, state: HabitState) -> None:
        today = date.fromisoformat(state.logical_date)
        yesterday_str = (today - timedelta(days=1)).isoformat()
        goal_met = self.count_completed_core_tasks(state) >= self.config.min_core_tasks_for_silent

        if goal_met and state.last_completed_date != state.logical_date:
            if state.last_completed_date == yesterday_str:
                state.streak_days += 1
            else:
                state.streak_days = 1
            state.last_completed_date = state.logical_date
        elif not goal_met and state.last_completed_date == state.logical_date:
            state.streak_days = max(0, state.streak_days - 1)
            state.last_completed_date = yesterday_str if state.streak_days > 0 else None

    def _append_to_archive(self, old_state: HabitState) -> None:
        records = self.load_archive()
        core_count = self.count_completed_core_tasks(old_state)
        new_record = {
            "logical_date": old_state.logical_date,
            "completed_ids": list(old_state.completed_ids),
            "core_completed_count": core_count,
            "goal_met": core_count >= self.config.min_core_tasks_for_silent,
        }
        # Deduplicate by logical_date in case of repeated rollover
        records = [r for r in records if r.get("logical_date") != old_state.logical_date]
        records.append(new_record)
        _atomic_write_json(self.config.paths.archive_file_path, {"records": records}, compact=False)

    def _save_state(self, state: HabitState) -> None:
        _atomic_write_json(self.config.paths.state_file_path, state.to_dict(), compact=True)
