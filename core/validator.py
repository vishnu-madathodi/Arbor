import ipaddress
import re
from dataclasses import dataclass
from typing import List, Tuple

CGNAT_NET = ipaddress.IPv4Network("100.64.0.0/10")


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


def check_non_public_ipv4(ip_obj: ipaddress.IPv4Address) -> str | None:
    """Returns a flag reason if the IPv4 belongs to private, loopback, link-local, or reserved ranges."""
    if ip_obj.is_loopback:
        return "Loopback IP (127.0.0.0/8)"
    if ip_obj.is_link_local:
        return "Link-Local IP (169.254.0.0/16)"
    if ip_obj in CGNAT_NET:
        return "Private / CGNAT IP (100.64.0.0/10)"
    if ip_obj.is_private:
        return "Private IP (RFC 1918)"
    if ip_obj.is_multicast:
        return "Multicast IP (224.0.0.0/4)"
    if ip_obj.is_unspecified or ip_obj.is_reserved:
        return "Reserved / Unspecified IP"
    return None


def validate_pasted_ips(
    raw_text: str, req_type: str = "", req_id: str = ""
) -> Tuple[List[str], List[FlaggedEntry]]:
    """
    Trims every token, accepts ONLY public routable IPv4 addresses,
    and flags malformed entries, ports, subnets, URLs, and private/reserved IPs.
    """
    valid_ips: List[str] = []
    flagged: List[FlaggedEntry] = []

    if not raw_text or not raw_text.strip():
        return valid_ips, flagged

    for line_no, line in enumerate(raw_text.splitlines(), start=1):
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
            except ValueError:
                flagged.append(
                    FlaggedEntry(req_type, req_id, line_no, token, classify_invalid_token(token))
                )
                continue

            non_public_reason = check_non_public_ipv4(ip_obj)
            if non_public_reason:
                flagged.append(
                    FlaggedEntry(req_type, req_id, line_no, str(ip_obj), non_public_reason)
                )
                continue

            valid_ips.append(str(ip_obj))

    return valid_ips, flagged