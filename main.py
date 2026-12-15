import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from datetime import datetime
from PySide6.QtCore import QPoint, QRegularExpression, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygon, QRegularExpressionValidator
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from core.config_mgr import DEFAULT_SIGNATURE, load_config, save_config
from core.validator import check_ips_against_blacklist, validate_pasted_ips, FlaggedEntry
from core.processor import (
    TicketBatch,
    load_ip_set_from_excel,
    process_batches,
    export_arbor_report,
)

SHIFT_BADGE_STYLES = {
    "Morning": ("#FDE68A", "#78350F"),
    "Afternoon": ("#BAE6FD", "#0C4A6E"),
    "Night": ("#DDD6FE", "#3B0764"),
}


def detect_current_shift() -> str:
    hour = datetime.now().hour
    if 7 <= hour < 14:
        return "Morning"
    elif 14 <= hour < 22:
        return "Afternoon"
    return "Night"


def build_shield_icon() -> QIcon:
    pix = QPixmap(64, 64)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)

    p.setBrush(QColor("#007ACC"))
    p.setPen(QPen(QColor("#4EC9B0"), 3))
    p.drawPolygon(QPolygon([
        QPoint(32, 4),
        QPoint(56, 14),
        QPoint(56, 32),
        QPoint(32, 60),
        QPoint(8, 32),
        QPoint(8, 14),
    ]))

    p.setPen(QPen(QColor("#FFFFFF"), 4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPolyline([QPoint(22, 33), QPoint(29, 40), QPoint(43, 24)])
    p.end()
    return QIcon(pix)


def build_closure_texts(req_type: str, target_ips: list[str], signature: str) -> tuple[str, str]:
    """
    Returns (ticket_note_snippet, full_email_draft) with proper singular/plural grammar:
      - 1 IP:   'IP (1.2.3.4) is added to Arbor denylist'
      - 2-4 IPs: 'IPs (1.2.3.4, 5.6.7.8) are added to Arbor denylist'
      - >=5 IPs: 'IPs are added to Arbor denylist'
    """
    ticket_word = "incident" if req_type == "Incident" else "SR"
    count = len(target_ips)

    if count == 1:
        core_clause = f"IP ({target_ips[0]}) is added to Arbor denylist"
    elif 1 < count < 5:
        core_clause = f"IPs ({', '.join(target_ips)}) are added to Arbor denylist"
    else:
        core_clause = "IPs are added to Arbor denylist"

    full_mail = (
        f"Hi Team,\n\n"
        f"As per the trail mail, {core_clause} and {ticket_word} has been closed.\n\n"
        f"{signature}"
    )
    return core_clause, full_mail


VSCODE_DARK_QSS = """
QWidget {
    background-color: #1E1E1E;
    color: #CCCCCC;
    font-family: "Segoe UI", sans-serif;
    font-size: 12px;
}
QFrame#CardPanel {
    background-color: #252526;
    border: 1px solid #3C3C3C;
    border-radius: 6px;
}
QLabel { background-color: transparent; border: none; }
QLabel#SectionTitle { color: #FFFFFF; font-weight: bold; }
QLabel#MutedLabel { color: #858585; }
QLabel#WarningTitle { color: #CE9178; font-weight: bold; }
QLabel#SessionBadge { color: #4EC9B0; font-weight: bold; }

QLineEdit, QPlainTextEdit {
    background-color: #181818;
    color: #E0E0E0;
    border: 1px solid #3C3C3C;
    border-radius: 4px;
    padding: 5px 8px;
    selection-background-color: #007ACC;
    selection-color: #FFFFFF;
}
QLineEdit:focus, QPlainTextEdit:focus { border: 1px solid #007ACC; }

QLineEdit#IdCopyBox {
    background-color: #141414;
    color: #4EC9B0;
    border: 1px solid #007ACC;
    font-family: "Consolas", monospace;
    font-weight: bold;
    font-size: 12px;
}

QPlainTextEdit#CodeOutput { font-family: "Consolas", monospace; color: #4EC9B0; }
QPlainTextEdit#CodeInput { font-family: "Consolas", monospace; }
QPlainTextEdit#FlaggedOutput { font-family: "Consolas", monospace; font-size: 11px; color: #CE9178; }
QPlainTextEdit#MailPreview { font-family: "Segoe UI", sans-serif; font-size: 12px; color: #E8E8E8; }

QPushButton#SegBtn {
    background-color: #181818;
    color: #CCCCCC;
    border: 1px solid #3C3C3C;
    border-radius: 4px;
    padding: 6px 10px;
    font-weight: bold;
}
QPushButton#SegBtn:hover { background-color: #111317; border-color: #555555; }
QPushButton#SegBtn:checked { background-color: #007ACC; color: #FFFFFF; border-color: #007ACC; }

QPushButton#QueueTabBtn {
    background-color: #181818;
    color: #9AA0A6;
    border: 1px solid #3C3C3C;
    border-radius: 4px;
    padding: 5px 12px;
    font-weight: bold;
}
QPushButton#QueueTabBtn:hover { background-color: #111317; color: #FFFFFF; }
QPushButton#QueueTabBtn:checked {
    background-color: #264F78;
    color: #FFFFFF;
    border: 1px solid #007ACC;
}

QPushButton#CustomDropdownBtn {
    background-color: #181818;
    color: #FFFFFF;
    border: 1px solid #454545;
    border-radius: 4px;
    padding: 6px 12px;
    text-align: left;
    font-weight: bold;
}
QPushButton#CustomDropdownBtn:hover {
    background-color: #111317;
    border: 1px solid #007ACC;
}

QPushButton#PrimaryBtn {
    background-color: #007ACC;
    color: #FFFFFF;
    border: none;
    border-radius: 4px;
    padding: 7px 14px;
    font-weight: bold;
}
QPushButton#PrimaryBtn:hover { background-color: #1C97EA; }
QPushButton#PrimaryBtn:pressed { background-color: #005A9E; }
QPushButton#PrimaryBtn:disabled { background-color: #333333; color: #777777; }

QPushButton#SecondaryBtn {
    background-color: #333333;
    color: #E0E0E0;
    border: 1px solid #3C3C3C;
    border-radius: 4px;
    padding: 6px 12px;
    font-weight: bold;
}
QPushButton#SecondaryBtn:hover { background-color: #1F2124; border-color: #666666; }

QPushButton#AccentOutlineBtn {
    background-color: #2D2D30;
    color: #FFFFFF;
    border: 1px solid #007ACC;
    border-radius: 4px;
    padding: 7px 14px;
    font-weight: bold;
}
QPushButton#AccentOutlineBtn:hover { background-color: #1C2530; border-color: #1C97EA; }

QPushButton#DangerBtn {
    background-color: #A12626;
    color: #FFFFFF;
    border: none;
    border-radius: 4px;
    padding: 4px 10px;
    font-weight: bold;
    font-size: 11px;
}
QPushButton#DangerBtn:hover { background-color: #C93838; }

QPushButton#RowCloseBtn {
    background-color: transparent;
    color: #858585;
    border: none;
    border-radius: 4px;
    font-weight: bold;
    font-size: 12px;
}
QPushButton#RowCloseBtn:hover { background-color: #C93838; color: #FFFFFF; }

QListWidget#QueueList {
    background-color: #181818;
    border: 1px solid #3C3C3C;
    border-radius: 4px;
    padding: 4px;
    outline: none;
}
QListWidget#QueueList::item {
    background-color: #252526;
    border: 1px solid #3C3C3C;
    border-radius: 5px;
    margin-bottom: 4px;
}
QListWidget#QueueList::item:hover { background-color: #111317; border: 1px solid #007ACC; }
QListWidget#QueueList::item:selected { background-color: #152638; border: 1px solid #1C97EA; }

QFrame#DropdownPopup {
    background-color: #1E1E1E;
    border: 1px solid #007ACC;
    border-radius: 6px;
}
QListWidget#DropdownMenuList {
    background-color: #1E1E1E;
    border: none;
    padding: 4px;
    outline: none;
}
QListWidget#DropdownMenuList::item {
    background-color: transparent;
    border-radius: 4px;
    margin-bottom: 2px;
}
QListWidget#DropdownMenuList::item:hover {
    background-color: #111317;
}
QListWidget#DropdownMenuList::item:selected {
    background-color: #264F78;
}

QTabWidget::pane {
    border: 1px solid #3C3C3C;
    border-radius: 4px;
    background-color: #1E1E1E;
    top: -1px;
}
QTabBar::tab {
    background-color: #2D2D2D;
    color: #969696;
    border: 1px solid #3C3C3C;
    padding: 6px 14px;
    margin-right: 2px;
    border-top-left-radius: 4px;
    border-top-right-radius: 4px;
    font-weight: bold;
}
QTabBar::tab:selected {
    background-color: #1E1E1E;
    color: #FFFFFF;
    border-bottom-color: #1E1E1E;
    border-top: 2px solid #007ACC;
}
QTabBar::tab:hover:!selected { background-color: #252526; color: #CCCCCC; }

QScrollBar:vertical { background: #181818; width: 10px; }
QScrollBar::handle:vertical { background: #424242; min-height: 24px; border-radius: 5px; }
QScrollBar::handle:vertical:hover { background: #555555; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }

QFrame#StatusBanner { background-color: #007ACC; border: none; }
"""


class QueueItemWidget(QWidget):
    def __init__(self, index: int, batch: TicketBatch, is_editing: bool, on_delete, tag_text: str = ""):
        super().__init__()
        self.setAttribute(Qt.WA_TranslucentBackground)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 5, 6, 5)
        layout.setSpacing(8)

        num_lbl = QLabel(f"#{index + 1}")
        num_lbl.setStyleSheet("color: #858585; font-weight: bold;")
        layout.addWidget(num_lbl)

        bg, fg = SHIFT_BADGE_STYLES.get(batch.shift, ("#E5E7EB", "#1F2937"))
        shift_pill = QLabel(batch.shift.upper())
        shift_pill.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border-radius: 4px; "
            f"padding: 2px 7px; font-size: 10px; font-weight: bold;"
        )
        layout.addWidget(shift_pill)

        suffix = "  [Editing...]" if is_editing else (f"  [{tag_text}]" if tag_text else "")
        info_lbl = QLabel(f"{batch.req_type}: {batch.req_id}   •   {len(batch.ips)} valid IP(s){suffix}")
        info_lbl.setStyleSheet(
            f"color: {'#FFFFFF' if is_editing else '#D4D4D4'}; "
            f"font-weight: {'bold' if is_editing else 'normal'};"
        )
        layout.addWidget(info_lbl, 1)

        if on_delete is not None:
            close_btn = QPushButton("✕")
            close_btn.setObjectName("RowCloseBtn")
            close_btn.setFixedSize(22, 22)
            close_btn.setCursor(Qt.PointingHandCursor)
            close_btn.clicked.connect(lambda: on_delete(index))
            layout.addWidget(close_btn)


