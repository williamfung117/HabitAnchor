"""CustomTkinter modern dark card UI, 3-stage window state machine, and Stage 4 interactions."""

from __future__ import annotations

import sys

import customtkinter as ctk

from src.core.config import AppConfig
from src.core.launcher import open_task_urls
from src.core.storage import HabitState, HabitStateStore
from src.ui.countdown import InlineTimerWidget, format_capsule_text
from src.ui.window_state import (
    UIStateStore,
    WindowMode,
    clamp_position,
    compute_centered_position,
    compute_default_capsule_position,
    get_windows_work_area,
)

# Dark slate design tokens (high-contrast, calm focus palette)
BG_ROOT = "#0F172A"
BG_CARD = "#1E293B"
BG_CAPSULE = "#1E293B"
TRANSPARENT_KEY = "#010203"
BORDER_SUBTLE = "#334155"
TEXT_PRIMARY = "#F8FAFC"
TEXT_MUTED = "#94A3B8"
ACCENT_SKY = "#38BDF8"
ACCENT_DONE = "#22C55E"

CARD_WIDTH = 470
CARD_HEIGHT_COLLAPSED = 400
CARD_HEIGHT_EXPANDED = 580
CAPSULE_WIDTH = 152
CAPSULE_HEIGHT = 44
DRAG_THRESHOLD_PX = 5
SLEEP_POLL_INTERVAL_MS = 30_000
SYNC_POLL_INTERVAL_MS = 5_000


