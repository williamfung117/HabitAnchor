"""System tray integration using pystray in a background daemon thread."""

from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path

import pystray
from PIL import Image, ImageDraw


def create_default_tray_image(size: int = 64) -> Image.Image:
    """Render a crisp dark-slate anchor icon in memory when no asset file exists."""
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    # Dark rounded badge background
    pad = 4
    draw.rounded_rectangle(
        [pad, pad, size - pad, size - pad],
        radius=14,
        fill=(15, 23, 42, 255),
        outline=(56, 189, 248, 255),
        width=3,
    )

    # Minimal geometric anchor glyph
    cx = size // 2
    draw.ellipse([cx - 6, 14, cx + 6, 26], outline=(248, 250, 252, 255), width=3)
    draw.line([(cx, 26), (cx, 48)], fill=(248, 250, 252, 255), width=4)
    draw.line([(cx - 12, 32), (cx + 12, 32)], fill=(56, 189, 248, 255), width=3)
    draw.arc([cx - 14, 32, cx + 14, 50], start=0, end=180, fill=(248, 250, 252, 255), width=4)
    return image


def load_tray_image(asset_path: Path | None = None) -> Image.Image:
    if asset_path is not None and asset_path.exists():
        return Image.open(asset_path).convert("RGBA")
    return create_default_tray_image()


class SystemTrayController:
    """Manages the Windows notification area icon on a dedicated daemon thread."""

    def __init__(
        self,
        *,
        on_show_card: Callable[[], None],
        on_show_capsule: Callable[[], None],
        on_quit: Callable[[], None],
        icon_path: Path | None = None,
    ) -> None:
        self._on_show_card = on_show_card
        self._on_show_capsule = on_show_capsule
        self._on_quit = on_quit
        self._icon_image = load_tray_image(icon_path)
        self._icon: pystray.Icon | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._icon is not None:
            return
        menu = pystray.Menu(
            pystray.MenuItem("顯示主卡片", lambda _icon, _item: self._on_show_card(), default=True),
            pystray.MenuItem("切換為停靠膠囊", lambda _icon, _item: self._on_show_capsule()),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("結束 HabitAnchor", lambda _icon, _item: self._on_quit()),
        )
        self._icon = pystray.Icon("HabitAnchor", self._icon_image, "HabitAnchor", menu)
        self._thread = threading.Thread(target=self._icon.run, name="HabitAnchorTray", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._icon is not None:
            icon = self._icon
            self._icon = None
            try:
                icon.stop()
            except Exception:
                pass