class CustomTicketSelector(QWidget):
    """Sleek VS Code styled dropdown button + floating card list for Active Queue tickets."""

    selectionChanged = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._entries: list[tuple[TicketBatch, list[str]]] = []
        self._current_index = -1

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.btn = QPushButton("No active queue tickets  ▾")
        self.btn.setObjectName("CustomDropdownBtn")
        self.btn.setCursor(Qt.PointingHandCursor)
        self.btn.clicked.connect(self._toggle_popup)
        layout.addWidget(self.btn)

        self.popup = QFrame(self, Qt.Popup | Qt.FramelessWindowHint)
        self.popup.setObjectName("DropdownPopup")
        p_layout = QVBoxLayout(self.popup)
        p_layout.setContentsMargins(4, 4, 4, 4)

        self.menu_list = QListWidget()
        self.menu_list.setObjectName("DropdownMenuList")
        self.menu_list.itemClicked.connect(self._on_item_chosen)
        p_layout.addWidget(self.menu_list)

    def currentIndex(self) -> int:
        return self._current_index

    def set_entries(self, entries: list[tuple[TicketBatch, list[str]]], preferred_id: str = ""):
        self._entries = entries
        self.menu_list.clear()

        if not entries:
            self._current_index = -1
            self.btn.setText("No active queue tickets  ▾")
            self.selectionChanged.emit(-1)
            return

        target_idx = len(entries) - 1
        for idx, (b, eff_ips) in enumerate(entries):
            mode_tag = f"{len(eff_ips)} IP(s)" if len(eff_ips) < 5 else f"{len(eff_ips)} IPs (Bulk)"
            item = QListWidgetItem()
            row_w = QueueItemWidget(idx, b, False, None, tag_text=mode_tag)
            item.setSizeHint(row_w.sizeHint())
            self.menu_list.addItem(item)
            self.menu_list.setItemWidget(item, row_w)
            if b.req_id == preferred_id:
                target_idx = idx

        self.set_current_index(target_idx)

    def set_current_index(self, index: int):
        if not (0 <= index < len(self._entries)):
            self._current_index = -1
            self.btn.setText("No active queue tickets  ▾")
            self.selectionChanged.emit(-1)
            return

        self._current_index = index
        b, eff_ips = self._entries[index]
        mode_tag = "With IPs" if 0 < len(eff_ips) < 5 else "No IPs (>=5)"
        self.btn.setText(
            f"#{index + 1}  [{b.shift.upper()}]  {b.req_type}: {b.req_id}  ({len(eff_ips)} IP(s) — {mode_tag})    ▾"
        )
        self.menu_list.setCurrentRow(index)
        self.selectionChanged.emit(index)

    def _toggle_popup(self):
        if not self._entries:
            return
        if self.popup.isVisible():
            self.popup.hide()
            return
        width = max(self.btn.width(), 420)
        row_h = 36
        height = min(len(self._entries) * row_h + 14, 240)
        self.popup.setFixedSize(width, height)
        pos = self.btn.mapToGlobal(QPoint(0, self.btn.height() + 3))
        self.popup.move(pos)
        self.popup.show()

    def _on_item_chosen(self, item: QListWidgetItem):
        idx = self.menu_list.row(item)
        self.popup.hide()
        self.set_current_index(idx)


