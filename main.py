import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import threading
from datetime import datetime
from tkinter import filedialog
import customtkinter as ctk

from core.config_mgr import load_config, save_config
from core.validator import validate_pasted_ips, FlaggedEntry
from core.processor import (
    TicketBatch,
    load_ip_set_from_excel,
    process_batches,
    export_arbor_report,
)

# ==================== VS CODE DARK+ COLOR PALETTE ====================
PALETTE = {
    "bg_root": "#1E1E1E",          # VS Code Editor Background
    "bg_card": "#252526",          # VS Code Sidebar / Panel
    "bg_card_hover": "#2D333B",    # Smooth Hover Target
    "bg_input": "#181818",         # VS Code Deep Input Box
    "border": "#3C3C3C",           # VS Code Subtle Border
    "accent": "#007ACC",           # VS Code Status / Primary Blue
    "accent_hover": "#1C97EA",     # VS Code Hover Blue
    "accent_text": "#FFFFFF",      # Crisp White on Blue
    "btn_sec": "#333333",          # VS Code Secondary Button
    "btn_sec_hover": "#454545",    # VS Code Secondary Hover
    "text_primary": "#CCCCCC",     # VS Code Foreground Text
    "text_bright": "#FFFFFF",      # Active / Heading White
    "text_muted": "#858585",       # VS Code Comment / Muted Gray
    "teal": "#4EC9B0",             # VS Code Type / Success Teal
    "warning": "#CE9178",          # VS Code String / Warning Peach
    "danger": "#F14C4C",           # VS Code Error Red
    "danger_hover": "#C93838",
}


def _hex_to_rgb(hex_col: str) -> tuple[int, int, int]:
    hex_col = hex_col.lstrip("#")
    return tuple(int(hex_col[i : i + 2], 16) for i in (0, 2, 4))


def _rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    return "#{:02x}{:02x}{:02x}".format(*rgb)


def _lerp_color(c1: str, c2: str, t: float) -> str:
    r1, g1, b1 = _hex_to_rgb(c1)
    r2, g2, b2 = _hex_to_rgb(c2)
    return _rgb_to_hex((
        int(r1 + (r2 - r1) * t),
        int(g1 + (g2 - g1) * t),
        int(b1 + (b2 - b1) * t),
    ))


def detect_current_shift() -> str:
    """Auto-detects shift based on 7-3, 2-10, 10-7 schedule."""
    hour = datetime.now().hour
    if 7 <= hour < 14:
        return "Morning"
    elif 14 <= hour < 22:
        return "Afternoon"
    return "Night"


class QueuedTicketRow(ctk.CTkFrame):
    """
    Interactive queue card with smooth animated hover transition and zero-flicker
    in-place state updates (no widget destruction on click).
    """

    def __init__(self, master, index: int, batch: TicketBatch, on_edit, on_delete, is_editing: bool = False):
        super().__init__(
            master,
            fg_color=PALETTE["bg_input"],
            border_width=1,
            border_color=PALETTE["border"],
            corner_radius=6,
            cursor="hand2",
        )
        self.index = index
        self.on_edit = on_edit
        self.on_delete = on_delete
        self.is_editing = is_editing
        self._hovered = False
        self._anim_progress = 0.0
        self._anim_job = None

        self.grid_columnconfigure(1, weight=1)

        self.badge = ctk.CTkLabel(
            self,
            text="",
            fg_color=PALETTE["btn_sec"],
            text_color=PALETTE["teal"],
            corner_radius=4,
            padx=8,
            pady=2,
            font=ctk.CTkFont(size=11, weight="bold"),
        )
        self.badge.grid(row=0, column=0, padx=(8, 8), pady=6)

        self.info_lbl = ctk.CTkLabel(
            self,
            text="",
            text_color=PALETTE["text_primary"],
            anchor="w",
            font=ctk.CTkFont(size=12),
        )
        self.info_lbl.grid(row=0, column=1, sticky="ew", pady=6)

        self.del_btn = ctk.CTkButton(
            self,
            text="✕",
            width=26,
            height=24,
            corner_radius=4,
            fg_color="transparent",
            hover_color=PALETTE["danger"],
            text_color=PALETTE["text_muted"],
            font=ctk.CTkFont(size=12, weight="bold"),
            command=lambda: self.on_delete(self.index),
        )
        self.del_btn.grid(row=0, column=2, padx=(4, 6), pady=4)

        for widget in (self, self.badge, self.info_lbl):
            widget.bind("<Enter>", self._on_enter)
            widget.bind("<Leave>", self._on_leave)
            widget.bind("<Button-1>", self._on_click)

        self.update_state(index, batch, is_editing)

    def update_state(self, index: int, batch: TicketBatch, is_editing: bool):
        """Updates text and colors in-place without recreating widgets."""
        self.index = index
        self.is_editing = is_editing

        self.badge.configure(text=f"#{index + 1}  {batch.shift.upper()}")
        status_suffix = "  (Editing...)" if is_editing else "  — Click to edit"
        self.info_lbl.configure(
            text=f"{batch.req_type}: {batch.req_id}   •   {len(batch.ips)} valid IP(s){status_suffix}",
            text_color=PALETTE["text_bright"] if is_editing else PALETTE["text_primary"],
            font=ctk.CTkFont(size=12, weight="bold" if is_editing else "normal"),
        )

        if is_editing:
            self._cancel_anim()
            self._anim_progress = 1.0
            self.configure(fg_color=PALETTE["bg_card_hover"], border_color=PALETTE["accent"])
        elif not self._hovered:
            self._cancel_anim()
            self._anim_progress = 0.0
            self.configure(fg_color=PALETTE["bg_input"], border_color=PALETTE["border"])

    def _cancel_anim(self):
        if self._anim_job is not None:
            try:
                self.after_cancel(self._anim_job)
            except Exception:
                pass
            self._anim_job = None

    def _animate_to(self, target: float):
        self._cancel_anim()
        step = 0.22 if target > self._anim_progress else -0.22
        next_val = max(0.0, min(1.0, self._anim_progress + step))
        self._anim_progress = next_val

        bg = _lerp_color(PALETTE["bg_input"], PALETTE["bg_card_hover"], next_val)
        bd = _lerp_color(PALETTE["border"], PALETTE["accent"], next_val)
        self.configure(fg_color=bg, border_color=bd)

        if abs(target - next_val) > 0.01:
            self._anim_job = self.after(16, lambda: self._animate_to(target))
        else:
            self._anim_job = None

    def _on_enter(self, _event=None):
        self._hovered = True
        if not self.is_editing:
            self._animate_to(1.0)

    def _on_leave(self, _event=None):
        # Ignore leave events triggered when moving pointer onto child labels inside the card
        x, y = self.winfo_pointerxy()
        wx, wy = self.winfo_rootx(), self.winfo_rooty()
        if wx <= x <= wx + self.winfo_width() and wy <= y <= wy + self.winfo_height():
            return
        self._hovered = False
        if not self.is_editing:
            self._animate_to(0.0)

    def _on_click(self, _event=None):
        self.on_edit(self.index)


