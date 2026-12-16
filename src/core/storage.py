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


def _normalize_id_list(raw: Any) -> list[str]:
    """Normalize completed_ids from JSON arrays or single-item strings (iOS Shortcuts quirk)."""
    if raw is None:
        return []
    if isinstance(raw, str):
        stripped = raw.strip()
        return [stripped] if stripped else []
    if isinstance(raw, list):
        return [str(item).strip() for item in raw if str(item).strip()]
    return []


@dataclass
class HabitState:
    logical_date: str
    completed_ids: list[str] = field(default_factory=list)
    streak_days: int = 0
    last_completed_date: str | None = None
    updated_at: str = ""
    core_progress: str = "0/3"
    remaining_core_titles: list[str] = field(default_factory=list)
    prev_day: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "logical_date": self.logical_date,
            "completed_ids": list(self.completed_ids),
            "streak_days": self.streak_days,
            "last_completed_date": self.last_completed_date,
            "updated_at": self.updated_at,
            "core_progress": self.core_progress,
            "remaining_core_titles": list(self.remaining_core_titles),
        }
        if self.prev_day is not None:
            payload["prev_day"] = self.prev_day
        return payload

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> HabitState:
        raw_prev = data.get("prev_day")
        prev_day = raw_prev if isinstance(raw_prev, dict) and "logical_date" in raw_prev else None
        return cls(
            logical_date=str(data["logical_date"]),
            completed_ids=_normalize_id_list(data.get("completed_ids")),
            streak_days=int(data.get("streak_days", 0)),
            last_completed_date=data.get("last_completed_date"),
            updated_at=str(data.get("updated_at", "")),
            core_progress=str(data.get("core_progress", "0/3")),
            remaining_core_titles=list(data.get("remaining_core_titles", [])),
            prev_day=prev_day,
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

    def get_state_mtime_ns(self) -> int | None:
        """Return local modification timestamp of habits_state.json for zero-network change detection."""
        state_path = self.config.paths.state_file_path
        if not state_path.exists():
            return None
        try:
            return state_path.stat().st_mtime_ns
        except OSError:
            return None

    def _read_existing_state(self, state_path: Path) -> HabitState | None:
        """Read habits_state.json safely; return None if file is empty or malformed."""
        if not state_path.exists():
            return None
        try:
            raw_text = state_path.read_text(encoding="utf-8").strip()
            if not raw_text:
                return None
            data = json.loads(raw_text)
            if not isinstance(data, dict) or "logical_date" not in data:
                return None
            return HabitState.from_dict(data)
        except (OSError, ValueError, TypeError, KeyError):
            return None

    def load_or_rollover(self, now: datetime | None = None) -> HabitState:
        """Load current state; if missing/empty or logical day changed, initialize or rollover."""
        current_dt = now if now is not None else datetime.now()
        today_str = get_logical_date_str(now=current_dt, reset_time_str=self.config.day_reset_time)
        state_path = self.config.paths.state_file_path

        existing = self._read_existing_state(state_path)
        if existing is None:
            fresh = HabitState(
                logical_date=today_str,
                completed_ids=[],
                streak_days=0,
                last_completed_date=None,
                updated_at=current_dt.isoformat(timespec="seconds"),
            )
            self._enrich_mobile_fields(fresh)
            self._save_state(fresh)
            return fresh

        # If mobile rolled over while PC was offline, reconcile & archive its stashed prev_day first
        prev_day_processed = self._consume_mobile_prev_day(existing)

        if existing.logical_date == today_str:
            before = existing.to_dict()
            existing.completed_ids = list(dict.fromkeys(existing.completed_ids))
            self._recalculate_streak_for_today(existing)
            self._enrich_mobile_fields(existing)
            if prev_day_processed or existing.to_dict() != before:
                existing.updated_at = current_dt.isoformat(timespec="seconds")
                self._save_state(existing)
            return existing

        # Reconcile previous day first in case mobile finished tasks while PC was offline
        existing.completed_ids = list(dict.fromkeys(existing.completed_ids))
        self._recalculate_streak_for_today(existing)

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
        self._enrich_mobile_fields(rolled)
        self._save_state(rolled)
        return rolled

    def sync_external_changes(self, now: datetime | None = None) -> HabitState:
        """Reconcile edits synced from mobile (recalculate streak & mobile summary fields)."""
        current_dt = now if now is not None else datetime.now()
        state = self.load_or_rollover(now=current_dt)
        before = state.to_dict()

        # Deduplicate completed_ids while preserving order
        state.completed_ids = list(dict.fromkeys(state.completed_ids))
        self._recalculate_streak_for_today(state)
        self._enrich_mobile_fields(state)

        if state.to_dict() != before:
            state.updated_at = current_dt.isoformat(timespec="seconds")
            self._save_state(state)
        return state

    def toggle_task(self, task_id: str, now: datetime | None = None) -> HabitState:
        """Toggle a task's completion status for the current logical day and persist."""
        current_dt = now if now is not None else datetime.now()
        state = self.load_or_rollover(now=current_dt)

        if task_id in state.completed_ids:
            state.completed_ids.remove(task_id)
        else:
            state.completed_ids.append(task_id)

        self._recalculate_streak_for_today(state)
        self._enrich_mobile_fields(state)
        state.updated_at = current_dt.isoformat(timespec="seconds")
        self._save_state(state)
        return state

    def load_archive(self) -> list[dict[str, Any]]:
        archive_path = self.config.paths.archive_file_path
        if not archive_path.exists():
            return []
        raw = json.loads(archive_path.read_text(encoding="utf-8"))
        return list(raw.get("records", []))

    def _consume_mobile_prev_day(self, state: HabitState) -> bool:
        """Archive and credit a previous day stashed by mobile self-rollover."""
        if not state.prev_day:
            return False
        prev_date_str = str(state.prev_day.get("logical_date", "")).strip()
        if not prev_date_str:
            state.prev_day = None
            return True

        prev_state = HabitState(
            logical_date=prev_date_str,
            completed_ids=list(dict.fromkeys(_normalize_id_list(state.prev_day.get("completed_ids")))),
            streak_days=state.streak_days,
            last_completed_date=state.last_completed_date,
        )
        self._recalculate_streak_for_today(prev_state)
        self._append_to_archive(prev_state)

        state.streak_days = prev_state.streak_days
        state.last_completed_date = prev_state.last_completed_date
        if state.last_completed_date:
            gap_days = (
                date.fromisoformat(state.logical_date) - date.fromisoformat(state.last_completed_date)
            ).days
            if gap_days > 1:
                state.streak_days = 0
        else:
            state.streak_days = 0

        state.prev_day = None
        return True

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

    def _enrich_mobile_fields(self, state: HabitState) -> None:
        """Populate human-friendly summary fields for iOS Shortcuts / Android MacroDroid."""
        done_core = self.count_completed_core_tasks(state)
        target_core = self.config.min_core_tasks_for_silent
        state.core_progress = f"{done_core}/{target_core}"
        state.remaining_core_titles = [
            task.title
            for task in self.config.immediate_tasks
            if task.id not in state.completed_ids
        ]

    def _save_state(self, state: HabitState) -> None:
        _atomic_write_json(self.config.paths.state_file_path, state.to_dict(), compact=True)
