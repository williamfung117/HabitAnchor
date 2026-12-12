"""Window state machine types, work-area geometry math, and local UI state storage."""

from __future__ import annotations

import ctypes
import json
import sys
from ctypes import wintypes
from dataclasses import dataclass
from enum import Enum
from pathlib import Path


class WindowMode(str, Enum):
    """Three-stage window lifecycle states."""

    CARD = "card"
    CAPSULE = "capsule"
    SLEEPING = "sleeping"


@dataclass(frozen=True)
class WorkArea:
    """Usable desktop rectangle excluding the taskbar."""

    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return max(1, self.right - self.left)

    @property
    def height(self) -> int:
        return max(1, self.bottom - self.top)


def get_windows_work_area(fallback_width: int, fallback_height: int) -> WorkArea:
    """Query Windows SPI_GETWORKAREA so centering excludes the taskbar."""
    if sys.platform == "win32":
        rect = wintypes.RECT()
        spi_getworkarea = 0x0030
        if ctypes.windll.user32.SystemParametersInfoW(spi_getworkarea, 0, ctypes.byref(rect), 0):
            return WorkArea(
                left=int(rect.left),
                top=int(rect.top),
                right=int(rect.right),
                bottom=int(rect.bottom),
            )
    return WorkArea(left=0, top=0, right=fallback_width, bottom=fallback_height)


def compute_centered_position(work_area: WorkArea, win_w: int, win_h: int) -> tuple[int, int]:
    """Return top-left (x, y) to center a window inside the usable work area."""
    x = work_area.left + (work_area.width - win_w) // 2
    y = work_area.top + (work_area.height - win_h) // 2
    return clamp_position(work_area, x, y, win_w, win_h)


def compute_default_capsule_position(
    work_area: WorkArea, win_w: int, win_h: int, margin: int = 24
) -> tuple[int, int]:
    """Default dock position: bottom-right corner inside the work area."""
    x = work_area.right - win_w - margin
    y = work_area.bottom - win_h - margin
    return clamp_position(work_area, x, y, win_w, win_h)


def clamp_position(
    work_area: WorkArea, x: int, y: int, win_w: int, win_h: int
) -> tuple[int, int]:
    """Keep a window strictly inside the visible work area (safe for monitor changes)."""
    max_x = max(work_area.left, work_area.right - win_w)
    max_y = max(work_area.top, work_area.bottom - win_h)
    clamped_x = min(max(x, work_area.left), max_x)
    clamped_y = min(max(y, work_area.top), max_y)
    return int(clamped_x), int(clamped_y)


class UIStateStore:
    """Persists local-only UI preferences (such as capsule dock coordinates)."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def load_capsule_position(self) -> tuple[int, int] | None:
        if not self.path.exists():
            return None
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if "capsule_x" in data and "capsule_y" in data:
                return int(data["capsule_x"]), int(data["capsule_y"])
        except (ValueError, OSError, TypeError):
            return None
        return None

    def save_capsule_position(self, x: int, y: int) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"capsule_x": int(x), "capsule_y": int(y)}
        self.path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
