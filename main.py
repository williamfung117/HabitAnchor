"""HabitAnchor application entry point."""

from __future__ import annotations

import argparse

from src.core.config import load_config
from src.core.paths import get_config_paths, get_ui_state_path
from src.core.storage import HabitStateStore
from src.tray.system_tray import SystemTrayController
from src.ui.app_window import HabitAnchorApp
from src.ui.window_state import UIStateStore, WindowMode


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
    config_path, example_path = get_config_paths()
    config = load_config(config_path=config_path, example_path=example_path)
    store = HabitStateStore(config)
    ui_state_store = UIStateStore(get_ui_state_path())

    tray_holder: dict[str, SystemTrayController | None] = {"tray": None}

    app = HabitAnchorApp(
        config=config,
        store=store,
        ui_state_store=ui_state_store,
        force=args.force,
        on_exit_callback=lambda: tray_holder["tray"].stop() if tray_holder["tray"] else None,
    )

    # All pystray callbacks run on a background thread -> marshal back onto Tk main thread via after(0, ...)
    tray = SystemTrayController(
        on_show_card=lambda: app.after(0, lambda: app.transition_to(WindowMode.CARD)),
        on_show_capsule=lambda: app.after(0, lambda: app.transition_to(WindowMode.CAPSULE)),
        on_quit=lambda: app.after(0, app.quit_app),
    )
    tray_holder["tray"] = tray
    tray.start()

    try:
        app.mainloop()
    finally:
        tray.stop()


if __name__ == "__main__":
    main()
