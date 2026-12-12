"""Configuration loading, auto-bootstrapping, and URL safety validation."""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from src.core.time_engine import parse_reset_time


@dataclass(frozen=True)
class ImmediateTask:
    id: str
    title: str
    urls: tuple[str, ...]


@dataclass(frozen=True)
class OfflineTask:
    id: str
    title: str
    timer_minutes: int | None = None


@dataclass(frozen=True)
class PathsConfig:
    state_file_path: Path
    archive_file_path: Path


@dataclass(frozen=True)
class AppConfig:
    day_reset_time: str
    min_core_tasks_for_silent: int
    topmost_seconds: int
    snooze_minutes: int
    paths: PathsConfig
    immediate_tasks: tuple[ImmediateTask, ...]
    offline_tasks: tuple[OfflineTask, ...]


def is_safe_https_url(url: str) -> bool:
    """Allow only standard https:// URLs with a valid network host."""
    parsed = urlparse(url.strip())
    return parsed.scheme == "https" and bool(parsed.netloc)


def ensure_config_file(config_path: Path, example_path: Path) -> Path:
    """Copy config.example.json to config.json on first run if missing."""
    if not config_path.exists():
        if not example_path.exists():
            raise FileNotFoundError(f"Template config not found: {example_path}")
        config_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(example_path, config_path)
    return config_path


def _resolve_path(raw_path: str, base_dir: Path) -> Path:
    path = Path(raw_path).expanduser()
    return path if path.is_absolute() else (base_dir / path).resolve()


def load_config(
    config_path: Path = Path("config.json"),
    example_path: Path = Path("config.example.json"),
) -> AppConfig:
    """Ensure config.json exists, then load and validate all settings."""
    ensure_config_file(config_path=config_path, example_path=example_path)
    raw = json.loads(config_path.read_text(encoding="utf-8"))

    reset_time = str(raw.get("day_reset_time", "04:00"))
    parse_reset_time(reset_time)  # Fail fast on malformed HH:MM

    base_dir = config_path.resolve().parent
    raw_paths = raw.get("paths", {})
    paths = PathsConfig(
        state_file_path=_resolve_path(
            raw_paths.get("state_file_path", "./data/habits_state.json"), base_dir
        ),
        archive_file_path=_resolve_path(
            raw_paths.get("archive_file_path", "./data/history_archive.json"), base_dir
        ),
    )

    immediate_tasks: list[ImmediateTask] = []
    for item in raw.get("immediate_tasks", []):
        urls = tuple(item.get("urls", []))
        for url in urls:
            if not is_safe_https_url(url):
                raise ValueError(f"Unsafe or non-HTTPS URL rejected in task '{item.get('id')}': {url}")
        immediate_tasks.append(
            ImmediateTask(
                id=str(item["id"]),
                title=str(item["title"]),
                urls=urls,
            )
        )

    offline_tasks: list[OfflineTask] = []
    for item in raw.get("offline_tasks", []):
        timer = item.get("timer_minutes")
        offline_tasks.append(
            OfflineTask(
                id=str(item["id"]),
                title=str(item["title"]),
                timer_minutes=int(timer) if timer is not None else None,
            )
        )

    return AppConfig(
        day_reset_time=reset_time,
        min_core_tasks_for_silent=int(raw.get("min_core_tasks_for_silent", 3)),
        topmost_seconds=int(raw.get("topmost_seconds", 3)),
        snooze_minutes=int(raw.get("snooze_minutes", 15)),
        paths=paths,
        immediate_tasks=tuple(immediate_tasks),
        offline_tasks=tuple(offline_tasks),
    )
