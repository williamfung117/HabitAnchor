"""HabitAnchor application entry point."""

from __future__ import annotations

import argparse
from pathlib import Path

from src.core.config import load_config
from src.core.storage import HabitStateStore
from src.ui.app_window import HabitAnchorApp
from src.ui.window_state import UIStateStore


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="HabitAnchor - Make daily habits obvious.")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Show the card window even if today's minimum core tasks are already completed.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    config = load_config()
    store = HabitStateStore(config)
    ui_state_store = UIStateStore(Path("data/ui_state.json"))

    app = HabitAnchorApp(config=config, store=store, ui_state_store=ui_state_store, force=args.force)
    app.mainloop()


if __name__ == "__main__":
    main()