class ArborFrame(ctk.CTkFrame):
    """
    VS Code Dark+ Arbor IP Blocking component with zero-flicker editing,
    idempotent command generation, and multi-batch shift accumulation.
    """

    def __init__(self, master, **kwargs):
        super().__init__(master, fg_color=PALETTE["bg_root"], **kwargs)
        self.cfg = load_config()
        self.whitelist_set = set()
        self.blacklist_set = set()
        self.wl_loaded = False
        self.bl_loaded = False
        self._toast_after_id = None

        # Active batch queue & persistent row widget pool
        self.batches: list[TicketBatch] = []
        self.row_widgets: list[QueuedTicketRow] = []
        self.empty_queue_lbl: ctk.CTkLabel | None = None
        self.editing_index: int | None = None
        self.flagged_entries: list[FlaggedEntry] = []

        # Current active batch processed results (idempotent on repeated clicks)
        self.current_ip_rows: list[dict] = []
        self.current_shift_rows: list[dict] = []
        self.current_drop_cmds: list[str] = []

        # Committed batches from earlier in the same shift (saved when Clear Active Queue is clicked)
        self.committed_ip_rows: list[dict] = []
        self.committed_shift_rows: list[dict] = []
        self.committed_seen_ips: dict[str, str] = {}
        self.committed_type_counts: dict[str, int] = {"Incident": 0, "SR": 0, "Mail": 0}

        self._build_ui()

        if self.cfg.get("whitelist_path") or self.cfg.get("blacklist_path"):
            self.load_reference_lists_async(silent=True)

    def _notify(self, message: str, level: str = "info", duration_ms: int = 6000):
        color_map = {
            "info": PALETTE["accent"],
            "success": PALETTE["teal"],
            "warning": PALETTE["warning"],
            "error": PALETTE["danger"],
        }
        fg = color_map.get(level, PALETTE["accent"])
        text_col = "#1E1E1E" if level in ("success", "warning") else "#FFFFFF"

        self.status_banner.configure(fg_color=fg)
        self.status_banner_lbl.configure(text=f"  {message}", text_color=text_col)

        if self._toast_after_id is not None:
            try:
                self.after_cancel(self._toast_after_id)
            except Exception:
                pass
        if duration_ms > 0:
            self._toast_after_id = self.after(duration_ms, self._reset_banner)

    def _reset_banner(self):
        self.status_banner.configure(fg_color=PALETTE["accent"])
        self.status_banner_lbl.configure(text="  Ready", text_color="#FFFFFF")

    def _update_session_badge(self):
        total_tickets = len(self.committed_shift_rows) + len(self.current_shift_rows)
        self.session_badge.configure(text=f"Shift Report: {total_tickets} tickets")

    def _build_ui(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(1, weight=1)

        # ==================== 1. TOP CONFIG BAR ====================
        cfg_frame = ctk.CTkFrame(
            self, fg_color=PALETTE["bg_card"], border_width=1, border_color=PALETTE["border"], corner_radius=6
        )
        cfg_frame.grid(row=0, column=0, columnspan=2, sticky="ew", padx=10, pady=(10, 5))
        cfg_frame.grid_columnconfigure(1, weight=1)

        # Whitelist Path (Optional)
        ctk.CTkLabel(
            cfg_frame, text="Whitelist Excel (Optional):", text_color=PALETTE["text_primary"], font=ctk.CTkFont(size=12)
        ).grid(row=0, column=0, padx=(10, 8), pady=(8, 4), sticky="w")
        self.wl_var = ctk.StringVar(value=self.cfg.get("whitelist_path", ""))
        ctk.CTkEntry(
            cfg_frame,
            textvariable=self.wl_var,
            placeholder_text="Optional — Leave blank to skip Whitelist check",
            fg_color=PALETTE["bg_input"],
            border_color=PALETTE["border"],
            text_color=PALETTE["text_primary"],
            corner_radius=4,
        ).grid(row=0, column=1, padx=4, pady=(8, 4), sticky="ew")
        self._styled_sec_btn(cfg_frame, "Browse", self._browse_whitelist, width=75).grid(
            row=0, column=2, padx=4, pady=(8, 4)
        )
        self._styled_sec_btn(cfg_frame, "Clear", lambda: self._clear_path("wl"), width=55).grid(
            row=0, column=3, padx=(2, 8), pady=(8, 4)
        )

        # Blacklist Path (Optional)
        ctk.CTkLabel(
            cfg_frame, text="Blacklist Excel (Optional):", text_color=PALETTE["text_primary"], font=ctk.CTkFont(size=12)
        ).grid(row=1, column=0, padx=(10, 8), pady=4, sticky="w")
        self.bl_var = ctk.StringVar(value=self.cfg.get("blacklist_path", ""))
        ctk.CTkEntry(
            cfg_frame,
            textvariable=self.bl_var,
            placeholder_text="Optional — Leave blank to skip Blacklist check",
            fg_color=PALETTE["bg_input"],
            border_color=PALETTE["border"],
            text_color=PALETTE["text_primary"],
            corner_radius=4,
        ).grid(row=1, column=1, padx=4, pady=4, sticky="ew")
        self._styled_sec_btn(cfg_frame, "Browse", self._browse_blacklist, width=75).grid(row=1, column=2, padx=4, pady=4)
        self._styled_sec_btn(cfg_frame, "Clear", lambda: self._clear_path("bl"), width=55).grid(
            row=1, column=3, padx=(2, 8), pady=4
        )

        # Output Folder
        ctk.CTkLabel(
            cfg_frame, text="Output Folder:", text_color=PALETTE["text_primary"], font=ctk.CTkFont(size=12)
        ).grid(row=2, column=0, padx=(10, 8), pady=(4, 8), sticky="w")
        self.out_var = ctk.StringVar(value=self.cfg.get("output_dir", ""))
        ctk.CTkEntry(
            cfg_frame,
            textvariable=self.out_var,
            fg_color=PALETTE["bg_input"],
            border_color=PALETTE["border"],
            text_color=PALETTE["text_primary"],
            corner_radius=4,
        ).grid(row=2, column=1, padx=4, pady=(4, 8), sticky="ew")
        self._styled_sec_btn(cfg_frame, "Browse", self._browse_output, width=136).grid(
            row=2, column=2, columnspan=2, padx=(4, 8), pady=(4, 8)
        )

        # Load Button & Status
        self.reload_btn = ctk.CTkButton(
            cfg_frame,
            text="Load Reference Lists",
            width=165,
            corner_radius=4,
            fg_color=PALETTE["btn_sec"],
            hover_color=PALETTE["btn_sec_hover"],
            border_width=1,
            border_color=PALETTE["accent"],
            text_color=PALETTE["text_bright"],
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self.load_reference_lists_async,
        )
        self.reload_btn.grid(row=0, column=4, rowspan=2, padx=(4, 10), pady=(8, 4), sticky="ns")

        self.list_status_label = ctk.CTkLabel(
            cfg_frame,
            text="Lists: WL Skipped | BL Skipped",
            text_color=PALETTE["text_muted"],
            font=ctk.CTkFont(size=11, weight="bold"),
        )
        self.list_status_label.grid(row=2, column=4, padx=(4, 10), pady=(2, 8), sticky="w")

        # ==================== 2. LEFT PANEL: TICKET EDITOR & FLAGGED ====================
        left_frame = ctk.CTkFrame(
            self, fg_color=PALETTE["bg_card"], border_width=1, border_color=PALETTE["border"], corner_radius=6
        )
        left_frame.grid(row=1, column=0, sticky="nsew", padx=(10, 5), pady=(5, 6))
        left_frame.grid_columnconfigure(0, weight=1)
        left_frame.grid_rowconfigure(3, weight=2)
        left_frame.grid_rowconfigure(6, weight=1)

        selector_row = ctk.CTkFrame(left_frame, fg_color="transparent")
        selector_row.grid(row=0, column=0, sticky="ew", padx=10, pady=(10, 6))
        selector_row.grid_columnconfigure(0, weight=1)
        selector_row.grid_columnconfigure(1, weight=1)

        self.req_type_seg = ctk.CTkSegmentedButton(
            selector_row,
            values=["Incident", "SR", "Mail"],
            fg_color=PALETTE["bg_input"],
            selected_color=PALETTE["accent"],
            selected_hover_color=PALETTE["accent_hover"],
            unselected_color=PALETTE["bg_input"],
            unselected_hover_color=PALETTE["btn_sec"],
            text_color=PALETTE["text_bright"],
            font=ctk.CTkFont(size=12, weight="bold"),
            corner_radius=4,
        )
        self.req_type_seg.set("Incident")
        self.req_type_seg.grid(row=0, column=0, sticky="ew", padx=(0, 5))

        self.shift_seg = ctk.CTkSegmentedButton(
            selector_row,
            values=["Morning", "Afternoon", "Night"],
            fg_color=PALETTE["bg_input"],
            selected_color=PALETTE["accent"],
            selected_hover_color=PALETTE["accent_hover"],
            unselected_color=PALETTE["bg_input"],
            unselected_hover_color=PALETTE["btn_sec"],
            text_color=PALETTE["text_bright"],
            font=ctk.CTkFont(size=12, weight="bold"),
            corner_radius=4,
        )
        self.shift_seg.set(detect_current_shift())
        self.shift_seg.grid(row=0, column=1, sticky="ew", padx=(5, 0))

        self.req_id_entry = ctk.CTkEntry(
            left_frame,
            height=32,
            placeholder_text="Enter Incident / SR / Mail ID (e.g. 256609107)",
            fg_color=PALETTE["bg_input"],
            border_color=PALETTE["border"],
            text_color=PALETTE["text_bright"],
            font=ctk.CTkFont(size=12),
            corner_radius=4,
        )
        self.req_id_entry.grid(row=1, column=0, sticky="ew", padx=10, pady=(2, 6))

        ctk.CTkLabel(
            left_frame,
            text="Paste IPs (One per line — strict IPv4 only):",
            text_color=PALETTE["text_muted"],
            font=ctk.CTkFont(size=12),
        ).grid(row=2, column=0, sticky="w", padx=10, pady=(0, 2))

        self.ip_input_box = ctk.CTkTextbox(
            left_frame,
            height=150,
            fg_color=PALETTE["bg_input"],
            border_width=1,
            border_color=PALETTE["border"],
            text_color=PALETTE["text_primary"],
            font=ctk.CTkFont(family="Consolas", size=12),
            corner_radius=4,
        )
        self.ip_input_box.grid(row=3, column=0, sticky="nsew", padx=10, pady=4)

        btn_row = ctk.CTkFrame(left_frame, fg_color="transparent")
        btn_row.grid(row=4, column=0, sticky="ew", padx=10, pady=6)

        self.add_save_btn = ctk.CTkButton(
            btn_row,
            text="+ Validate & Add to Queue",
            height=32,
            corner_radius=4,
            fg_color=PALETTE["accent"],
            hover_color=PALETTE["accent_hover"],
            text_color=PALETTE["accent_text"],
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._add_or_save_ticket,
        )
        self.add_save_btn.pack(side="left", padx=(0, 6))

        self.cancel_edit_btn = ctk.CTkButton(
            btn_row,
            text="Cancel Edit",
            width=90,
            height=32,
            corner_radius=4,
            fg_color=PALETTE["btn_sec"],
            hover_color=PALETTE["btn_sec_hover"],
            text_color=PALETTE["text_primary"],
            command=self._cancel_edit,
        )

        self._styled_sec_btn(
            btn_row, "Clear Input", lambda: self.ip_input_box.delete("1.0", "end"), width=90, height=32
        ).pack(side="right")

        # Flagged / Invalid Section
        flag_header = ctk.CTkFrame(left_frame, fg_color="transparent")
        flag_header.grid(row=5, column=0, sticky="ew", padx=10, pady=(6, 0))
        self.flag_label = ctk.CTkLabel(
            flag_header,
            text="Flagged / Non-IPv4 Entries (0):",
            text_color=PALETTE["warning"],
            font=ctk.CTkFont(size=12, weight="bold"),
        )
        self.flag_label.pack(side="left")

        ctk.CTkButton(
            flag_header,
            text="Remove All Flagged",
            width=135,
            height=24,
            corner_radius=4,
            fg_color=PALETTE["danger"],
            hover_color=PALETTE["danger_hover"],
            text_color="#FFFFFF",
            font=ctk.CTkFont(size=11, weight="bold"),
            command=self._clear_flagged,
        ).pack(side="right")

        self.flagged_box = ctk.CTkTextbox(
            left_frame,
            height=105,
            fg_color=PALETTE["bg_input"],
            border_width=1,
            border_color=PALETTE["border"],
            text_color=PALETTE["warning"],
            font=ctk.CTkFont(family="Consolas", size=11),
            corner_radius=4,
        )
        self.flagged_box.grid(row=6, column=0, sticky="nsew", padx=10, pady=(4, 10))
        self.flagged_box.configure(state="disabled")

        # ==================== 3. RIGHT PANEL: ACTIVE QUEUE & SHIFT SESSION ====================
        right_frame = ctk.CTkFrame(
            self, fg_color=PALETTE["bg_card"], border_width=1, border_color=PALETTE["border"], corner_radius=6
        )
        right_frame.grid(row=1, column=1, sticky="nsew", padx=(5, 10), pady=(5, 6))
        right_frame.grid_columnconfigure(0, weight=1)
        right_frame.grid_rowconfigure(1, weight=1)
        right_frame.grid_rowconfigure(4, weight=2)

        q_header = ctk.CTkFrame(right_frame, fg_color="transparent")
        q_header.grid(row=0, column=0, sticky="ew", padx=10, pady=(10, 2))
        self.queue_label = ctk.CTkLabel(
            q_header,
            text="Active Queue (0) — Click ticket to edit:",
            text_color=PALETTE["text_bright"],
            font=ctk.CTkFont(size=12, weight="bold"),
        )
        self.queue_label.pack(side="left")
        self._styled_sec_btn(q_header, "Clear Active Queue", self._clear_active_queue, width=125, height=24).pack(
            side="right"
        )

        self.queue_scroll = ctk.CTkScrollableFrame(
            right_frame,
            height=130,
            fg_color=PALETTE["bg_input"],
            border_width=1,
            border_color=PALETTE["border"],
            corner_radius=4,
        )
        self.queue_scroll.grid(row=1, column=0, sticky="nsew", padx=10, pady=4)
        self.queue_scroll.grid_columnconfigure(0, weight=1)
        self._sync_queue_ui()

        # Process & Export Row
        action_row = ctk.CTkFrame(right_frame, fg_color="transparent")
        action_row.grid(row=2, column=0, sticky="ew", padx=10, pady=6)

        self.process_btn = ctk.CTkButton(
            action_row,
            text="▶ Process & Generate Commands",
            height=34,
            corner_radius=4,
            fg_color=PALETTE["accent"],
            hover_color=PALETTE["accent_hover"],
            text_color=PALETTE["accent_text"],
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._run_check,
        )
        self.process_btn.pack(side="left", padx=(0, 8))

        self.session_badge = ctk.CTkLabel(
            action_row,
            text="Shift Report: 0 tickets",
            text_color=PALETTE["teal"],
            font=ctk.CTkFont(size=11, weight="bold"),
        )
        self.session_badge.pack(side="left", padx=6)

        self._styled_sec_btn(action_row, "Reset Shift", self._reset_full_session, width=82, height=34).pack(
            side="right", padx=(6, 0)
        )

        ctk.CTkButton(
            action_row,
            text="Export Excel Report",
            height=34,
            corner_radius=4,
            fg_color=PALETTE["btn_sec"],
            hover_color=PALETTE["btn_sec_hover"],
            border_width=1,
            border_color=PALETTE["teal"],
            text_color=PALETTE["text_bright"],
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._export_excel,
        ).pack(side="right")

        # Arbor Drop Commands Header
        cmd_header = ctk.CTkFrame(right_frame, fg_color="transparent")
        cmd_header.grid(row=3, column=0, sticky="ew", padx=10, pady=(4, 0))
        self.cmd_label = ctk.CTkLabel(
            cmd_header,
            text="Current Batch Commands ('drop src <IP>') — 0:",
            text_color=PALETTE["text_bright"],
            font=ctk.CTkFont(size=12, weight="bold"),
        )
        self.cmd_label.pack(side="left")

        ctk.CTkButton(
            cmd_header,
            text="Copy Commands",
            width=120,
            height=26,
            corner_radius=4,
            fg_color=PALETTE["accent"],
            hover_color=PALETTE["accent_hover"],
            text_color=PALETTE["accent_text"],
            font=ctk.CTkFont(size=11, weight="bold"),
            command=self._copy_commands,
        ).pack(side="right")

        self.output_box = ctk.CTkTextbox(
            right_frame,
            height=180,
            fg_color=PALETTE["bg_input"],
            border_width=1,
            border_color=PALETTE["border"],
            text_color=PALETTE["teal"],
            font=ctk.CTkFont(family="Consolas", size=12),
            corner_radius=4,
        )
        self.output_box.grid(row=4, column=0, sticky="nsew", padx=10, pady=(4, 10))

        # ==================== 4. VS CODE BOTTOM STATUS BAR ====================
        self.status_banner = ctk.CTkFrame(self, height=26, fg_color=PALETTE["accent"], corner_radius=0)
        self.status_banner.grid(row=2, column=0, columnspan=2, sticky="ew")
        self.status_banner_lbl = ctk.CTkLabel(
            self.status_banner,
            text="  Ready",
            text_color="#FFFFFF",
            font=ctk.CTkFont(size=12, weight="bold"),
            anchor="w",
        )
        self.status_banner_lbl.pack(side="left", fill="x", expand=True, padx=4, pady=2)

    def _styled_sec_btn(self, parent, text: str, command, width: int = 90, height: int = 28):
        return ctk.CTkButton(
            parent,
            text=text,
            width=width,
            height=height,
            corner_radius=4,
            fg_color=PALETTE["btn_sec"],
            hover_color=PALETTE["btn_sec_hover"],
            border_width=1,
            border_color=PALETTE["border"],
            text_color=PALETTE["text_primary"],
            font=ctk.CTkFont(size=11, weight="bold"),
            command=command,
        )

    # -------------------- File Dialogs & Optional List Loading --------------------
    def _save_current_paths(self):
        self.cfg["whitelist_path"] = self.wl_var.get().strip()
        self.cfg["blacklist_path"] = self.bl_var.get().strip()
        self.cfg["output_dir"] = self.out_var.get().strip()
        save_config(self.cfg)

    def _clear_path(self, which: str):
        if which == "wl":
            self.wl_var.set("")
            self.whitelist_set.clear()
            self.wl_loaded = False
        else:
            self.bl_var.set("")
            self.blacklist_set.clear()
            self.bl_loaded = False
        self._save_current_paths()
        self._update_status_badge()
        self._notify("Cleared reference sheet path.", "info")

    def _browse_whitelist(self):
        path = filedialog.askopenfilename(title="Select Whitelist Excel", filetypes=[("Excel files", "*.xlsx *.xlsm")])
        if path:
            self.wl_var.set(path)
            self._save_current_paths()

    def _browse_blacklist(self):
        path = filedialog.askopenfilename(title="Select Blacklist Excel", filetypes=[("Excel files", "*.xlsx *.xlsm")])
        if path:
            self.bl_var.set(path)
            self._save_current_paths()

    def _browse_output(self):
        folder = filedialog.askdirectory(title="Select Output Folder")
        if folder:
            self.out_var.set(folder)
            self._save_current_paths()

    def _update_status_badge(self):
        wl_txt = f"{len(self.whitelist_set):,} WL" if self.wl_loaded else "WL Skipped"
        bl_txt = f"{len(self.blacklist_set):,} BL" if self.bl_loaded else "BL Skipped"
        color = PALETTE["teal"] if (self.wl_loaded or self.bl_loaded) else PALETTE["text_muted"]
        self.list_status_label.configure(text=f"Lists: {wl_txt} | {bl_txt}", text_color=color)

    def load_reference_lists_async(self, silent: bool = False):
        self._save_current_paths()
        wl_path = self.cfg["whitelist_path"]
        bl_path = self.cfg["blacklist_path"]

        if not wl_path and not bl_path:
            self.whitelist_set.clear()
            self.blacklist_set.clear()
            self.wl_loaded = False
            self.bl_loaded = False
            self._update_status_badge()
            if not silent:
                self._notify("No reference sheets set — running with WL/BL checks skipped.", "info")
            return

        self.reload_btn.configure(state="disabled")
        self.list_status_label.configure(text="Lists: Loading...", text_color=PALETTE["warning"])
        self._notify("Loading reference lists in background...", "info", duration_ms=0)

        def worker():
            try:
                wl = load_ip_set_from_excel(wl_path, "Whitelisted IPs") if wl_path else set()
                bl = load_ip_set_from_excel(bl_path, "Blacklisted IPs") if bl_path else set()
                self.after(0, lambda: self._on_lists_loaded(wl, bool(wl_path), bl, bool(bl_path)))
            except Exception as exc:
                self.after(0, lambda: self._on_lists_error(str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    def _on_lists_loaded(self, wl: set, has_wl: bool, bl: set, has_bl: bool):
        self.whitelist_set = wl
        self.wl_loaded = has_wl
        self.blacklist_set = bl
        self.bl_loaded = has_bl
        self.reload_btn.configure(state="normal")
        self._update_status_badge()
        self._notify(f"Reference lists ready ({len(wl):,} WL | {len(bl):,} BL).", "success")

    def _on_lists_error(self, err_msg: str):
        self.reload_btn.configure(state="normal")
        self.list_status_label.configure(text="Lists: Load Failed", text_color=PALETTE["danger"])
        self._notify(f"Excel load error: {err_msg}", "error", duration_ms=10000)

    # -------------------- Zero-Flicker Queue Sync --------------------
    def _sync_queue_ui(self):
        """
        Updates existing QueuedTicketRow widgets in place instead of destroying/rebuilding,
        eliminating window flicker when clicking or editing tickets.
        """
        self.queue_label.configure(text=f"Active Queue ({len(self.batches)}) — Click ticket to edit:")

        if not self.batches:
            for w in self.row_widgets:
                w.destroy()
            self.row_widgets.clear()
            if self.empty_queue_lbl is None:
                self.empty_queue_lbl = ctk.CTkLabel(
                    self.queue_scroll,
                    text="Active queue is empty. Add tickets on the left to generate commands.",
                    text_color=PALETTE["text_muted"],
                    font=ctk.CTkFont(size=12),
                )
                self.empty_queue_lbl.grid(row=0, column=0, pady=24, padx=10)
            return

        if self.empty_queue_lbl is not None:
            self.empty_queue_lbl.destroy()
            self.empty_queue_lbl = None

        # Trim excess row widgets if a ticket was deleted
        while len(self.row_widgets) > len(self.batches):
            extra = self.row_widgets.pop()
            extra.destroy()

        # Update existing rows in place, append new ones only if needed
        for idx, batch in enumerate(self.batches):
            is_ed = idx == self.editing_index
            if idx < len(self.row_widgets):
                self.row_widgets[idx].update_state(idx, batch, is_ed)
            else:
                row_widget = QueuedTicketRow(
                    self.queue_scroll,
                    index=idx,
                    batch=batch,
                    on_edit=self._start_edit_ticket,
                    on_delete=self._delete_ticket,
                    is_editing=is_ed,
                )
                row_widget.grid(row=idx, column=0, sticky="ew", padx=4, pady=3)
                self.row_widgets.append(row_widget)

    # -------------------- Ticket Add / Edit / Delete --------------------
    def _add_or_save_ticket(self):
        req_type = self.req_type_seg.get()
        req_id = self.req_id_entry.get().strip()
        shift = self.shift_seg.get()
        raw_ips = self.ip_input_box.get("1.0", "end")

        if not req_id:
            self._notify("Enter an Incident / SR / Mail ID first.", "warning")
            return

        valid_ips, newly_flagged = validate_pasted_ips(raw_ips, req_type=req_type, req_id=req_id)

        if newly_flagged:
            self.flagged_entries.extend(newly_flagged)
            self._refresh_flagged_box()

        if not valid_ips:
            self._notify(f"No valid IPv4 found for {req_type} {req_id} ({len(newly_flagged)} flagged).", "warning")
            return

        new_batch = TicketBatch(req_type=req_type, req_id=req_id, shift=shift, ips=valid_ips)

        if self.editing_index is not None and 0 <= self.editing_index < len(self.batches):
            self.batches[self.editing_index] = new_batch
            self._exit_edit_mode()
            self._notify(f"Updated {req_type} {req_id} ({len(valid_ips)} valid IPs).", "success")
        else:
            self.batches.append(new_batch)
            self.req_id_entry.delete(0, "end")
            self.ip_input_box.delete("1.0", "end")
            flag_note = f" | {len(newly_flagged)} flagged" if newly_flagged else ""
            self._notify(f"Added {req_type} {req_id} ({len(valid_ips)} valid IPs{flag_note}).", "success")

        self._sync_queue_ui()

    def _start_edit_ticket(self, index: int):
        if index < 0 or index >= len(self.batches) or self.editing_index == index:
            return
        self.editing_index = index
        batch = self.batches[index]

        self.req_type_seg.set(batch.req_type)
        self.shift_seg.set(batch.shift)
        self.req_id_entry.delete(0, "end")
        self.req_id_entry.insert(0, batch.req_id)

        self.ip_input_box.delete("1.0", "end")
        self.ip_input_box.insert("1.0", "\n".join(batch.ips))

        self.add_save_btn.configure(text="✓ Save Ticket Changes")
        self.cancel_edit_btn.pack(side="left", padx=(0, 6))
        self.process_btn.configure(state="disabled", fg_color=PALETTE["btn_sec"])
        self._sync_queue_ui()
        self._notify(f"Editing {batch.req_type} {batch.req_id} — save or cancel before generating commands.", "info")

    def _cancel_edit(self):
        self._exit_edit_mode()
        self._sync_queue_ui()
        self._notify("Edit cancelled.", "info")

    def _exit_edit_mode(self):
        self.editing_index = None
        self.req_id_entry.delete(0, "end")
        self.ip_input_box.delete("1.0", "end")
        self.add_save_btn.configure(text="+ Validate & Add to Queue")
        self.cancel_edit_btn.pack_forget()
        self.process_btn.configure(state="normal", fg_color=PALETTE["accent"])

    def _delete_ticket(self, index: int):
        if 0 <= index < len(self.batches):
            removed = self.batches.pop(index)
            if self.editing_index == index:
                self._exit_edit_mode()
            elif self.editing_index is not None and index < self.editing_index:
                self.editing_index -= 1
            # Re-evaluate active preview if it was already processed
            if self.current_shift_rows:
                if self.batches:
                    self._run_check(silent_notify=True)
                else:
                    self.current_ip_rows.clear()
                    self.current_shift_rows.clear()
                    self.current_drop_cmds.clear()
                    self.output_box.delete("1.0", "end")
                    self.cmd_label.configure(text="Current Batch Commands ('drop src <IP>') — 0:")
                    self._update_session_badge()
            self._sync_queue_ui()
            self._notify(f"Removed {removed.req_type} {removed.req_id} from active queue.", "info")

    def _refresh_flagged_box(self):
        self.flag_label.configure(text=f"Flagged / Non-IPv4 Entries ({len(self.flagged_entries)}):")
        self.flagged_box.configure(state="normal")
        self.flagged_box.delete("1.0", "end")
        for f in self.flagged_entries:
            ticket_tag = f"{f.req_type}: {f.req_id}" if f.req_id else "Unknown Ticket"
            self.flagged_box.insert("end", f"[{ticket_tag}] [{f.reason}]  {f.raw_value}\n")
        self.flagged_box.configure(state="disabled")

    def _clear_flagged(self):
        self.flagged_entries.clear()
        self._refresh_flagged_box()
        self._notify("Cleared flagged entries.", "info")

    def _clear_active_queue(self):
        """
        Commits the current processed active batch into the Shift Report history
        and clears the active queue so you can start a fresh batch later in the shift.
        """
        if self.editing_index is not None:
            self._notify("Save or cancel the ticket you are editing before clearing the queue.", "warning")
            return

        # Auto-process any unprocessed tickets in active queue before archiving them
        if self.batches and len(self.current_shift_rows) != len(self.batches):
            self._run_check(silent_notify=True)

        if self.current_shift_rows:
            self.committed_ip_rows.extend(self.current_ip_rows)
            self.committed_shift_rows.extend(self.current_shift_rows)
            for row in self.current_ip_rows:
                if row.get("is_new_block"):
                    self.committed_seen_ips[row["ip"]] = row["in_sr"]
            for s in self.current_shift_rows:
                rtype = s["req_type"]
                self.committed_type_counts[rtype] = self.committed_type_counts.get(rtype, 0) + 1

        self.batches.clear()
        self.current_ip_rows.clear()
        self.current_shift_rows.clear()
        self.current_drop_cmds.clear()

        self._sync_queue_ui()
        self._update_session_badge()
        self.output_box.delete("1.0", "end")
        self.cmd_label.configure(text="Current Batch Commands ('drop src <IP>') — 0:")
        self._notify(
            f"Active queue archived & cleared. {len(self.committed_shift_rows)} ticket(s) saved in Shift Report.",
            "success",
        )

    def _reset_full_session(self):
        """Resets everything (active queue + all committed shift history) back to 0."""
        self.batches.clear()
        self._exit_edit_mode()
        self.current_ip_rows.clear()
        self.current_shift_rows.clear()
        self.current_drop_cmds.clear()
        self.committed_ip_rows.clear()
        self.committed_shift_rows.clear()
        self.committed_seen_ips.clear()
        self.committed_type_counts = {"Incident": 0, "SR": 0, "Mail": 0}

        self._sync_queue_ui()
        self._update_session_badge()
        self.output_box.delete("1.0", "end")
        self.cmd_label.configure(text="Current Batch Commands ('drop src <IP>') — 0:")
        self._notify("Full shift session reset to 0 tickets.", "warning")

    # -------------------- Idempotent Lookup & Command Generation --------------------
    def _run_check(self, silent_notify: bool = False):
        if self.editing_index is not None:
            self._notify("Save or cancel the ticket you are currently editing first.", "warning")
            return

        if not self.batches:
            self._notify("Active queue is empty — add at least one ticket first.", "warning")
            return

        if (self.wl_var.get().strip() and not self.wl_loaded) or (
            self.bl_var.get().strip() and not self.bl_loaded
        ):
            self._notify("Click 'Load Reference Lists' first, or clear the file paths above.", "warning")
            return

        report_date = datetime.now().strftime("%d-%m-%Y")
        next_sno = len(self.committed_shift_rows) + 1

        # Recompute cleanly against committed_seen_ips so clicking multiple times is 100% idempotent
        ip_rows, shift_rows, drop_cmds, _, _ = process_batches(
            self.batches,
            self.whitelist_set,
            self.blacklist_set,
            report_date,
            existing_session_ips=self.committed_seen_ips,
            start_sno=next_sno,
            existing_type_counts=self.committed_type_counts,
        )

        for r in ip_rows:
            if not self.wl_loaded:
                r["whitelist_status"] = "Not Checked"
            if not self.bl_loaded:
                r["blacklist_status"] = "Not Checked"

        # Replace (not extend) active batch results so repeated clicks never inflate counts
        self.current_ip_rows = ip_rows
        self.current_shift_rows = shift_rows
        self.current_drop_cmds = drop_cmds

        self._update_session_badge()
        self.cmd_label.configure(text=f"Current Batch Commands ('drop src <IP>') — {len(drop_cmds)}:")
        self.output_box.delete("1.0", "end")
        if drop_cmds:
            self.output_box.insert("1.0", "\n".join(drop_cmds))
        else:
            self.output_box.insert("1.0", "# No new IPs to block in this batch.")

        if not silent_notify:
            total_wl = sum(r["whitelisted_skipped"] for r in shift_rows)
            total_bl = sum(r["already_blacklisted"] for r in shift_rows)
            total_dup = sum(r["batch_duplicates"] for r in shift_rows)
            total_tickets = len(self.committed_shift_rows) + len(self.current_shift_rows)
            self._notify(
                f"Generated {len(drop_cmds)} command(s) | {total_wl} WL | {total_bl} BL | {total_dup} Dup  •  "
                f"Shift Report: {total_tickets} tickets",
                "success",
                duration_ms=9000,
            )

    def _copy_commands(self):
        cmds = "\n".join(self.current_drop_cmds)
        if not cmds:
            self._notify("No 'drop src' commands generated in current batch to copy.", "warning")
            return
        self.clipboard_clear()
        self.clipboard_append(cmds)
        self.update()
        self._notify(f"Copied {len(self.current_drop_cmds)} 'drop src' command(s) to clipboard.", "success")

    def _export_excel(self):
        # Auto-process active queue if user clicked Export directly without clicking Process first
        if self.batches and len(self.current_shift_rows) != len(self.batches):
            self._run_check(silent_notify=True)

        all_ip_rows = self.committed_ip_rows + self.current_ip_rows
        all_shift_rows = self.committed_shift_rows + self.current_shift_rows

        if not all_ip_rows:
            self._notify("Add and process at least one ticket before exporting the Excel report.", "warning")
            return

        self._save_current_paths()
        report_date = datetime.now().strftime("%d-%m-%Y")
        try:
            out_file = export_arbor_report(
                self.cfg["output_dir"], all_ip_rows, all_shift_rows, report_date
            )
            self._notify(f"Exported {len(all_shift_rows)} tickets → {out_file.name}", "success", duration_ms=9000)
        except Exception as exc:
            self._notify(f"Export failed: {exc}", "error", duration_ms=10000)


class ArborStandaloneApp(ctk.CTk):
    def __init__(self):
        ctk.set_appearance_mode("dark")
        super().__init__()
        self.title("Arbor AED — IP Blocking & Validation")
        self.geometry("1160x700")
        self.configure(fg_color=PALETTE["bg_root"])

        frame = ArborFrame(self)
        frame.pack(fill="both", expand=True)


if __name__ == "__main__":
    app = ArborStandaloneApp()
    app.mainloop()