"""Non-blocking countdown timer state and CustomTkinter inline widget."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import customtkinter as ctk


def format_mm_ss(total_seconds: int) -> str:
    """Format non-negative seconds into MM:SS."""
    clamped = max(0, int(total_seconds))
    minutes, seconds = divmod(clamped, 60)
    return f"{minutes:02d}:{seconds:02d}"


def format_capsule_text(
    done_core: int, target_core: int, active_timer_seconds: int | None = None
) -> str:
    """Show active countdown in capsule mode when a timer is running."""
    if active_timer_seconds is not None:
        return f"⏱ {format_mm_ss(active_timer_seconds)}"
    return f"⚓ 核心 {done_core}/{target_core}"


@dataclass
class CountdownState:
    """Pure, GUI-free countdown state machine for deterministic unit testing."""

    duration_seconds: int
    remaining_seconds: int = 0
    running: bool = False

    def __post_init__(self) -> None:
        if self.remaining_seconds <= 0:
            self.remaining_seconds = self.duration_seconds

    def start(self) -> None:
        if self.remaining_seconds <= 0:
            self.remaining_seconds = self.duration_seconds
        self.running = True

    def pause(self) -> None:
        self.running = False

    def reset(self) -> None:
        self.running = False
        self.remaining_seconds = self.duration_seconds

    def tick(self) -> bool:
        """Advance timer by 1 second. Returns True on the exact tick it completes."""
        if not self.running:
            return False
        if self.remaining_seconds > 0:
            self.remaining_seconds -= 1
        if self.remaining_seconds == 0:
            self.running = False
            return True
        return False


class InlineTimerWidget(ctk.CTkFrame):
    """Compact non-blocking MM:SS timer driven by Tkinter's after() loop."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        *,
        minutes: int,
        on_complete: Callable[[], None],
        on_state_change: Callable[[InlineTimerWidget], None] | None = None,
    ) -> None:
        super().__init__(master, fg_color="transparent")
        self.timer_state = CountdownState(duration_seconds=max(1, minutes) * 60)
        self._on_complete = on_complete
        self._on_state_change = on_state_change
        self._tick_job: str | None = None

        self.time_label = ctk.CTkLabel(
            self,
            text=format_mm_ss(self.timer_state.remaining_seconds),
            font=ctk.CTkFont(family="Consolas", size=12, weight="bold"),
            text_color="#38BDF8",
            width=46,
        )
        self.time_label.pack(side="left", padx=(0, 6))

        self.toggle_btn = ctk.CTkButton(
            self,
            text="開始",
            command=self._toggle,
            width=48,
            height=24,
            corner_radius=6,
            fg_color="#334155",
            hover_color="#475569",
            text_color="#F8FAFC",
            font=ctk.CTkFont(family="Segoe UI", size=11),
        )
        self.toggle_btn.pack(side="left", padx=(0, 4))

        self.reset_btn = ctk.CTkButton(
            self,
            text="↻",
            command=self.reset,
            width=26,
            height=24,
            corner_radius=6,
            fg_color="transparent",
            hover_color="#334155",
            border_width=1,
            border_color="#334155",
            text_color="#94A3B8",
            font=ctk.CTkFont(family="Segoe UI", size=11),
        )
        self.reset_btn.pack(side="left")

    @property
    def is_running(self) -> bool:
        return self.timer_state.running

    @property
    def remaining_seconds(self) -> int:
        return self.timer_state.remaining_seconds

    def _notify_change(self) -> None:
        if self._on_state_change is not None:
            self._on_state_change(self)

    def _toggle(self) -> None:
        if self.timer_state.running:
            self.timer_state.pause()
            self._cancel_tick()
            self.toggle_btn.configure(text="繼續")
        else:
            self.timer_state.start()
            self.toggle_btn.configure(text="暫停")
            self._schedule_tick()
        self._refresh_label()
        self._notify_change()

    def reset(self) -> None:
        self._cancel_tick()
        self.timer_state.reset()
        self.toggle_btn.configure(text="開始")
        self._refresh_label()
        self._notify_change()

    def stop(self) -> None:
        self._cancel_tick()
        self.timer_state.pause()
        self._notify_change()

    def _schedule_tick(self) -> None:
        self._cancel_tick()
        self._tick_job = self.after(1000, self._on_tick)

    def _on_tick(self) -> None:
        self._tick_job = None
        completed = self.timer_state.tick()
        self._refresh_label()
        self._notify_change()
        if completed:
            self.toggle_btn.configure(text="開始")
            self._on_complete()
        elif self.timer_state.running:
            self._schedule_tick()

    def _cancel_tick(self) -> None:
        if self._tick_job is not None:
            self.after_cancel(self._tick_job)
            self._tick_job = None

    def _refresh_label(self) -> None:
        self.time_label.configure(text=format_mm_ss(self.timer_state.remaining_seconds))