class ReferenceLoaderThread(QThread):
    finished_ok = Signal(set, bool, set, bool)
    failed = Signal(str)

    def __init__(self, wl_path: str, bl_path: str):
        super().__init__()
        self.wl_path = wl_path
        self.bl_path = bl_path

    def run(self):
        try:
            wl = load_ip_set_from_excel(self.wl_path, "Whitelisted IPs") if self.wl_path else set()
            bl = load_ip_set_from_excel(self.bl_path, "Blacklisted IPs") if self.bl_path else set()
            self.finished_ok.emit(wl, bool(self.wl_path), bl, bool(self.bl_path))
        except Exception as exc:
            self.failed.emit(str(exc))


class ArborWidget(QWidget):
    """Native Qt (PySide6) Arbor IP Blocking, Shift Report Editor & Closure Mail Draft widget."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cfg = load_config()
        self.whitelist_set: set[str] = set()
        self.blacklist_set: set[str] = set()
        self.wl_loaded = False
        self.bl_loaded = False
        self._loader_thread: ReferenceLoaderThread | None = None

        self.batches: list[TicketBatch] = []
        self.committed_batches: list[TicketBatch] = []

        self.editing_target: tuple[str, int] | None = None
        self.flagged_entries: list[FlaggedEntry] = []

        self.current_ip_rows: list[dict] = []
        self.current_shift_rows: list[dict] = []
        self.current_drop_cmds: list[str] = []

        self.committed_ip_rows: list[dict] = []
        self.committed_shift_rows: list[dict] = []
        self.committed_seen_ips: dict[str, str] = {}
        self.committed_type_counts: dict[str, int] = {"Incident": 0, "SR": 0}

        self._active_mail_entries: list[tuple[TicketBatch, list[str]]] = []
        self._current_ticket_note: str = ""

        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(self._reset_banner)

        self._build_ui()

        if self.cfg.get("whitelist_path") or self.cfg.get("blacklist_path"):
            self.load_reference_lists_async(silent=True)

    def _notify(self, message: str, level: str = "info", duration_ms: int = 6000):
        styles = {
            "info": ("#007ACC", "#FFFFFF"),
            "success": ("#4EC9B0", "#1E1E1E"),
            "warning": ("#CE9178", "#1E1E1E"),
            "error": ("#F14C4C", "#FFFFFF"),
        }
        bg, fg = styles.get(level, ("#007ACC", "#FFFFFF"))
        self.status_banner.setStyleSheet(f"QFrame#StatusBanner {{ background-color: {bg}; }}")
        self.status_banner_lbl.setStyleSheet(f"color: {fg}; font-weight: bold;")
        self.status_banner_lbl.setText(f"  {message}")

        self._toast_timer.stop()
        if duration_ms > 0:
            self._toast_timer.start(duration_ms)

    def _reset_banner(self):
        self.status_banner.setStyleSheet("QFrame#StatusBanner { background-color: #007ACC; }")
        self.status_banner_lbl.setStyleSheet("color: #FFFFFF; font-weight: bold;")
        self.status_banner_lbl.setText("  Ready")

    def _make_seg_group(self, options: list[str], default: str) -> tuple[QButtonGroup, QHBoxLayout]:
        group = QButtonGroup(self)
        group.setExclusive(True)
        box = QHBoxLayout()
        box.setSpacing(4)
        for idx, text in enumerate(options):
            btn = QPushButton(text)
            btn.setObjectName("SegBtn")
            btn.setCheckable(True)
            btn.setChecked(text == default)
            group.addButton(btn, idx)
            box.addWidget(btn)
        return group, box

    def _build_ui(self):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        wrapper = QWidget()
        main_layout = QVBoxLayout(wrapper)
        main_layout.setContentsMargins(10, 10, 10, 8)
        main_layout.setSpacing(8)

        # ==================== 1. TOP CONFIG PANEL ====================
        cfg_panel = QFrame()
        cfg_panel.setObjectName("CardPanel")
        cfg_grid = QGridLayout(cfg_panel)
        cfg_grid.setContentsMargins(12, 10, 12, 10)
        cfg_grid.setHorizontalSpacing(8)
        cfg_grid.setVerticalSpacing(6)
        cfg_grid.setColumnStretch(1, 1)

        self.wl_edit = QLineEdit(self.cfg.get("whitelist_path", ""))
        self.wl_edit.setPlaceholderText("Optional — Leave blank to skip Whitelist check")
        self.bl_edit = QLineEdit(self.cfg.get("blacklist_path", ""))
        self.bl_edit.setPlaceholderText("Optional — Leave blank to skip Blacklist check")
        self.out_edit = QLineEdit(self.cfg.get("output_dir", ""))

        rows_spec = [
            ("Whitelist Excel (Optional):", self.wl_edit, self._browse_whitelist, lambda: self._clear_path("wl")),
            ("Blacklist Excel (Optional):", self.bl_edit, self._browse_blacklist, lambda: self._clear_path("bl")),
            ("Output Folder:", self.out_edit, self._browse_output, None),
        ]
        for r_idx, (lbl_txt, edit_widget, browse_fn, clear_fn) in enumerate(rows_spec):
            cfg_grid.addWidget(QLabel(lbl_txt), r_idx, 0)
            cfg_grid.addWidget(edit_widget, r_idx, 1)
            b_btn = QPushButton("Browse")
            b_btn.setObjectName("SecondaryBtn")
            b_btn.clicked.connect(browse_fn)
            if clear_fn:
                cfg_grid.addWidget(b_btn, r_idx, 2)
                c_btn = QPushButton("Clear")
                c_btn.setObjectName("SecondaryBtn")
                c_btn.clicked.connect(clear_fn)
                cfg_grid.addWidget(c_btn, r_idx, 3)
            else:
                cfg_grid.addWidget(b_btn, r_idx, 2, 1, 2)

        self.reload_btn = QPushButton("Load Reference Lists")
        self.reload_btn.setObjectName("AccentOutlineBtn")
        self.reload_btn.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        self.reload_btn.clicked.connect(lambda: self.load_reference_lists_async(silent=False))
        cfg_grid.addWidget(self.reload_btn, 0, 4, 2, 1)

        self.list_status_lbl = QLabel("Lists: WL Skipped | BL Skipped")
        self.list_status_lbl.setObjectName("MutedLabel")
        cfg_grid.addWidget(self.list_status_lbl, 2, 4)

        main_layout.addWidget(cfg_panel)

        # ==================== 2. SPLIT WORKSPACE ====================
        split_row = QHBoxLayout()
        split_row.setSpacing(8)

        # ---------- LEFT PANEL ----------
        left_panel = QFrame()
        left_panel.setObjectName("CardPanel")
        left_layout = QVBoxLayout(left_panel)
        left_layout.setContentsMargins(12, 12, 12, 12)
        left_layout.setSpacing(8)

        seg_row = QHBoxLayout()
        seg_row.setSpacing(10)
        self.req_type_group, req_box = self._make_seg_group(["Incident", "SR"], "Incident")
        self.shift_group, shift_box = self._make_seg_group(["Morning", "Afternoon", "Night"], detect_current_shift())
        seg_row.addLayout(req_box, 1)
        seg_row.addLayout(shift_box, 2)
        left_layout.addLayout(seg_row)

        self.req_id_edit = QLineEdit()
        self.req_id_edit.setPlaceholderText("Enter numeric Incident / SR ID (e.g. 256609107)")
        self.req_id_edit.setValidator(QRegularExpressionValidator(QRegularExpression(r"^\d*$"), self))
        left_layout.addWidget(self.req_id_edit)

        ip_lbl = QLabel("Paste IPs (One per line — public IPv4 only; private/reserved flagged):")
        ip_lbl.setObjectName("MutedLabel")
        left_layout.addWidget(ip_lbl)

        self.ip_input_edit = QPlainTextEdit()
        self.ip_input_edit.setObjectName("CodeInput")
        self.ip_input_edit.setPlaceholderText("Paste IPv4 addresses here...")
        left_layout.addWidget(self.ip_input_edit, 3)

        editor_btn_row = QHBoxLayout()
        editor_btn_row.setSpacing(6)

        self.add_save_btn = QPushButton("+ Validate & Add to Queue")
        self.add_save_btn.setObjectName("PrimaryBtn")
        self.add_save_btn.clicked.connect(self._add_or_save_ticket)
        editor_btn_row.addWidget(self.add_save_btn)

        self.cancel_edit_btn = QPushButton("Cancel Edit")
        self.cancel_edit_btn.setObjectName("SecondaryBtn")
        self.cancel_edit_btn.clicked.connect(self._cancel_edit)
        self.cancel_edit_btn.hide()
        editor_btn_row.addWidget(self.cancel_edit_btn)

        editor_btn_row.addStretch()

        clear_in_btn = QPushButton("Clear Input")
        clear_in_btn.setObjectName("SecondaryBtn")
        clear_in_btn.clicked.connect(self.ip_input_edit.clear)
        editor_btn_row.addWidget(clear_in_btn)
        left_layout.addLayout(editor_btn_row)

        flag_hdr = QHBoxLayout()
        self.flag_lbl = QLabel("Flagged / Private / Invalid Entries (0):")
        self.flag_lbl.setObjectName("WarningTitle")
        flag_hdr.addWidget(self.flag_lbl)
        flag_hdr.addStretch()

        clear_flag_btn = QPushButton("Remove All Flagged")
        clear_flag_btn.setObjectName("DangerBtn")
        clear_flag_btn.clicked.connect(self._clear_flagged)
        flag_hdr.addWidget(clear_flag_btn)
        left_layout.addLayout(flag_hdr)

        self.flagged_edit = QPlainTextEdit()
        self.flagged_edit.setObjectName("FlaggedOutput")
        self.flagged_edit.setReadOnly(True)
        left_layout.addWidget(self.flagged_edit, 2)

        split_row.addWidget(left_panel, 1)

        # ---------- RIGHT PANEL ----------
        right_panel = QFrame()
        right_panel.setObjectName("CardPanel")
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(12, 12, 12, 12)
        right_layout.setSpacing(8)

        # Queue View Switcher Header (Active Queue vs Shift Report History)
        q_hdr = QHBoxLayout()
        q_hdr.setSpacing(6)

        self.view_mode_group = QButtonGroup(self)
        self.view_mode_group.setExclusive(True)

        self.active_tab_btn = QPushButton("Active Queue (0)")
        self.active_tab_btn.setObjectName("QueueTabBtn")
        self.active_tab_btn.setCheckable(True)
        self.active_tab_btn.setChecked(True)
        self.view_mode_group.addButton(self.active_tab_btn, 0)
        q_hdr.addWidget(self.active_tab_btn)

        self.history_tab_btn = QPushButton("Shift Report History (0)")
        self.history_tab_btn.setObjectName("QueueTabBtn")
        self.history_tab_btn.setCheckable(True)
        self.view_mode_group.addButton(self.history_tab_btn, 1)
        q_hdr.addWidget(self.history_tab_btn)

        self.view_mode_group.idClicked.connect(self._on_queue_view_switched)
        q_hdr.addStretch()

        self.clear_q_btn = QPushButton("Clear Active Queue")
        self.clear_q_btn.setObjectName("SecondaryBtn")
        self.clear_q_btn.clicked.connect(self._clear_active_queue)
        q_hdr.addWidget(self.clear_q_btn)
        right_layout.addLayout(q_hdr)

        # Stacked Queue Lists (Index 0 = Active Queue, Index 1 = Shift Report History)
        self.queue_stack = QStackedWidget()

        self.queue_list = QListWidget()
        self.queue_list.setObjectName("QueueList")
        self.queue_list.itemClicked.connect(lambda item: self._on_ticket_clicked("active", item))
        self.queue_stack.addWidget(self.queue_list)

        self.history_list = QListWidget()
        self.history_list.setObjectName("QueueList")
        self.history_list.itemClicked.connect(lambda item: self._on_ticket_clicked("committed", item))
        self.queue_stack.addWidget(self.history_list)

        right_layout.addWidget(self.queue_stack, 2)

        # Process & Export Row
        action_row = QHBoxLayout()
        action_row.setSpacing(8)

        self.process_btn = QPushButton("▶ Process & Generate")
        self.process_btn.setObjectName("PrimaryBtn")
        self.process_btn.clicked.connect(lambda: self._run_check(silent_notify=False))
        action_row.addWidget(self.process_btn)

        self.session_badge = QLabel("Shift Report: 0 tickets")
        self.session_badge.setObjectName("SessionBadge")
        action_row.addWidget(self.session_badge)
        action_row.addStretch()

        export_btn = QPushButton("Export Excel Report")
        export_btn.setObjectName("AccentOutlineBtn")
        export_btn.clicked.connect(self._export_excel)
        action_row.addWidget(export_btn)

        reset_shift_btn = QPushButton("Reset Shift")
        reset_shift_btn.setObjectName("SecondaryBtn")
        reset_shift_btn.clicked.connect(self._reset_full_session)
        action_row.addWidget(reset_shift_btn)
        right_layout.addLayout(action_row)

        # ==================== OUTPUT TABS: COMMANDS, MAIL DRAFTS & BLACKLIST LOOKUP ====================
        self.output_tabs = QTabWidget()

        # --- Tab 1: Arbor Commands ---
        cmd_tab = QWidget()
        cmd_tab_layout = QVBoxLayout(cmd_tab)
        cmd_tab_layout.setContentsMargins(8, 8, 8, 8)
        cmd_tab_layout.setSpacing(6)

        cmd_hdr = QHBoxLayout()
        self.cmd_lbl = QLabel("Current Batch Commands ('drop src <IP>') — 0:")
        self.cmd_lbl.setObjectName("SectionTitle")
        cmd_hdr.addWidget(self.cmd_lbl)
        cmd_hdr.addStretch()

        copy_btn = QPushButton("Copy Commands")
        copy_btn.setObjectName("PrimaryBtn")
        copy_btn.clicked.connect(self._copy_commands)
        cmd_hdr.addWidget(copy_btn)
        cmd_tab_layout.addLayout(cmd_hdr)

        self.output_edit = QPlainTextEdit()
        self.output_edit.setObjectName("CodeOutput")
        self.output_edit.setReadOnly(True)
        cmd_tab_layout.addWidget(self.output_edit)
        self.output_tabs.addTab(cmd_tab, "Arbor Commands")

        # --- Tab 2: Closure Mail Drafts (Active Queue Only) ---
        mail_tab = QWidget()
        mail_tab_layout = QVBoxLayout(mail_tab)
        mail_tab_layout.setContentsMargins(8, 8, 8, 8)
        mail_tab_layout.setSpacing(6)

        mail_select_row = QHBoxLayout()
        mail_select_row.setSpacing(6)
        select_lbl = QLabel("Active Ticket:")
        select_lbl.setObjectName("SectionTitle")
        mail_select_row.addWidget(select_lbl)

        self.mail_ticket_selector = CustomTicketSelector(self)
        self.mail_ticket_selector.selectionChanged.connect(self._on_mail_ticket_changed)
        mail_select_row.addWidget(self.mail_ticket_selector, 1)
        mail_tab_layout.addLayout(mail_select_row)

        mail_action_row = QHBoxLayout()
        mail_action_row.setSpacing(6)

        id_lbl = QLabel("Search ID:")
        id_lbl.setObjectName("MutedLabel")
        mail_action_row.addWidget(id_lbl)

        self.mail_id_box = QLineEdit()
        self.mail_id_box.setObjectName("IdCopyBox")
        self.mail_id_box.setReadOnly(True)
        self.mail_id_box.setFixedWidth(120)
        self.mail_id_box.setPlaceholderText("Ticket ID")
        mail_action_row.addWidget(self.mail_id_box)

        copy_id_btn = QPushButton("Copy ID")
        copy_id_btn.setObjectName("SecondaryBtn")
        copy_id_btn.clicked.connect(self._copy_selected_mail_id)
        mail_action_row.addWidget(copy_id_btn)

        copy_note_btn = QPushButton("Copy Ticket Note")
        copy_note_btn.setObjectName("AccentOutlineBtn")
        copy_note_btn.setToolTip("Copies: IP(s) (...) is/are added to Arbor denylist")
        copy_note_btn.clicked.connect(self._copy_ticket_note)
        mail_action_row.addWidget(copy_note_btn)

        mail_action_row.addStretch()

        copy_mail_btn = QPushButton("Copy Mail Draft")
        copy_mail_btn.setObjectName("PrimaryBtn")
        copy_mail_btn.clicked.connect(self._copy_selected_mail)
        mail_action_row.addWidget(copy_mail_btn)

        copy_all_mails_btn = QPushButton("Copy All")
        copy_all_mails_btn.setObjectName("SecondaryBtn")
        copy_all_mails_btn.clicked.connect(self._copy_all_mails)
        mail_action_row.addWidget(copy_all_mails_btn)
        mail_tab_layout.addLayout(mail_action_row)

        self.mail_preview_edit = QPlainTextEdit()
        self.mail_preview_edit.setObjectName("MailPreview")
        self.mail_preview_edit.setPlaceholderText("Add tickets to the Active Queue to generate closure mail drafts...")
        mail_tab_layout.addWidget(self.mail_preview_edit)
        self.output_tabs.addTab(mail_tab, "Closure Mail Drafts")

        # --- Tab 3: Blacklist Quick Lookup ---
        bl_tab = QWidget()
        bl_tab_layout = QVBoxLayout(bl_tab)
        bl_tab_layout.setContentsMargins(8, 8, 8, 8)
        bl_tab_layout.setSpacing(6)

        bl_hdr = QHBoxLayout()
        self.bl_lookup_lbl = QLabel("Paste IPs to verify against Blacklist Excel:")
        self.bl_lookup_lbl.setObjectName("SectionTitle")
        bl_hdr.addWidget(self.bl_lookup_lbl)
        bl_hdr.addStretch()

        bl_check_btn = QPushButton("Check Blacklist")
        bl_check_btn.setObjectName("PrimaryBtn")
        bl_check_btn.clicked.connect(self._run_blacklist_lookup)
        bl_hdr.addWidget(bl_check_btn)

        bl_copy_btn = QPushButton("Copy Results")
        bl_copy_btn.setObjectName("SecondaryBtn")
        bl_copy_btn.clicked.connect(self._copy_blacklist_results)
        bl_hdr.addWidget(bl_copy_btn)

        bl_clear_btn = QPushButton("Clear")
        bl_clear_btn.setObjectName("SecondaryBtn")
        bl_clear_btn.clicked.connect(self._clear_blacklist_lookup)
        bl_hdr.addWidget(bl_clear_btn)
        bl_tab_layout.addLayout(bl_hdr)

        bl_split = QHBoxLayout()
        bl_split.setSpacing(8)

        self.bl_input_edit = QPlainTextEdit()
        self.bl_input_edit.setObjectName("CodeInput")
        self.bl_input_edit.setPlaceholderText("Paste IPs here to check if already blacklisted...")
        bl_split.addWidget(self.bl_input_edit, 1)

        self.bl_result_edit = QPlainTextEdit()
        self.bl_result_edit.setObjectName("CodeOutput")
        self.bl_result_edit.setReadOnly(True)
        self.bl_result_edit.setPlaceholderText("Lookup results will appear here...")
        bl_split.addWidget(self.bl_result_edit, 1)

        bl_tab_layout.addLayout(bl_split)
        self.output_tabs.addTab(bl_tab, "Blacklist Lookup")

        right_layout.addWidget(self.output_tabs, 3)

        split_row.addWidget(right_panel, 1)
        main_layout.addLayout(split_row, 1)
        root_layout.addWidget(wrapper, 1)

        # ==================== 3. BOTTOM STATUS BAR ====================
        self.status_banner = QFrame()
        self.status_banner.setObjectName("StatusBanner")
        self.status_banner.setFixedHeight(26)
        banner_layout = QHBoxLayout(self.status_banner)
        banner_layout.setContentsMargins(6, 0, 6, 0)
        self.status_banner_lbl = QLabel("  Ready")
        self.status_banner_lbl.setStyleSheet("color: #FFFFFF; font-weight: bold;")
        banner_layout.addWidget(self.status_banner_lbl)
        root_layout.addWidget(self.status_banner)

    # -------------------- Helpers --------------------
    def _get_group_text(self, group: QButtonGroup, fallback: str) -> str:
        btn = group.checkedButton()
        return btn.text() if btn else fallback

    def _set_group_text(self, group: QButtonGroup, value: str):
        for btn in group.buttons():
            if btn.text() == value:
                btn.setChecked(True)
                break

    def _on_queue_view_switched(self, tab_id: int):
        self.queue_stack.setCurrentIndex(tab_id)
        self.clear_q_btn.setEnabled(tab_id == 0)

    def _update_session_badge(self):
        total = len(self.committed_shift_rows) + len(self.current_shift_rows)
        self.session_badge.setText(f"Shift Report: {total} tickets")

    def _is_duplicate_ticket(self, req_type: str, req_id: str) -> bool:
        """Checks uniqueness across both Active Queue and Shift Report History."""
        for idx, b in enumerate(self.batches):
            if self.editing_target == ("active", idx):
                continue
            if b.req_type == req_type and b.req_id == req_id:
                return True

        for idx, b in enumerate(self.committed_batches):
            if self.editing_target == ("committed", idx):
                continue
            if b.req_type == req_type and b.req_id == req_id:
                return True

        return False

    # -------------------- Recompute Committed Shift History --------------------
    def _recompute_committed_history(self):
        self.committed_ip_rows.clear()
        self.committed_shift_rows.clear()
        self.committed_seen_ips.clear()
        self.committed_type_counts = {"Incident": 0, "SR": 0}

        if not self.committed_batches:
            return

        report_date = datetime.now().strftime("%d-%m-%Y")
        ip_rows, shift_rows, _, seen_ips, type_counts = process_batches(
            self.committed_batches,
            self.whitelist_set,
            self.blacklist_set,
            report_date,
            existing_session_ips={},
            start_sno=1,
            existing_type_counts={"Incident": 0, "SR": 0},
        )
        for r in ip_rows:
            if not self.wl_loaded:
                r["whitelist_status"] = "Not Checked"
            if not self.bl_loaded:
                r["blacklist_status"] = "Not Checked"

        self.committed_ip_rows = ip_rows
        self.committed_shift_rows = shift_rows
        self.committed_seen_ips = seen_ips
        self.committed_type_counts = type_counts

    # -------------------- Mail Draft Sync & Copy (Active Queue Only) --------------------
    def _sync_mail_drafts(self):
        prev_id = self.mail_id_box.text().strip()
        self._active_mail_entries.clear()

        for idx, b in enumerate(self.batches):
            eff_ips = (
                self.current_shift_rows[idx]["blocked_ips"]
                if idx < len(self.current_shift_rows)
                else b.ips
            )
            self._active_mail_entries.append((b, eff_ips))

        self.mail_ticket_selector.set_entries(self._active_mail_entries, preferred_id=prev_id)

    def _on_mail_ticket_changed(self, index: int):
        if 0 <= index < len(self._active_mail_entries):
            batch, eff_ips = self._active_mail_entries[index]
            sig = self.cfg.get("mail_signature", DEFAULT_SIGNATURE)
            note_snippet, full_mail = build_closure_texts(batch.req_type, eff_ips, sig)
            self._current_ticket_note = note_snippet
            self.mail_id_box.setText(batch.req_id)
            self.mail_preview_edit.setPlainText(full_mail)
        else:
            self._current_ticket_note = ""
            self.mail_id_box.clear()
            self.mail_preview_edit.clear()

    def _copy_selected_mail_id(self):
        ticket_id = self.mail_id_box.text().strip()
        if not ticket_id:
            self._notify("No active Ticket ID selected to copy.", "warning")
            return
        QApplication.clipboard().setText(ticket_id)
        self._notify(f"Copied ID '{ticket_id}' for Outlook search.", "success")

    def _copy_ticket_note(self):
        if not self._current_ticket_note:
            self._notify("No active ticket selected to copy resolution note.", "warning")
            return
        QApplication.clipboard().setText(self._current_ticket_note)
        self._notify(f"Copied ticket note: \"{self._current_ticket_note}\"", "success")

    def _copy_selected_mail(self):
        text = self.mail_preview_edit.toPlainText().strip()
        if not text:
            self._notify("No mail draft available to copy.", "warning")
            return
        QApplication.clipboard().setText(text)
        idx = self.mail_ticket_selector.currentIndex()
        label = (
            f"{self._active_mail_entries[idx][0].req_type} {self._active_mail_entries[idx][0].req_id}"
            if 0 <= idx < len(self._active_mail_entries)
            else "draft"
        )
        self._notify(f"Copied closure mail for {label} to clipboard.", "success")

    def _copy_all_mails(self):
        if not self._active_mail_entries:
            self._notify("Active queue is empty — no mail drafts to copy.", "warning")
            return
        sig = self.cfg.get("mail_signature", DEFAULT_SIGNATURE)
        blocks = [
            f"=== {b.req_type}: {b.req_id} ===\n{build_closure_texts(b.req_type, eff_ips, sig)[1]}"
            for b, eff_ips in self._active_mail_entries
        ]
        QApplication.clipboard().setText("\n\n" + ("\n" + "-" * 45 + "\n\n").join(blocks))
        self._notify(f"Copied {len(self._active_mail_entries)} active mail draft(s) to clipboard.", "success")

    # -------------------- Blacklist Quick Lookup --------------------
    def _run_blacklist_lookup(self):
        if not self.bl_loaded:
            self._notify("Load the Blacklist Excel file first to run a blacklist check.", "warning")
            return

        raw_text = self.bl_input_edit.toPlainText()
        lines, bl_cnt, clean_cnt, inv_cnt = check_ips_against_blacklist(raw_text, self.blacklist_set)
        if not lines:
            self._notify("Paste at least one IP address in the Blacklist Lookup input box.", "warning")
            return

        header = f"Total: {len(lines)}  |  Blacklisted: {bl_cnt}  |  Not Blacklisted: {clean_cnt}  |  Invalid: {inv_cnt}"
        self.bl_lookup_lbl.setText(header)
        self.bl_result_edit.setPlainText("\n".join(lines))
        self._notify(header, "success")

    def _copy_blacklist_results(self):
        text = self.bl_result_edit.toPlainText().strip()
        if not text:
            self._notify("No blacklist lookup results to copy.", "warning")
            return
        QApplication.clipboard().setText(text)
        self._notify("Copied blacklist lookup results to clipboard.", "success")

    def _clear_blacklist_lookup(self):
        self.bl_input_edit.clear()
        self.bl_result_edit.clear()
        self.bl_lookup_lbl.setText("Paste IPs to verify against Blacklist Excel:")

    # -------------------- File Dialogs & Loading --------------------
    def _save_current_paths(self):
        self.cfg["whitelist_path"] = self.wl_edit.text().strip()
        self.cfg["blacklist_path"] = self.bl_edit.text().strip()
        self.cfg["output_dir"] = self.out_edit.text().strip()
        save_config(self.cfg)

    def _clear_path(self, which: str):
        if which == "wl":
            self.wl_edit.clear()
            self.whitelist_set.clear()
            self.wl_loaded = False
        else:
            self.bl_edit.clear()
            self.blacklist_set.clear()
            self.bl_loaded = False
        self._save_current_paths()
        self._update_status_badge()
        self._notify("Cleared reference sheet path.", "info")

    def _browse_whitelist(self):
        path, _ = QFileDialog.getOpenFileName(self, "Select Whitelist Excel", "", "Excel Files (*.xlsx *.xlsm)")
        if path:
            self.wl_edit.setText(path)
            self._save_current_paths()

    def _browse_blacklist(self):
        path, _ = QFileDialog.getOpenFileName(self, "Select Blacklist Excel", "", "Excel Files (*.xlsx *.xlsm)")
        if path:
            self.bl_edit.setText(path)
            self._save_current_paths()

    def _browse_output(self):
        folder = QFileDialog.getExistingDirectory(self, "Select Output Folder")
        if folder:
            self.out_edit.setText(folder)
            self._save_current_paths()

    def _update_status_badge(self):
        wl_txt = f"{len(self.whitelist_set):,} WL" if self.wl_loaded else "WL Skipped"
        bl_txt = f"{len(self.blacklist_set):,} BL" if self.bl_loaded else "BL Skipped"
        color = "#4EC9B0" if (self.wl_loaded or self.bl_loaded) else "#858585"
        self.list_status_lbl.setStyleSheet(f"color: {color}; font-weight: bold;")
        self.list_status_lbl.setText(f"Lists: {wl_txt} | {bl_txt}")

    def load_reference_lists_async(self, silent: bool = False):
        self._save_current_paths()
        wl_path, bl_path = self.cfg["whitelist_path"], self.cfg["blacklist_path"]

        if not wl_path and not bl_path:
            self.whitelist_set.clear()
            self.blacklist_set.clear()
            self.wl_loaded = self.bl_loaded = False
            self._update_status_badge()
            if not silent:
                self._notify("No reference sheets set — running with WL/BL checks skipped.", "info")
            return

        self.reload_btn.setEnabled(False)
        self.list_status_lbl.setStyleSheet("color: #CE9178; font-weight: bold;")
        self.list_status_lbl.setText("Lists: Loading...")
        self._notify("Loading reference lists in background...", "info", duration_ms=0)

        self._loader_thread = ReferenceLoaderThread(wl_path, bl_path)
        self._loader_thread.finished_ok.connect(self._on_lists_loaded)
        self._loader_thread.failed.connect(self._on_lists_error)
        self._loader_thread.start()

    def _on_lists_loaded(self, wl: set, has_wl: bool, bl: set, has_bl: bool):
        self.whitelist_set, self.wl_loaded = wl, has_wl
        self.blacklist_set, self.bl_loaded = bl, has_bl
        self.reload_btn.setEnabled(True)
        self._update_status_badge()
        self._notify(f"Reference lists ready ({len(wl):,} WL | {len(bl):,} BL).", "success")

    def _on_lists_error(self, err_msg: str):
        self.reload_btn.setEnabled(True)
        self.list_status_lbl.setStyleSheet("color: #F14C4C; font-weight: bold;")
        self.list_status_lbl.setText("Lists: Load Failed")
        self._notify(f"Excel load error: {err_msg}", "error", duration_ms=10000)

    # -------------------- Queue & Shift History Sync --------------------
    def _sync_queue_lists(self):
        self.active_tab_btn.setText(f"Active Queue ({len(self.batches)})")
        self.history_tab_btn.setText(f"Shift Report History ({len(self.committed_batches)})")

        self.queue_list.blockSignals(True)
        self.queue_list.clear()
        for idx, b in enumerate(self.batches):
            is_ed = self.editing_target == ("active", idx)
            item = QListWidgetItem()
            widget = QueueItemWidget(idx, b, is_ed, lambda i=idx: self._delete_ticket_at("active", i))
            item.setSizeHint(widget.sizeHint())
            self.queue_list.addItem(item)
            self.queue_list.setItemWidget(item, widget)
            if is_ed:
                self.queue_list.setCurrentRow(idx)
        self.queue_list.blockSignals(False)

        self.history_list.blockSignals(True)
        self.history_list.clear()
        for idx, b in enumerate(self.committed_batches):
            is_ed = self.editing_target == ("committed", idx)
            item = QListWidgetItem()
            widget = QueueItemWidget(
                idx, b, is_ed, lambda i=idx: self._delete_ticket_at("committed", i), tag_text="Saved"
            )
            item.setSizeHint(widget.sizeHint())
            self.history_list.addItem(item)
            self.history_list.setItemWidget(item, widget)
            if is_ed:
                self.history_list.setCurrentRow(idx)
        self.history_list.blockSignals(False)

        self._sync_mail_drafts()

    def _add_or_save_ticket(self):
        req_type = self._get_group_text(self.req_type_group, "Incident")
        req_id = self.req_id_edit.text().strip()
        shift = self._get_group_text(self.shift_group, "Morning")
        raw_ips = self.ip_input_edit.toPlainText()

        if not req_id:
            self._notify("Enter a numeric Incident / SR ID first.", "warning")
            return

        if self._is_duplicate_ticket(req_type, req_id):
            self._notify(
                f"Duplicate {req_type} ID '{req_id}' — already exists in Active Queue or Shift Report.",
                "warning",
                duration_ms=7000,
            )
            return

        valid_ips, newly_flagged = validate_pasted_ips(raw_ips, req_type=req_type, req_id=req_id)
        if newly_flagged:
            self.flagged_entries.extend(newly_flagged)
            self._refresh_flagged_box()

        if not valid_ips:
            self._notify(f"No valid public IPv4 found for {req_type} {req_id} ({len(newly_flagged)} flagged).", "warning")
            return

        new_batch = TicketBatch(req_type=req_type, req_id=req_id, shift=shift, ips=valid_ips)

        if self.editing_target is not None:
            scope, idx = self.editing_target
            if scope == "active" and 0 <= idx < len(self.batches):
                self.batches[idx] = new_batch
                self._exit_edit_mode()
                if self.current_shift_rows:
                    self._run_check(silent_notify=True)
                self._notify(f"Updated Active {req_type} {req_id} ({len(valid_ips)} valid IPs).", "success")
            elif scope == "committed" and 0 <= idx < len(self.committed_batches):
                # Remove from Shift Report History and move into Active Queue
                self.committed_batches.pop(idx)
                self.batches.append(new_batch)
                self._exit_edit_mode()
                self._recompute_committed_history()
                self.active_tab_btn.setChecked(True)
                self._on_queue_view_switched(0)
                if self.current_shift_rows:
                    self._run_check(silent_notify=True)
                else:
                    self._update_session_badge()
                self._notify(
                    f"Moved edited {req_type} {req_id} to Active Queue — clear Active Queue when ready to archive.",
                    "success",
                    duration_ms=8000,
                )
        else:
            self.batches.append(new_batch)
            self.req_id_edit.clear()
            self.ip_input_edit.clear()
            flag_note = f" | {len(newly_flagged)} flagged" if newly_flagged else ""
            self._notify(f"Added {req_type} {req_id} ({len(valid_ips)} valid IPs{flag_note}).", "success")

        self._sync_queue_lists()

    def _on_ticket_clicked(self, scope: str, item: QListWidgetItem):
        target_list = self.queue_list if scope == "active" else self.history_list
        source_batches = self.batches if scope == "active" else self.committed_batches
        index = target_list.row(item)

        if index < 0 or index >= len(source_batches) or self.editing_target == (scope, index):
            return

        self.editing_target = (scope, index)
        batch = source_batches[index]
        self._set_group_text(self.req_type_group, batch.req_type)
        self._set_group_text(self.shift_group, batch.shift)
        self.req_id_edit.setText(batch.req_id)
        self.ip_input_edit.setPlainText("\n".join(batch.ips))

        if scope == "active":
            self.add_save_btn.setText("✓ Save Active Ticket")
        else:
            self.add_save_btn.setText("✓ Save & Move to Active Queue")

        self.cancel_edit_btn.show()
        self.process_btn.setEnabled(False)
        self._sync_queue_lists()
        self._notify(f"Editing {batch.req_type} {batch.req_id} — save or cancel first.", "info")

    def _cancel_edit(self):
        self._exit_edit_mode()
        self._sync_queue_lists()
        self._notify("Edit cancelled.", "info")

    def _exit_edit_mode(self):
        self.editing_target = None
        self.req_id_edit.clear()
        self.ip_input_edit.clear()
        self.add_save_btn.setText("+ Validate & Add to Queue")
        self.cancel_edit_btn.hide()
        self.process_btn.setEnabled(True)
        self.queue_list.clearSelection()
        self.history_list.clearSelection()

    def _delete_ticket_at(self, scope: str, index: int):
        source_batches = self.batches if scope == "active" else self.committed_batches
        if not (0 <= index < len(source_batches)):
            return

        removed = source_batches.pop(index)
        if self.editing_target is not None:
            ed_scope, ed_idx = self.editing_target
            if ed_scope == scope and ed_idx == index:
                self._exit_edit_mode()
            elif ed_scope == scope and index < ed_idx:
                self.editing_target = (ed_scope, ed_idx - 1)

        if scope == "committed":
            self._recompute_committed_history()
            if self.batches and self.current_shift_rows:
                self._run_check(silent_notify=True)
            else:
                self._update_session_badge()
        else:
            if self.current_shift_rows:
                if self.batches:
                    self._run_check(silent_notify=True)
                else:
                    self.current_ip_rows.clear()
                    self.current_shift_rows.clear()
                    self.current_drop_cmds.clear()
                    self.output_edit.clear()
                    self.cmd_lbl.setText("Current Batch Commands ('drop src <IP>') — 0:")
                    self._update_session_badge()

        self._sync_queue_lists()
        self._notify(f"Removed {removed.req_type} {removed.req_id}.", "info")

    def _refresh_flagged_box(self):
        self.flag_lbl.setText(f"Flagged / Private / Invalid Entries ({len(self.flagged_entries)}):")
        self.flagged_edit.setPlainText(
            "\n".join(
                f"[{f.req_type}: {f.req_id}] [{f.reason}]  {f.raw_value}"
                for f in self.flagged_entries
            )
        )

    def _clear_flagged(self):
        self.flagged_entries.clear()
        self._refresh_flagged_box()
        self._notify("Cleared flagged entries.", "info")

    def _clear_active_queue(self):
        if self.editing_target is not None:
            self._notify("Save or cancel the ticket you are editing before clearing the queue.", "warning")
            return

        if self.batches and len(self.current_shift_rows) != len(self.batches):
            self._run_check(silent_notify=True)

        if self.batches:
            self.committed_batches.extend(self.batches)
            self._recompute_committed_history()

        self.batches.clear()
        self.current_ip_rows.clear()
        self.current_shift_rows.clear()
        self.current_drop_cmds.clear()

        self._sync_queue_lists()
        self._update_session_badge()
        self.output_edit.clear()
        self.cmd_lbl.setText("Current Batch Commands ('drop src <IP>') — 0:")
        self._notify(
            f"Active queue archived & cleared. {len(self.committed_batches)} ticket(s) saved in Shift Report.",
            "success",
        )

    def _reset_full_session(self):
        self.batches.clear()
        self.committed_batches.clear()
        self._exit_edit_mode()
        self.current_ip_rows.clear()
        self.current_shift_rows.clear()
        self.current_drop_cmds.clear()
        self.committed_ip_rows.clear()
        self.committed_shift_rows.clear()
        self.committed_seen_ips.clear()
        self.committed_type_counts = {"Incident": 0, "SR": 0}

        self._sync_queue_lists()
        self._update_session_badge()
        self.output_edit.clear()
        self.cmd_lbl.setText("Current Batch Commands ('drop src <IP>') — 0:")
        self._notify("Full shift session reset to 0 tickets.", "warning")

    # -------------------- Lookup & Export --------------------
    def _run_check(self, silent_notify: bool = False):
        if self.editing_target is not None:
            self._notify("Save or cancel the ticket you are currently editing first.", "warning")
            return
        if not self.batches:
            self._notify("Active queue is empty — add at least one ticket first.", "warning")
            return
        if (self.wl_edit.text().strip() and not self.wl_loaded) or (
            self.bl_edit.text().strip() and not self.bl_loaded
        ):
            self._notify("Click 'Load Reference Lists' first, or clear the file paths above.", "warning")
            return

        report_date = datetime.now().strftime("%d-%m-%Y")
        ip_rows, shift_rows, drop_cmds, _, _ = process_batches(
            self.batches,
            self.whitelist_set,
            self.blacklist_set,
            report_date,
            existing_session_ips=self.committed_seen_ips,
            start_sno=len(self.committed_shift_rows) + 1,
            existing_type_counts=self.committed_type_counts,
        )

        for r in ip_rows:
            if not self.wl_loaded:
                r["whitelist_status"] = "Not Checked"
            if not self.bl_loaded:
                r["blacklist_status"] = "Not Checked"

        self.current_ip_rows = ip_rows
        self.current_shift_rows = shift_rows
        self.current_drop_cmds = drop_cmds

        self._update_session_badge()
        self._sync_mail_drafts()
        self.cmd_lbl.setText(f"Current Batch Commands ('drop src <IP>') — {len(drop_cmds)}:")
        self.output_edit.setPlainText(
            "\n".join(drop_cmds) if drop_cmds else "# No new IPs to block in this batch."
        )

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
        if not self.current_drop_cmds:
            self._notify("No 'drop src' commands generated in current batch to copy.", "warning")
            return
        QApplication.clipboard().setText("\n".join(self.current_drop_cmds))
        self._notify(f"Copied {len(self.current_drop_cmds)} 'drop src' command(s) to clipboard.", "success")

    def _export_excel(self):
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


class ArborMainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Arbor AED — IP Blocking & Validation")
        self.setWindowIcon(build_shield_icon())
        self.resize(1180, 720)
        self.setCentralWidget(ArborWidget(self))


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setWindowIcon(build_shield_icon())
    app.setStyleSheet(VSCODE_DARK_QSS)
    window = ArborMainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()