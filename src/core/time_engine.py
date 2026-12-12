"""Logical day engine with time dependency injection.

A logical day spans from `day_reset_time` (default 04:00) to 03:59:59 of the
next calendar day. Every function accepts an optional `now` datetime so tests
can deterministically verify boundary transitions without mocking system clocks.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta


def parse_reset_time(reset_time_str: str) -> time:
    """Parse an 'HH:MM' 24-hour string into a datetime.time object."""
    parts = reset_time_str.strip().split(":")
    if len(parts) != 2:
        raise ValueError(f"Invalid day_reset_time format '{reset_time_str}'; expected 'HH:MM'.")
    try:
        hour, minute = int(parts[0]), int(parts[1])
        return time(hour=hour, minute=minute)
    except ValueError as exc:
        raise ValueError(f"Invalid day_reset_time value '{reset_time_str}'; expected 00:00-23:59.") from exc


def get_logical_date(now: datetime | None = None, reset_time_str: str = "04:00") -> date:
    """Return the logical date for `now` given the daily reset boundary."""
    current = now if now is not None else datetime.now()
    reset_boundary = parse_reset_time(reset_time_str)
    if current.time() < reset_boundary:
        return current.date() - timedelta(days=1)
    return current.date()


def get_logical_date_str(now: datetime | None = None, reset_time_str: str = "04:00") -> str:
    """Return the logical date formatted as ISO-8601 'YYYY-MM-DD'."""
    return get_logical_date(now=now, reset_time_str=reset_time_str).isoformat()


def seconds_until_next_reset(now: datetime | None = None, reset_time_str: str = "04:00") -> float:
    """Return positive seconds remaining until the next logical day reset."""
    current = now if now is not None else datetime.now()
    reset_boundary = parse_reset_time(reset_time_str)
    candidate = datetime.combine(current.date(), reset_boundary, tzinfo=current.tzinfo)
    if current >= candidate:
        candidate += timedelta(days=1)
    return (candidate - current).total_seconds()
