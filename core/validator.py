import ipaddress
import re
from dataclasses import dataclass
from typing import List, Tuple


@dataclass
class FlaggedEntry:
    req_type: str
    req_id: str
    line_no: int
    raw_value: str
    reason: str


def classify_invalid_token(token: str) -> str:
    """Identifies why a non-IPv4 token was rejected."""
    lower = token.lower()
    if lower.startswith(("http://", "https://", "ftp://", "www.")):
        return "URL"
    if "/" in token:
        if re.search(r"/\d{1,2}$", token):
            return "CIDR Subnet"
        return "URL / Path"
    if ":" in token:
        try:
            ipaddress.IPv6Address(token)
            return "IPv6 Address"
        except ValueError:
            return "Contains Port"
    return "Invalid IPv4"


def validate_pasted_ips(
    raw_text: str, req_type: str = "", req_id: str = ""
) -> Tuple[List[str], List[FlaggedEntry]]:
    """
    Trims every line/token, accepts ONLY pure IPv4 addresses,
    and flags everything else tagged with its parent Incident/SR ID.
    """
    valid_ips: List[str] = []
    flagged: List[FlaggedEntry] = []

    if not raw_text or not raw_text.strip():
        return valid_ips, flagged

    lines = raw_text.splitlines()
    for line_no, line in enumerate(lines, start=1):
        tokens = [t.strip() for t in re.split(r"[,;\t]+", line) if t.strip()]
        if not tokens:
            continue

        for token in tokens:
            if token.count(".") != 3:
                flagged.append(
                    FlaggedEntry(req_type, req_id, line_no, token, classify_invalid_token(token))
                )
                continue

            try:
                ip_obj = ipaddress.IPv4Address(token)
                valid_ips.append(str(ip_obj))
            except ValueError:
                flagged.append(
                    FlaggedEntry(req_type, req_id, line_no, token, classify_invalid_token(token))
                )

    return valid_ips, flagged