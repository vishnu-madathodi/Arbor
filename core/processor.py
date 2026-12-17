import ipaddress
import pickle
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple
import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from core.config_mgr import CONFIG_DIR as CACHE_DIR


@dataclass
class TicketBatch:
    req_type: str          # "Incident" or "SR"
    req_id: str            # e.g., "256609107"
    shift: str             # "Morning", "Afternoon", "Night"
    ips: List[str] = field(default_factory=list)


def load_ip_set_from_excel(file_path: str, expected_header: str) -> Set[str]:
    """
    Reads a single-sheet Excel workbook in read-only mode and caches the parsed set
    by file path + modified timestamp so subsequent startups load quickly.
    """
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"File not found: {file_path}")

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    mtime = path.stat().st_mtime
    safe_key = "".join(c if c.isalnum() else "_" for c in expected_header.lower())
    cache_file = CACHE_DIR / f"cache_{safe_key}.pkl"

    if cache_file.exists():
        try:
            with cache_file.open("rb") as f:
                cached = pickle.load(f)
            if cached.get("path") == str(path.resolve()) and cached.get("mtime") == mtime:
                return cached["ips"]
        except Exception:
            pass

    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        ws = wb.worksheets[0]
        ip_set: Set[str] = set()
        target_col_idx = 0
        header_found = False

        for row_idx, row in enumerate(ws.iter_rows(values_only=True), start=1):
            if not row:
                continue

            if not header_found and row_idx <= 5:
                for idx, cell_val in enumerate(row):
                    if cell_val is not None and str(cell_val).strip().lower() == expected_header.lower():
                        target_col_idx = idx
                        header_found = True
                        break
                if header_found:
                    continue

            if target_col_idx < len(row) and row[target_col_idx] is not None:
                val = str(row[target_col_idx]).strip()
                if not val or val.lower() == expected_header.lower():
                    continue
                try:
                    ipaddress.IPv4Address(val)
                    ip_set.add(val)
                except ValueError:
                    continue

        try:
            with cache_file.open("wb") as f:
                pickle.dump({"path": str(path.resolve()), "mtime": mtime, "ips": ip_set}, f)
        except Exception:
            pass

        return ip_set
    finally:
        wb.close()


def process_batches(
    batches: List[TicketBatch],
    whitelist: Set[str],
    blacklist: Set[str],
    report_date: str,
    existing_session_ips: Optional[Dict[str, str]] = None,
    start_sno: int = 1,
    existing_type_counts: Optional[Dict[str, int]] = None,
) -> Tuple[List[dict], List[dict], List[str], Dict[str, str], Dict[str, int]]:
    """
    Processes Incident/SR batches:
      - Populates 'drop src <IP>' on every row that is neither Whitelisted nor Already Blacklisted.
      - Labels the first row of each ticket in 'IN / SR' with the actual blocked IP count
        (e.g., 'IN 1', 'IN 2') matching 'Shiftwise Summary'.
      - Deduplicates `unique_drop_commands` for the GUI clipboard output.
    """
    ip_blocking_rows: List[dict] = []
    shiftwise_rows: List[dict] = []
    unique_drop_commands: List[str] = []

    seen_in_session: Dict[str, str] = dict(existing_session_ips) if existing_session_ips else {}
    queued_for_drop: Set[str] = set()

    type_counters = dict(existing_type_counts) if existing_type_counts else {"Incident": 0, "SR": 0}
    prefix_map = {"Incident": "IN", "SR": "SR"}

    for offset, batch in enumerate(batches):
        sno = start_sno + offset
        type_counters[batch.req_type] = type_counters.get(batch.req_type, 0) + 1
        prefix = prefix_map.get(batch.req_type, "IN")

        whitelisted_cnt = 0
        blacklisted_cnt = 0
        duplicate_batch_cnt = 0
        blocked_ips_for_ticket: List[str] = []
        ticket_rows: List[dict] = []

        for idx, ip in enumerate(batch.ips):
            is_whitelisted = ip in whitelist
            is_blacklisted = ip in blacklist

            wl_status = "Whitelisted (BOB IP)" if is_whitelisted else "Not Whitelisted"
            bl_status = "Already Blacklisted" if is_blacklisted else "Not in Blacklist"

            if is_whitelisted:
                should_block = False
                whitelisted_cnt += 1
            elif is_blacklisted:
                should_block = False
                blacklisted_cnt += 1
            else:
                should_block = True
                blocked_ips_for_ticket.append(ip)
                if ip in seen_in_session:
                    duplicate_batch_cnt += 1
                else:
                    seen_in_session[ip] = f"{batch.req_type} {batch.req_id}"
                    if ip not in queued_for_drop:
                        queued_for_drop.add(ip)
                        unique_drop_commands.append(f"drop src {ip}")

            ticket_rows.append({
                "in_sr": "",
                "req_id": batch.req_id if idx == 0 else "",
                "ip": ip,
                "drop_cmd": f"drop src {ip}" if should_block else "",
                "blacklist_status": bl_status,
                "whitelist_status": wl_status,
                "is_new_block": should_block,
            })

        if ticket_rows:
            ticket_rows[0]["in_sr"] = f"{prefix} {len(blocked_ips_for_ticket)}"
            ip_blocking_rows.extend(ticket_rows)

        shiftwise_rows.append({
            "sno": sno,
            "date": report_date,
            "shift": batch.shift,
            "req_type": batch.req_type,
            "req_id": batch.req_id,
            "whitelisted_skipped": whitelisted_cnt,
            "already_blacklisted": blacklisted_cnt,
            "batch_duplicates": duplicate_batch_cnt,
            "net_blocked": len(blocked_ips_for_ticket),
            "blocked_ips": blocked_ips_for_ticket,
        })

    return ip_blocking_rows, shiftwise_rows, unique_drop_commands, seen_in_session, type_counters


