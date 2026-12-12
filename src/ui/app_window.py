"""CustomTkinter modern dark card UI and 3-stage window state machine."""

from __future__ import annotations

import customtkinter as ctk

from src.core.config import AppConfig
from src.core.storage import HabitState, HabitStateStore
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
BORDER_SUBTLE = "#334155"
TEXT_PRIMARY = "#F8FAFC"
TEXT_MUTED = "#94A3B8"
ACCENT_SKY = "#38BDF8"
ACCENT_DONE = "#22C55E"

CARD_WIDTH = 440
CARD_HEIGHT = 420
CAPSULE_WIDTH = 152
CAPSULE_HEIGHT = 44
DRAG_THRESHOLD_PX = 5
SLEEP_POLL_INTERVAL_MS = 30_000


class HabitAnchorApp(ctk.CTk):
    """Main desktop window implementing CARD -> CAPSULE -> SLEEPING transitions."""

    def __init__(
        self,
        config: AppConfig,
        store: HabitStateStore,
        ui_state_store: UIStateStore,
        *,
        force: bool = False,
    ) -> None:
        super().__init__()
        ctk.set_appearance_mode("dark")

        self.app_config = config
        self.store = store
        self.ui_state_store = ui_state_store
        self.habit_state: HabitState = self.store.load_or_rollover()
        self.window_mode: WindowMode = WindowMode.SLEEPING

        self._topmost_job: str | None = None
        self._sleep_poll_job: str | None = None
        self._drag_origin: tuple[int, int] = (0, 0)
        self._drag_moved: bool = False

        self.title("HabitAnchor")
        self.configure(fg_color=BG_ROOT)
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self._on_close_requested)

        self._checkbox_vars: dict[str, ctk.BooleanVar] = {}
        self._build_card_view()
        self._build_capsule_view()
        self._sync_ui_from_state()

        if self.store.should_show_window(self.habit_state, force=force):
            self.transition_to(WindowMode.CARD)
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
        header.pack(fill="x", padx=20, pady=(18, 8))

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
        self.subtitle_label.pack(fill="x", padx=20, pady=(0, 12))

        # Core tasks container (Stage 3: interactive checkboxes wired to HabitStateStore)
        tasks_box = ctk.CTkFrame(self.card_frame, fg_color=BG_ROOT, corner_radius=12)
        tasks_box.pack(fill="both", expand=True, padx=20, pady=(0, 14))

        ctk.CTkLabel(
            tasks_box,
            text="開機核心任務",
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            text_color=TEXT_MUTED,
            anchor="w",
        ).pack(fill="x", padx=14, pady=(12, 6))

        for task in self.app_config.immediate_tasks:
            var = ctk.BooleanVar(value=task.id in self.habit_state.completed_ids)
            self._checkbox_vars[task.id] = var
            cb = ctk.CTkCheckBox(
                tasks_box,
                text=task.title,
                variable=var,
                command=lambda tid=task.id: self._on_toggle_task(tid),
                font=ctk.CTkFont(family="Segoe UI", size=14),
                text_color=TEXT_PRIMARY,
                fg_color=ACCENT_DONE,
                hover_color="#16A34A",
                border_color=BORDER_SUBTLE,
                corner_radius=6,
            )
            cb.pack(fill="x", padx=14, pady=8)

        # Action bar
        footer = ctk.CTkFrame(self.card_frame, fg_color="transparent")
        footer.pack(fill="x", padx=20, pady=(0, 18))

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
            text="結束",
            command=self.destroy,
            fg_color="transparent",
            hover_color=BORDER_SUBTLE,
            border_width=1,
            border_color=BORDER_SUBTLE,
            text_color=TEXT_MUTED,
            font=ctk.CTkFont(family="Segoe UI", size=13),
            corner_radius=10,
            width=72,
            height=36,
        ).pack(side="right")

    def _build_capsule_view(self) -> None:
        self.capsule_frame = ctk.CTkFrame(
            self,
            fg_color=BG_CAPSULE,
            corner_radius=22,
            border_width=1,
            border_color=ACCENT_SKY,
        )

        self.capsule_label = ctk.CTkLabel(
            self.capsule_frame,
            text="⚓ 0/3",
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

    def transition_to(self, target: WindowMode) -> None:
        self._cancel_timers()
        self.window_mode = target

        if target == WindowMode.CARD:
            self.capsule_frame.pack_forget()
            self.card_frame.pack(fill="both", expand=True, padx=12, pady=12)

            self.overrideredirect(False)
            work_area = get_windows_work_area(self.winfo_screenwidth(), self.winfo_screenheight())
            phys_w, phys_h = self._scaled_size(CARD_WIDTH, CARD_HEIGHT)
            x, y = compute_centered_position(work_area, phys_w, phys_h)
            self.geometry(f"{CARD_WIDTH}x{CARD_HEIGHT}+{x}+{y}")
            self.deiconify()
            self.lift()

            # Stay topmost briefly so the cue is obvious, then step back politely
            self.attributes("-topmost", True)
            self._topmost_job = self.after(
                max(0, self.app_config.topmost_seconds) * 1000, self._release_topmost
            )

        elif target == WindowMode.CAPSULE:
            self.card_frame.pack_forget()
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

        elif target == WindowMode.SLEEPING:
            self.withdraw()
            self._schedule_sleep_poll()

    def _release_topmost(self) -> None:
        self._topmost_job = None
        if self.window_mode == WindowMode.CARD:
            self.attributes("-topmost", False)

    def _schedule_sleep_poll(self) -> None:
        """Poll logical day rollover periodically so Windows sleep/hibernate never misses 04:00."""
        self._sleep_poll_job = self.after(SLEEP_POLL_INTERVAL_MS, self._check_wake_from_sleep)

    def _check_wake_from_sleep(self) -> None:
        self._sleep_poll_job = None
        if self.window_mode != WindowMode.SLEEPING:
            return
        self.habit_state = self.store.load_or_rollover()
        if self.store.should_show_window(self.habit_state, force=False):
            self._sync_ui_from_state()
            self.transition_to(WindowMode.CARD)
        else:
            self._schedule_sleep_poll()

    def _cancel_timers(self) -> None:
        if self._topmost_job is not None:
            self.after_cancel(self._topmost_job)
            self._topmost_job = None
        if self._sleep_poll_job is not None:
            self.after_cancel(self._sleep_poll_job)
            self._sleep_poll_job = None

    # ------------------------------------------------------------------
    # Event Handlers
    # ------------------------------------------------------------------
    def _on_toggle_task(self, task_id: str) -> None:
        self.habit_state = self.store.toggle_task(task_id)
        self._sync_ui_from_state()
        if not self.store.should_show_window(self.habit_state, force=False):
            self.transition_to(WindowMode.SLEEPING)

    def _on_close_requested(self) -> None:
        """Clicking the window X collapses into the edge capsule instead of losing the cue."""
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

    def _sync_ui_from_state(self) -> None:
        done_core = self.store.count_completed_core_tasks(self.habit_state)
        target_core = self.app_config.min_core_tasks_for_silent
        self.streak_badge.configure(text=f"🔥 連勝 {self.habit_state.streak_days} 天")
        self.subtitle_label.configure(
            text=f"邏輯日 {self.habit_state.logical_date}  •  核心進度 {done_core}/{target_core}"
        )
        self.capsule_label.configure(text=f"⚓ 核心 {done_core}/{target_core}")
        for task_id, var in self._checkbox_vars.items():
            var.set(task_id in self.habit_state.completed_ids)