class HabitAnchorApp(ctk.CTk):
    """Main desktop window implementing CARD -> CAPSULE -> SLEEPING transitions."""

    def __init__(
        self,
        config: AppConfig,
        store: HabitStateStore,
        ui_state_store: UIStateStore,
        *,
        force: bool = False,
        on_exit_callback=None,
    ) -> None:
        super().__init__()
        ctk.set_appearance_mode("dark")

        self.app_config = config
        self.store = store
        self.ui_state_store = ui_state_store
        self.habit_state: HabitState = self.store.load_or_rollover()
        self.window_mode: WindowMode = WindowMode.SLEEPING
        self._on_exit_callback = on_exit_callback

        self._topmost_job: str | None = None
        self._sleep_poll_job: str | None = None
        self._snooze_job: str | None = None
        self._sync_poll_job: str | None = None
        self._last_state_mtime_ns: int | None = self.store.get_state_mtime_ns()
        self._drag_origin: tuple[int, int] = (0, 0)
        self._drag_moved: bool = False
        self._card_opened_at: tuple[int, int] | None = None
        self._offline_expanded: bool = False

        self.title("HabitAnchor")
        self.configure(fg_color=BG_ROOT)
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self._on_close_requested)

        self._checkbox_vars: dict[str, ctk.BooleanVar] = {}
        self._timers: list[InlineTimerWidget] = []
        self._active_timer: InlineTimerWidget | None = None
        self._build_card_view()
        self._build_capsule_view()
        self._sync_ui_from_state()

        if self.store.should_show_window(self.habit_state, force=force):
            self.transition_to(WindowMode.CARD, center=True)
        else:
            self.transition_to(WindowMode.SLEEPING)

    # ------------------------------------------------------------------
    # View builders
    # ------------------------------------------------------------------
    def _build_card_view(self) -> None:
        self.card_frame = ctk.CTkFrame(
            self,
            fg_color=BG_CARD,
            corner_radius=16,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )

        # Header
        header = ctk.CTkFrame(self.card_frame, fg_color="transparent")
        header.pack(fill="x", padx=20, pady=(16, 6))

        ctk.CTkLabel(
            header,
            text="⚓ HabitAnchor",
            font=ctk.CTkFont(family="Segoe UI", size=20, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).pack(side="left")

        self.streak_badge = ctk.CTkLabel(
            header,
            text="",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=ACCENT_SKY,
            fg_color=BG_ROOT,
            corner_radius=10,
            padx=10,
            pady=4,
        )
        self.streak_badge.pack(side="right")

        self.subtitle_label = ctk.CTkLabel(
            self.card_frame,
            text="",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_MUTED,
            anchor="w",
        )
        self.subtitle_label.pack(fill="x", padx=20, pady=(0, 10))

        # Section 1: Immediate tasks (expanded by default) with one-click URL launch
        immediate_box = ctk.CTkFrame(self.card_frame, fg_color=BG_ROOT, corner_radius=12)
        immediate_box.pack(fill="x", padx=20, pady=(0, 10))

        ctk.CTkLabel(
            immediate_box,
            text="開機即時區",
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            text_color=ACCENT_SKY,
            anchor="w",
        ).pack(fill="x", padx=14, pady=(10, 4))

        for task in self.app_config.immediate_tasks:
            row = ctk.CTkFrame(immediate_box, fg_color="transparent")
            row.pack(fill="x", padx=14, pady=6)

            var = ctk.BooleanVar(value=task.id in self.habit_state.completed_ids)
            self._checkbox_vars[task.id] = var
            ctk.CTkCheckBox(
                row,
                text=task.title,
                variable=var,
                command=lambda tid=task.id: self._on_toggle_task(tid),
                font=ctk.CTkFont(family="Segoe UI", size=13),
                text_color=TEXT_PRIMARY,
                fg_color=ACCENT_DONE,
                hover_color="#16A34A",
                border_color=BORDER_SUBTLE,
                corner_radius=6,
            ).pack(side="left", fill="x", expand=True)

            if task.urls:
                ctk.CTkButton(
                    row,
                    text="開啟",
                    command=lambda urls=task.urls: self._on_launch_urls(urls),
                    width=54,
                    height=26,
                    corner_radius=8,
                    fg_color="#1E3A5F",
                    hover_color="#0284C7",
                    text_color=TEXT_PRIMARY,
                    font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
                ).pack(side="right", padx=(8, 0))

        # Spacer at bottom of immediate box
        ctk.CTkFrame(immediate_box, height=6, fg_color="transparent").pack()

        # Section 2: Offline tasks (collapsed by default) with inline non-blocking timers
        self.offline_container = ctk.CTkFrame(self.card_frame, fg_color=BG_ROOT, corner_radius=12)
        self.offline_container.pack(fill="x", padx=20, pady=(0, 12))

        self.offline_toggle_btn = ctk.CTkButton(
            self.offline_container,
            text="▸ 今日離線區 (0/4)",
            command=self._toggle_offline_section,
            anchor="w",
            fg_color="transparent",
            hover_color=BORDER_SUBTLE,
            text_color=TEXT_MUTED,
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            height=34,
            corner_radius=10,
        )
        self.offline_toggle_btn.pack(fill="x", padx=6, pady=4)

        self.offline_list_frame = ctk.CTkFrame(self.offline_container, fg_color="transparent")
        for task in self.app_config.offline_tasks:
            row = ctk.CTkFrame(self.offline_list_frame, fg_color="transparent")
            row.pack(fill="x", padx=12, pady=5)

            var = ctk.BooleanVar(value=task.id in self.habit_state.completed_ids)
            self._checkbox_vars[task.id] = var
            ctk.CTkCheckBox(
                row,
                text=task.title,
                variable=var,
                command=lambda tid=task.id: self._on_toggle_task(tid),
                font=ctk.CTkFont(family="Segoe UI", size=13),
                text_color=TEXT_PRIMARY,
                fg_color=ACCENT_DONE,
                hover_color="#16A34A",
                border_color=BORDER_SUBTLE,
                corner_radius=6,
            ).pack(side="left", fill="x", expand=True)

            if task.timer_minutes is not None:
                timer = InlineTimerWidget(
                    row,
                    minutes=task.timer_minutes,
                    on_complete=lambda tid=task.id: self._on_timer_complete(tid),
                    on_state_change=self._on_timer_state_change,
                )
                timer.pack(side="right", padx=(6, 0))
                self._timers.append(timer)

        # Action bar
        footer = ctk.CTkFrame(self.card_frame, fg_color="transparent")
        footer.pack(fill="x", padx=20, pady=(2, 16))

        ctk.CTkButton(
            footer,
            text="收合為停靠膠囊",
            command=lambda: self.transition_to(WindowMode.CAPSULE),
            fg_color=ACCENT_SKY,
            hover_color="#0EA5E9",
            text_color="#0F172A",
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            corner_radius=10,
            height=36,
        ).pack(side="left", expand=True, fill="x", padx=(0, 8))

        ctk.CTkButton(
            footer,
            text=f"稍後 {self.app_config.snooze_minutes} 分鐘",
            command=self.snooze,
            fg_color="transparent",
            hover_color=BORDER_SUBTLE,
            border_width=1,
            border_color=BORDER_SUBTLE,
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            corner_radius=10,
            width=116,
            height=36,
        ).pack(side="right")

    def _build_capsule_view(self) -> None:
        self.capsule_frame = ctk.CTkFrame(
            self,
            bg_color=TRANSPARENT_KEY,
            fg_color=BG_CAPSULE,
            corner_radius=22,
            border_width=2,
            border_color=ACCENT_SKY,
        )

        self.capsule_label = ctk.CTkLabel(
            self.capsule_frame,
            text="⚓ 核心 0/3",
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            text_color=TEXT_PRIMARY,
            cursor="fleur",
        )
        self.capsule_label.pack(expand=True, fill="both", padx=14, pady=6)

        for widget in (self.capsule_frame, self.capsule_label):
            widget.bind("<ButtonPress-1>", self._on_capsule_press)
            widget.bind("<B1-Motion>", self._on_capsule_drag)
            widget.bind("<ButtonRelease-1>", self._on_capsule_release)

    # ------------------------------------------------------------------
    # State Machine Transitions
    # ------------------------------------------------------------------
    def _scaled_size(self, logical_w: int, logical_h: int) -> tuple[int, int]:
        """Convert CustomTkinter logical pixels to actual physical screen pixels."""
        scale = self._get_window_scaling()
        return round(logical_w * scale), round(logical_h * scale)

    def _current_card_height(self) -> int:
        return CARD_HEIGHT_EXPANDED if self._offline_expanded else CARD_HEIGHT_COLLAPSED

    def _set_capsule_transparency(self, enabled: bool) -> None:
        if sys.platform == "win32":
            self.wm_attributes("-transparentcolor", TRANSPARENT_KEY if enabled else "")
        self.configure(fg_color=TRANSPARENT_KEY if enabled else BG_ROOT)

    def transition_to(self, target: WindowMode, *, center: bool = False) -> None:
        previous_mode = self.window_mode
        if previous_mode == WindowMode.CARD and target == WindowMode.CAPSULE:
            if self._card_opened_at is not None:
                cur_x, cur_y = self.winfo_x(), self.winfo_y()
                if (
                    abs(cur_x - self._card_opened_at[0]) >= DRAG_THRESHOLD_PX
                    or abs(cur_y - self._card_opened_at[1]) >= DRAG_THRESHOLD_PX
                ):
                    self.ui_state_store.save_capsule_position(cur_x, cur_y)

        self._cancel_timers()
        self.window_mode = target

        if target == WindowMode.CARD:
            self.habit_state = self.store.load_or_rollover()
            self._sync_ui_from_state()
            self.capsule_frame.pack_forget()
            self._set_capsule_transparency(False)
            self.card_frame.pack(fill="both", expand=True, padx=12, pady=12)

            self.overrideredirect(False)
            card_h = self._current_card_height()
            work_area = get_windows_work_area(self.winfo_screenwidth(), self.winfo_screenheight())
            phys_w, phys_h = self._scaled_size(CARD_WIDTH, card_h)
            saved = None if center else self.ui_state_store.load_capsule_position()
            if saved is not None:
                x, y = clamp_position(work_area, saved[0], saved[1], phys_w, phys_h)
            else:
                x, y = compute_centered_position(work_area, phys_w, phys_h)

            self.geometry(f"{CARD_WIDTH}x{card_h}+{x}+{y}")
            self._card_opened_at = (x, y)
            self.deiconify()
            self.lift()

            self.attributes("-topmost", True)
            self._topmost_job = self.after(
                max(0, self.app_config.topmost_seconds) * 1000, self._release_topmost
            )
            self._last_state_mtime_ns = self.store.get_state_mtime_ns()
            self._schedule_sync_poll()

        elif target == WindowMode.CAPSULE:
            self.card_frame.pack_forget()
            self._set_capsule_transparency(True)
            self.capsule_frame.pack(fill="both", expand=True)

            self.overrideredirect(True)
            work_area = get_windows_work_area(self.winfo_screenwidth(), self.winfo_screenheight())
            phys_w, phys_h = self._scaled_size(CAPSULE_WIDTH, CAPSULE_HEIGHT)
            saved = self.ui_state_store.load_capsule_position()
            if saved is not None:
                x, y = clamp_position(work_area, saved[0], saved[1], phys_w, phys_h)
            else:
                x, y = compute_default_capsule_position(work_area, phys_w, phys_h)

            self.geometry(f"{CAPSULE_WIDTH}x{CAPSULE_HEIGHT}+{x}+{y}")
            self.deiconify()
            self.attributes("-topmost", True)
            self._last_state_mtime_ns = self.store.get_state_mtime_ns()
            self._schedule_sync_poll()

        elif target == WindowMode.SLEEPING:
            self._set_capsule_transparency(False)
            self.withdraw()
            self._schedule_sleep_poll()

    def snooze(self) -> None:
        """Temporarily hide window and re-appear after configured snooze_minutes."""
        self._cancel_timers()
        self.window_mode = WindowMode.SLEEPING
        self.withdraw()
        delay_ms = max(1, self.app_config.snooze_minutes) * 60 * 1000
        self._snooze_job = self.after(delay_ms, self._wake_from_snooze)

    def quit_app(self) -> None:
        """Cleanly cancel all jobs, stop system tray, and destroy window."""
        self._cancel_timers()
        for timer in self._timers:
            timer.stop()
        if self._on_exit_callback is not None:
            self._on_exit_callback()
        self.destroy()

    def _wake_from_snooze(self) -> None:
        self._snooze_job = None
        self.habit_state = self.store.load_or_rollover()
        if self.store.should_show_window(self.habit_state, force=False):
            self.transition_to(WindowMode.CARD, center=True)
        else:
            self.transition_to(WindowMode.SLEEPING)

    def _release_topmost(self) -> None:
        self._topmost_job = None
        if self.window_mode == WindowMode.CARD:
            self.attributes("-topmost", False)

    def _schedule_sleep_poll(self) -> None:
        self._sleep_poll_job = self.after(SLEEP_POLL_INTERVAL_MS, self._check_wake_from_sleep)

    def _check_wake_from_sleep(self) -> None:
        self._sleep_poll_job = None
        if self.window_mode != WindowMode.SLEEPING:
            return
        self.habit_state = self.store.load_or_rollover()
        if self.store.should_show_window(self.habit_state, force=False):
            self._sync_ui_from_state()
            self.transition_to(WindowMode.CARD, center=True)
        else:
            self._schedule_sleep_poll()

    def _schedule_sync_poll(self) -> None:
        """Check local file mtime every 5s so mobile cloud edits reflect immediately."""
        self._sync_poll_job = self.after(SYNC_POLL_INTERVAL_MS, self._check_external_sync)

    def _check_external_sync(self) -> None:
        self._sync_poll_job = None
        if self.window_mode == WindowMode.SLEEPING:
            return
        current_mtime = self.store.get_state_mtime_ns()
        if current_mtime is not None and current_mtime != self._last_state_mtime_ns:
            self.habit_state = self.store.sync_external_changes()
            self._last_state_mtime_ns = self.store.get_state_mtime_ns()
            self._sync_ui_from_state()
            if not self.store.should_show_window(self.habit_state, force=False):
                self.transition_to(WindowMode.SLEEPING)
                return
        self._schedule_sync_poll()

    def _cancel_timers(self) -> None:
        for attr in ("_topmost_job", "_sleep_poll_job", "_snooze_job", "_sync_poll_job"):
            job = getattr(self, attr)
            if job is not None:
                self.after_cancel(job)
                setattr(self, attr, None)

    # ------------------------------------------------------------------
    # Event Handlers
    # ------------------------------------------------------------------
    def _toggle_offline_section(self) -> None:
        self._offline_expanded = not self._offline_expanded
        if self._offline_expanded:
            self.offline_list_frame.pack(fill="x", pady=(0, 8))
        else:
            self.offline_list_frame.pack_forget()
        self._update_offline_header()
        if self.window_mode == WindowMode.CARD:
            card_h = self._current_card_height()
            work_area = get_windows_work_area(self.winfo_screenwidth(), self.winfo_screenheight())
            phys_w, phys_h = self._scaled_size(CARD_WIDTH, card_h)
            x, y = clamp_position(work_area, self.winfo_x(), self.winfo_y(), phys_w, phys_h)
            self.geometry(f"{CARD_WIDTH}x{card_h}+{x}+{y}")

    def _on_timer_state_change(self, timer: InlineTimerWidget) -> None:
        if timer.is_running:
            self._active_timer = timer
        elif self._active_timer is timer:
            self._active_timer = next((t for t in self._timers if t.is_running), None)
        self._update_capsule_label()

    def _on_launch_urls(self, urls: tuple[str, ...]) -> None:
        open_task_urls(urls)
        self.transition_to(WindowMode.CAPSULE)

    def _on_timer_complete(self, task_id: str) -> None:
        self.bell()
        if task_id not in self.habit_state.completed_ids:
            self._on_toggle_task(task_id)

    def _on_toggle_task(self, task_id: str) -> None:
        self.habit_state = self.store.toggle_task(task_id)
        self._last_state_mtime_ns = self.store.get_state_mtime_ns()
        self._sync_ui_from_state()
        if (
            task_id in {t.id for t in self.app_config.immediate_tasks}
            and not self.store.should_show_window(self.habit_state, force=False)
        ):
            self.transition_to(WindowMode.SLEEPING)

    def _on_close_requested(self) -> None:
        self.transition_to(WindowMode.CAPSULE)

    def _on_capsule_press(self, event) -> None:
        self._drag_origin = (event.x_root, event.y_root)
        self._drag_moved = False

    def _on_capsule_drag(self, event) -> None:
        dx = event.x_root - self._drag_origin[0]
        dy = event.y_root - self._drag_origin[1]
        if abs(dx) >= DRAG_THRESHOLD_PX or abs(dy) >= DRAG_THRESHOLD_PX:
            self._drag_moved = True
        if self._drag_moved:
            new_x = self.winfo_x() + dx
            new_y = self.winfo_y() + dy
            self._drag_origin = (event.x_root, event.y_root)
            self.geometry(f"+{new_x}+{new_y}")

    def _on_capsule_release(self, _event) -> None:
        if self._drag_moved:
            work_area = get_windows_work_area(self.winfo_screenwidth(), self.winfo_screenheight())
            phys_w, phys_h = self._scaled_size(CAPSULE_WIDTH, CAPSULE_HEIGHT)
            actual_w = max(phys_w, self.winfo_width())
            actual_h = max(phys_h, self.winfo_height())
            x, y = clamp_position(
                work_area, self.winfo_x(), self.winfo_y(), actual_w, actual_h
            )
            self.geometry(f"+{x}+{y}")
            self.ui_state_store.save_capsule_position(x, y)
        else:
            self.transition_to(WindowMode.CARD)

    def _update_offline_header(self) -> None:
        offline_ids = {t.id for t in self.app_config.offline_tasks}
        done_offline = sum(1 for tid in self.habit_state.completed_ids if tid in offline_ids)
        arrow = "▾" if self._offline_expanded else "▸"
        self.offline_toggle_btn.configure(
            text=f"{arrow} 今日離線區 ({done_offline}/{len(self.app_config.offline_tasks)})"
        )

    def _update_capsule_label(self) -> None:
        done_core = self.store.count_completed_core_tasks(self.habit_state)
        target_core = self.app_config.min_core_tasks_for_silent
        active_seconds = (
            self._active_timer.remaining_seconds
            if self._active_timer is not None and self._active_timer.is_running
            else None
        )
        text = format_capsule_text(done_core, target_core, active_timer_seconds=active_seconds)
        color = ACCENT_SKY if active_seconds is not None else TEXT_PRIMARY
        self.capsule_label.configure(text=text, text_color=color)

    def _sync_ui_from_state(self) -> None:
        done_core = self.store.count_completed_core_tasks(self.habit_state)
        target_core = self.app_config.min_core_tasks_for_silent
        self.streak_badge.configure(text=f"🔥 連勝 {self.habit_state.streak_days} 天")
        self.subtitle_label.configure(
            text=f"邏輯日 {self.habit_state.logical_date}  •  核心進度 {done_core}/{target_core}"
        )
        self._update_capsule_label()
        self._update_offline_header()
        for task_id, var in self._checkbox_vars.items():
            var.set(task_id in self.habit_state.completed_ids)