def export_arbor_report(
    output_dir: str,
    ip_blocking_rows: List[dict],
    shiftwise_rows: List[dict],
    report_date: str,
) -> Path:
    """
    Exports the 2-sheet Excel report:
      - 'IP Blocking' (Cols A..F)
      - 'Shiftwise Summary' (Cols A..F with borders)
    """
    out_folder = Path(output_dir)
    out_folder.mkdir(parents=True, exist_ok=True)
    safe_date = report_date.replace("/", "-").replace(":", "-")
    out_path = out_folder / f"Arbor_IP_Blocking_{safe_date}.xlsx"

    wb = openpyxl.Workbook()

    header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
    shift_header_fill = PatternFill(start_color="4D93D9", end_color="4D93D9", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True, size=11)
    warn_fill = PatternFill(start_color="FCE4D6", end_color="FCE4D6", fill_type="solid")
    ok_fill = PatternFill(start_color="E2EFDA", end_color="E2EFDA", fill_type="solid")
    thin_side = Side(border_style="thin", color="808080")
    border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    # --- Sheet 1: IP Blocking (Columns A to F) ---
    ws1 = wb.active
    ws1.title = "IP Blocking"

    headers_s1 = [
        "IN / SR",
        "ID",
        "IP To Block",
        "Source IP",
        "Master List Status",
        "White listed or not -BOB IP",
    ]
    ws1.append(headers_s1)
    for col_idx in range(1, len(headers_s1) + 1):
        cell = ws1.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = border

    for r_idx, item in enumerate(ip_blocking_rows, start=2):
        row_vals = [
            item["in_sr"],
            item["req_id"],
            item["ip"],
            item["drop_cmd"],
            item["blacklist_status"],
            item["whitelist_status"],
        ]
        ws1.append(row_vals)
        is_blocked = item.get("is_new_block", False)
        for c_idx in range(1, len(row_vals) + 1):
            c = ws1.cell(row=r_idx, column=c_idx)
            c.border = border
            c.fill = ok_fill if is_blocked else warn_fill

    # --- Sheet 2: Shiftwise Summary (Columns A to F, bordered) ---
    ws2 = wb.create_sheet(title="Shiftwise Summary")
    headers_s2 = [
        "Sno",
        "Date",
        "Shift",
        "Request Type(Incident/SR/Mail)",
        "Request ID",
        "Count of IPs",
    ]
    ws2.append(headers_s2)
    for col_idx in range(1, len(headers_s2) + 1):
        cell = ws2.cell(row=1, column=col_idx)
        cell.fill = shift_header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = border

    for r_idx, s in enumerate(shiftwise_rows, start=2):
        row_vals = [
            s["sno"],
            s["date"],
            s["shift"],
            s["req_type"],
            s["req_id"],
            s["net_blocked"],
        ]
        ws2.append(row_vals)
        for c_idx in range(1, len(row_vals) + 1):
            c = ws2.cell(row=r_idx, column=c_idx)
            c.border = border
            if c_idx in (1, 2, 3, 6):
                c.alignment = Alignment(horizontal="center", vertical="center")

    for ws in (ws1, ws2):
        for col in ws.columns:
            max_len = max((len(str(cell.value or "")) for cell in col), default=12)
            ws.column_dimensions[col[0].column_letter].width = min(max_len + 4, 42)

    wb.save(out_path)
    return out_path