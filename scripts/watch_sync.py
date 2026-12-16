"""Lightweight real-time monitor for testing mobile -> PC habits_state.json sync."""

from __future__ import annotations

import json
import sys
import time
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.core.config import load_config
from src.core.paths import get_config_paths


def read_snapshot(path: Path) -> str:
    if not path.exists():
        return "(file does not exist yet)"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return (
            f"date={data.get('logical_date')} | "
            f"completed={data.get('completed_ids')} | "
            f"progress={data.get('core_progress')} | "
            f"streak={data.get('streak_days')} | "
            f"prev_day={'yes' if data.get('prev_day') else 'no'}"
        )
    except Exception as exc:
        return f"(read error: {exc})"


def main() -> None:
    config_path, example_path = get_config_paths()
    config = load_config(config_path=config_path, example_path=example_path)
    target = config.paths.state_file_path

    print("=== HabitAnchor Sync Watcher ===")
    print(f"Config : {config_path}")
    print(f"Target : {target}")
    print("Waiting for changes from iOS / Android... (Press Ctrl+C to stop)\n")

    last_mtime = target.stat().st_mtime_ns if target.exists() else None
    print(f"[{datetime.now().strftime('%H:%M:%S')}] Initial : {read_snapshot(target)}")

    try:
        while True:
            time.sleep(2)
            cur_mtime = target.stat().st_mtime_ns if target.exists() else None
            if cur_mtime != last_mtime:
                last_mtime = cur_mtime
                print(f"[{datetime.now().strftime('%H:%M:%S')}] SYNCED! : {read_snapshot(target)}")
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
