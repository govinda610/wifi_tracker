"""ARP-based device discovery.

Gracefully degrades if scapy is not installed or if 
user lacks root/sudo privileges for raw socket operations.
"""

import asyncio
import logging
import socket
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

# Optional import — app works without it
try:
    from scapy.all import ARP, Ether, srp, conf
    conf.verb = 0  # Suppress scapy output
    HAS_SCAPY = True
except ImportError:
    HAS_SCAPY = False
    logger.info("scapy not installed — device discovery disabled")


def get_local_network_cidr() -> str:
    """Detect the local subnet CIDR (e.g., 192.168.1.0/24)."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        # Assume /24 subnet
        parts = ip.split(".")
        return f"{parts[0]}.{parts[1]}.{parts[2]}.0/24"
    except Exception:
        return "192.168.1.0/24"


def resolve_hostname(ip: str) -> str:
    """Try reverse DNS lookup for a hostname."""
    try:
        hostname = socket.gethostbyaddr(ip)[0]
        return hostname
    except (socket.herror, socket.gaierror, OSError):
        return None


def lookup_vendor(mac: str) -> str:
    """Look up vendor from MAC OUI (first 3 bytes).

    Uses a built-in lookup table covering common consumer device
    manufacturers.  For comprehensive lookup, consider querying
    macvendors.com API (future enhancement).
    """
    # fmt: off
    OUI_TABLE = {
        # ── Apple ──────────────────────────────────────────────────
        "00:03:93": "Apple",
        "00:05:02": "Apple",
        "00:0A:27": "Apple",
        "00:0A:95": "Apple",
        "00:0D:93": "Apple",
        "00:10:FA": "Apple",
        "00:11:24": "Apple",
        "00:14:51": "Apple",
        "00:17:F2": "Apple",
        "00:19:E3": "Apple",
        "00:1B:63": "Apple",
        "00:1C:B3": "Apple",
        "00:1D:4F": "Apple",
        "00:1E:52": "Apple",
        "00:1E:C2": "Apple",
        "00:1F:5B": "Apple",
        "00:1F:71": "Apple",
        "00:22:41": "Apple",
        "00:23:12": "Apple",
        "00:23:32": "Apple",
        "00:23:6C": "Apple",
        "00:23:DF": "Apple",
        "00:24:36": "Apple",
        "00:25:00": "Apple",
        "00:25:4B": "Apple",
        "00:25:BC": "Apple",
        "00:26:08": "Apple",
        "00:26:4A": "Apple",
        "00:26:B0": "Apple",
        "00:26:BB": "Apple",
        "00:26:E0": "Apple",
        "00:30:65": "Apple",
        "3C:15:C2": "Apple",
        "40:30:04": "Apple",
        "40:D3:2D": "Apple",
        "44:D8:84": "Apple",
        "48:A1:95": "Apple",
        "4C:57:CA": "Apple",
        "50:7A:C5": "Apple",
        "50:EA:D6": "Apple",
        "58:1F:EA": "Apple",
        "58:55:CA": "Apple",
        "5C:95:AE": "Apple",
        "60:92:7A": "Apple",
        "60:C5:47": "Apple",
        "64:20:0F": "Apple",
        "64:4B:F0": "Apple",
        "64:A2:F9": "Apple",
        "64:B0:A6": "Apple",
        "64:E6:4B": "Apple",
        "68:04:09": "Apple",
        "68:1C:BA": "Apple",
        "68:A8:6D": "Apple",
        "6C:19:C0": "Apple",
        "6C:3B:E5": "Apple",
        "6C:72:E7": "Apple",
        "6C:94:66": "Apple",
        "70:3E:AC": "Apple",
        "70:48:0F": "Apple",
        "70:56:81": "Apple",
        "70:CD:60": "Apple",
        "74:81:14": "Apple",
        "78:31:C1": "Apple",
        "78:A3:E4": "Apple",
        "78:CA:39": "Apple",
        "7C:01:91": "Apple",
        "7C:6D:62": "Apple",
        "7C:D1:C3": "Apple",
        "80:37:73": "Apple",
        "88:1D:2B": "Apple",
        "88:63:DF": "Apple",
        "8C:00:6D": "Apple",
        "8C:2D:AA": "Apple",
        "8C:58:77": "Apple",
        "8C:85:90": "Apple",
        "90:72:40": "Apple",
        "90:8D:6C": "Apple",
        "90:B2:1F": "Apple",
        "90:B9:A4": "Apple",
        "98:0C:A4": "Apple",
        "98:5A:EB": "Apple",
        "98:B8:E3": "Apple",
        "9C:04:EB": "Apple",
        "9C:35:EB": "Apple",
        "A0:99:9B": "Apple",
        "A4:31:35": "Apple",
        "A4:5E:60": "Apple",
        "A4:67:06": "Apple",
        "A4:83:E7": "Apple",
        "A4:B1:97": "Apple",
        "A8:5B:78": "Apple",
        "A8:66:7F": "Apple",
        "A8:88:08": "Apple",
        "A8:96:8A": "Apple",
        "AC:1F:74": "Apple",
        "AC:2B:58": "Apple",
        "AC:87:A3": "Apple",
        "B0:34:95": "Apple",
        "B0:70:2D": "Apple",
        "B4:18:D1": "Apple",
        "B4:EF:39": "Apple",
        "B8:09:8A": "Apple",
        "B8:17:C2": "Apple",
        "B8:41:A4": "Apple",
        "B8:78:2E": "Apple",
        "B8:C1:11": "Apple",
        "B8:E8:56": "Apple",
        "BC:3B:AF": "Apple",
        "BC:52:B7": "Apple",
        "BC:6C:21": "Apple",
        "BC:79:AD": "Apple",
        "BC:9F:EF": "Apple",
        "C0:63:AE": "Apple",
        "C0:9A:D0": "Apple",
        "C4:2C:03": "Apple",
        "C8:1E:E7": "Apple",
        "C8:69:CD": "Apple",
        "C8:BC:C8": "Apple",
        "CC:25:EF": "Apple",
        "D0:03:EB": "Apple",
        "D0:23:DB": "Apple",
        "D0:4F:7E": "Apple",
        "D0:6A:B9": "Apple",
        "D0:A6:37": "Apple",
        "D4:61:9D": "Apple",
        "D4:90:9C": "Apple",
        "D8:9E:F3": "Apple",
        "D8:A2:5E": "Apple",
        "DC:2B:2A": "Apple",
        "DC:55:85": "Apple",
        "DC:A4:CA": "Apple",
        "DC:A6:32": "Apple",
        "E0:5F:45": "Apple",
        "E0:88:5D": "Apple",
        "E0:AC:CB": "Apple",
        "E0:C7:67": "Apple",
        "E4:8B:7F": "Apple",
        "E8:04:0B": "Apple",
        "E8:06:88": "Apple",
        "E8:80:2D": "Apple",
        "EC:35:86": "Apple",
        "F0:B4:D2": "Apple",
        "F0:C1:14": "Apple",
        "F0:C7:7F": "Apple",
        "F0:CB:A1": "Apple",
        "F4:37:B7": "Apple",
        "F4:D1:08": "Apple",
        "F8:1E:DF": "Apple",
        "FC:25:3F": "Apple",
        "FC:2A:3F": "Apple",
        "FC:E9:98": "Apple",

        # ── Samsung ────────────────────────────────────────────────
        "00:07:AB": "Samsung",
        "00:12:FB": "Samsung",
        "00:15:99": "Samsung",
        "00:16:6B": "Samsung",
        "00:17:C3": "Samsung",
        "00:18:AF": "Samsung",
        "00:1A:8A": "Samsung",
        "00:1B:59": "Samsung",
        "00:1E:7D": "Samsung",
        "5C:6A:5E": "Samsung",
        "78:25:AD": "Samsung",
        "88:36:5C": "Samsung",
        "9C:3A:AF": "Samsung",
        "A0:CB:FD": "Samsung",
        "B4:CE:2C": "Samsung",
        "C0:97:AD": "Samsung",
        "D4:62:DA": "Samsung",
        "E0:D5:5E": "Samsung",
        "F0:25:B7": "Samsung",

        # ── Google ─────────────────────────────────────────────────
        "3C:5A:37": "Google",
        "54:60:09": "Google",
        "7C:D9:5C": "Google",
        "A4:77:33": "Google",
        "E0:77:C0": "Google",
        "F0:18:98": "Google",
        "F8:0F:F9": "Google",
        "FC:01:7C": "Google",

        # ── Amazon ─────────────────────────────────────────────────
        "00:FC:8B": "Amazon",
        "0C:47:C9": "Amazon",
        "18:74:2E": "Amazon",
        "28:CF:E9": "Amazon",
        "34:D2:70": "Amazon",
        "40:B4:CD": "Amazon",
        "44:65:0D": "Amazon",
        "4C:EF:C0": "Amazon",
        "50:F5:DA": "Amazon",
        "58:E2:8F": "Amazon",
        "5C:4A:E6": "Amazon",
        "68:54:FD": "Amazon",
        "74:75:48": "Amazon",
        "78:08:76": "Amazon",
        "7C:64:56": "Amazon",
        "84:29:15": "Amazon",
        "88:71:E5": "Amazon",
        "A0:02:DC": "Amazon",
        "AC:63:BE": "Amazon",
        "B4:7C:9C": "Amazon",
        "C0:33:5E": "Amazon",
        "C8:F0:9E": "Amazon",
        "D0:95:B4": "Amazon",
        "E8:84:28": "Amazon",
        "F0:27:65": "Amazon",
        "F0:6B:CB": "Amazon",
        "F4:CF:E2": "Amazon",
        "FC:65:DE": "Amazon",

        # ── TP-Link ────────────────────────────────────────────────
        "00:27:19": "TP-Link",
        "10:82:87": "TP-Link",
        "14:CC:20": "TP-Link",
        "18:A6:F7": "TP-Link",
        "1C:3B:F3": "TP-Link",
        "20:3C:AE": "TP-Link",
        "28:2C:B2": "TP-Link",
        "30:DE:4B": "TP-Link",
        "34:96:72": "TP-Link",
        "3C:46:71": "TP-Link",
        "40:3F:8C": "TP-Link",
        "44:33:1B": "TP-Link",
        "48:22:54": "TP-Link",
        "50:3E:AA": "TP-Link",
        "54:E4:BD": "TP-Link",
        "5C:62:8B": "TP-Link",
        "60:32:B1": "TP-Link",
        "64:66:4E": "TP-Link",
        "64:B5:C6": "TP-Link",
        "68:5B:35": "TP-Link",
        "6C:5E:11": "TP-Link",
        "70:4F:57": "TP-Link",
        "74:DA:DA": "TP-Link",
        "78:44:76": "TP-Link",
        "7C:A7:B0": "TP-Link",
        "88:43:E1": "TP-Link",
        "90:F6:52": "TP-Link",
        "94:D9:B3": "TP-Link",
        "98:48:27": "TP-Link",
        "9C:A6:15": "TP-Link",
        "A0:4A:91": "TP-Link",
        "A4:49:68": "TP-Link",
        "AC:D5:64": "TP-Link",
        "B0:A7:B9": "TP-Link",
        "B4:5D:57": "TP-Link",
        "B8:69:F0": "TP-Link",
        "BC:46:99": "TP-Link",
        "C0:C9:E3": "TP-Link",
        "CC:34:29": "TP-Link",
        "D4:6E:AC": "TP-Link",
        "D8:32:14": "TP-Link",
        "DC:7E:EB": "TP-Link",
        "E0:1C:FC": "TP-Link",
        "E4:C3:2A": "TP-Link",
        "E8:DE:27": "TP-Link",
        "EC:08:6B": "TP-Link",
        "F0:F6:1C": "TP-Link",

        # ── Netgear ────────────────────────────────────────────────
        "00:09:5B": "Netgear",
        "00:0F:B5": "Netgear",
        "00:14:6C": "Netgear",
        "00:1B:2F": "Netgear",
        "00:1F:33": "Netgear",
        "00:22:3F": "Netgear",
        "00:26:F2": "Netgear",
        "00:8E:F2": "Netgear",
        "04:A1:51": "Netgear",
        "08:BD:43": "Netgear",
        "10:0C:6B": "Netgear",
        "20:4E:7F": "Netgear",
        "24:B2:DE": "Netgear",
        "28:9C:6C": "Netgear",
        "2C:30:33": "Netgear",
        "30:46:9A": "Netgear",
        "34:98:B5": "Netgear",
        "38:94:ED": "Netgear",
        "3C:37:86": "Netgear",
        "40:5D:82": "Netgear",
        "44:A5:6E": "Netgear",
        "48:61:85": "Netgear",
        "4C:60:DE": "Netgear",
        "50:4A:6E": "Netgear",
        "54:2A:4E": "Netgear",
        "58:EF:68": "Netgear",
        "60:38:E0": "Netgear",
        "64:2C:AC": "Netgear",
        "6C:72:20": "Netgear",
        "70:5A:B6": "Netgear",
        "74:44:01": "Netgear",
        "78:52:7A": "Netgear",
        "7C:1C:4E": "Netgear",
        "84:1B:5E": "Netgear",
        "88:24:2F": "Netgear",
        "8C:3B:AD": "Netgear",
        "94:18:82": "Netgear",
        "9C:3D:CF": "Netgear",
        "9C:D6:43": "Netgear",
        "A0:04:60": "Netgear",
        "A0:21:95": "Netgear",
        "A2:21:B7": "Netgear",
        "A4:2A:95": "Netgear",
        "B0:39:56": "Netgear",
        "B4:2E:99": "Netgear",
        "C0:3F:0E": "Netgear",
        "C4:04:15": "Netgear",
        "C8:9E:43": "Netgear",
        "CC:40:D0": "Netgear",
        "DC:EF:CA": "Netgear",
        "E0:46:9A": "Netgear",
        "E0:91:F5": "Netgear",
        "E4:F4:C6": "Netgear",
        "E8:31:CD": "Netgear",
        "EC:33:7A": "Netgear",
        "F0:35:2B": "Netgear",

        # ── Cisco ──────────────────────────────────────────────────
        "00:00:0C": "Cisco",
        "00:06:53": "Cisco",
        "00:0B:BE": "Cisco",
        "00:0C:30": "Cisco",
        "00:0D:BD": "Cisco",
        "00:0E:38": "Cisco",
        "00:0F:23": "Cisco",
        "00:10:7B": "Cisco",
        "00:11:21": "Cisco",
        "00:11:92": "Cisco",
        "00:12:01": "Cisco",
        "00:12:43": "Cisco",
        "00:12:80": "Cisco",
        "00:13:19": "Cisco",
        "00:13:5F": "Cisco",
        "00:13:C3": "Cisco",
        "00:14:69": "Cisco",
        "00:15:2B": "Cisco",
        "00:15:60": "Cisco",
        "00:15:BD": "Cisco",
        "00:16:46": "Cisco",
        "00:16:C6": "Cisco",
        "00:17:5A": "Cisco",
        "00:17:94": "Cisco",
        "00:17:DF": "Cisco",
        "00:18:18": "Cisco",
        "00:18:4F": "Cisco",
        "00:18:BA": "Cisco",
        "00:19:07": "Cisco",
        "00:19:2F": "Cisco",
        "00:19:55": "Cisco",
        "00:19:68": "Cisco",
        "00:19:AA": "Cisco",
        "00:19:E7": "Cisco",
        "00:1A:30": "Cisco",
        "00:1A:A1": "Cisco",
        "00:1A:E3": "Cisco",
        "00:1B:0D": "Cisco",
        "00:1B:2B": "Cisco",
        "00:1B:53": "Cisco",
        "00:1B:D4": "Cisco",
        "00:1C:0E": "Cisco",
        "00:1C:42": "Cisco",
        "00:1C:58": "Cisco",
        "00:1C:7A": "Cisco",
        "00:1D:45": "Cisco",
        "00:1D:70": "Cisco",
        "00:1D:A1": "Cisco",
        "00:1D:E2": "Cisco",
        "00:1E:13": "Cisco",
        "00:1E:4A": "Cisco",
        "00:1E:7A": "Cisco",
        "00:1E:BE": "Cisco",
        "00:1F:9C": "Cisco",
        "00:1F:CA": "Cisco",
        "00:1F:27": "Cisco",
        "00:20:58": "Cisco",
        "00:21:1B": "Cisco",
        "00:22:55": "Cisco",
        "00:22:BD": "Cisco",
        "00:23:04": "Cisco",
        "00:23:33": "Cisco",
        "00:23:5C": "Cisco",
        "00:23:EB": "Cisco",
        "00:24:13": "Cisco",
        "00:24:97": "Cisco",
        "00:24:C4": "Cisco",
        "00:25:1F": "Cisco",
        "00:25:45": "Cisco",
        "00:25:84": "Cisco",
        "00:25:B5": "Cisco",
        "00:26:0B": "Cisco",
        "00:26:51": "Cisco",
        "00:26:98": "Cisco",
        "00:50:56": "Cisco",
        "00:55:55": "Cisco",

        # ── Microsoft ──────────────────────────────────────────────
        "00:01:55": "Microsoft",
        "00:03:FF": "Microsoft",
        "00:0D:3A": "Microsoft",
        "00:12:5A": "Microsoft",
        "00:15:5D": "Microsoft",
        "00:17:FA": "Microsoft",
        "00:19:B9": "Microsoft",
        "00:1D:D8": "Microsoft",
        "00:21:CC": "Microsoft",
        "00:22:48": "Microsoft",
        "00:22:61": "Microsoft",
        "00:25:AE": "Microsoft",
        "00:50:F2": "Microsoft",
        "28:18:3F": "Microsoft",
        "2C:41:A1": "Microsoft",
        "40:74:E0": "Microsoft",
        "48:4D:89": "Microsoft",
        "4C:0B:D4": "Microsoft",
        "5C:59:45": "Microsoft",
        "60:45:58": "Microsoft",
        "7C:ED:8D": "Microsoft",
        "98:5F:D3": "Microsoft",
        "B8:90:EA": "Microsoft",
        "BC:14:01": "Microsoft",
        "D4:3D:2E": "Microsoft",
        "E8:74:EB": "Microsoft",
        "F0:98:56": "Microsoft",
        "F4:3E:51": "Microsoft",

        # ── Xiaomi ─────────────────────────────────────────────────
        "00:1E:64": "Xiaomi",
        "0C:1D:AF": "Xiaomi",
        "0C:4D:E9": "Xiaomi",
        "10:3A:CB": "Xiaomi",
        "14:CF:FE": "Xiaomi",
        "18:59:36": "Xiaomi",
        "1C:2B:63": "Xiaomi",
        "20:A6:0C": "Xiaomi",
        "24:24:BD": "Xiaomi",
        "28:E3:1F": "Xiaomi",
        "2C:EA:7C": "Xiaomi",
        "34:80:B3": "Xiaomi",
        "38:1F:64": "Xiaomi",
        "40:31:3C": "Xiaomi",
        "44:AD:DA": "Xiaomi",
        "48:BF:6B": "Xiaomi",
        "50:1F:28": "Xiaomi",
        "50:64:2B": "Xiaomi",
        "54:EF:44": "Xiaomi",
        "58:00:76": "Xiaomi",
        "58:A2:5E": "Xiaomi",
        "5C:6B:2F": "Xiaomi",
        "60:21:4C": "Xiaomi",
        "64:64:4B": "Xiaomi",
        "68:DF:DD": "Xiaomi",
        "70:92:6E": "Xiaomi",
        "74:A3:4A": "Xiaomi",
        "78:02:F8": "Xiaomi",
        "78:9C:5C": "Xiaomi",
        "7C:1D:A0": "Xiaomi",
        "88:C6:51": "Xiaomi",
        "8C:79:1C": "Xiaomi",
        "90:85:4F": "Xiaomi",
        "94:87:4F": "Xiaomi",
        "98:7A:14": "Xiaomi",
        "9C:99:A0": "Xiaomi",
        "A4:50:46": "Xiaomi",
        "AC:9B:0A": "Xiaomi",
        "B0:4E:26": "Xiaomi",
        "B4:C4:FC": "Xiaomi",
        "BC:4D:FB": "Xiaomi",
        "C0:83:0C": "Xiaomi",
        "CC:96:A0": "Xiaomi",
        "D0:D2:B0": "Xiaomi",
        "DC:2B:61": "Xiaomi",
        "E0:DC:A0": "Xiaomi",
        "E4:AA:EA": "Xiaomi",
        "E8:50:8B": "Xiaomi",
        "F8:A4:5F": "Xiaomi",
        "FC:64:BA": "Xiaomi",

        # ── Huawei ─────────────────────────────────────────────────
        "00:1A:85": "Huawei",
        "00:1E:10": "Huawei",
        "00:1F:72": "Huawei",
        "08:57:00": "Huawei",
        "0C:96:BF": "Huawei",
        "18:AE:93": "Huawei",
        "1C:B7:2C": "Huawei",
        "20:5D:47": "Huawei",
        "24:09:95": "Huawei",
        "28:27:BF": "Huawei",
        "30:07:5E": "Huawei",
        "34:6C:FD": "Huawei",
        "38:AF:29": "Huawei",
        "4C:48:8A": "Huawei",
        "80:D2:1D": "Huawei",
        "84:86:09": "Huawei",
        "88:32:35": "Huawei",

        # ── Dell ───────────────────────────────────────────────────
        "00:01:C8": "Dell",
        "00:06:5B": "Dell",
        "00:08:74": "Dell",
        "00:0B:DB": "Dell",
        "00:0D:56": "Dell",
        "00:0E:84": "Dell",
        "00:10:4F": "Dell",
        "00:11:43": "Dell",
        "00:12:3F": "Dell",
        "00:13:72": "Dell",
        "00:13:8F": "Dell",
        "00:14:22": "Dell",
        "00:15:C5": "Dell",
        "00:16:41": "Dell",
        "00:17:A4": "Dell",
        "00:18:8B": "Dell",
        "00:19:69": "Dell",
        "00:1A:A0": "Dell",
        "00:1B:54": "Dell",
        "00:1C:23": "Dell",
        "00:1D:09": "Dell",
        "00:1E:4F": "Dell",
        "00:1F:7E": "Dell",
        "00:21:70": "Dell",
        "00:22:68": "Dell",
        "00:23:18": "Dell",
        "00:24:E8": "Dell",
        "00:25:64": "Dell",
        "00:26:B9": "Dell",
        "5C:26:0A": "Dell",
        "B0:5A:DA": "Dell",
        "B8:AC:6F": "Dell",
        "F0:1F:AF": "Dell",
        "F8:DB:88": "Dell",

        # ── VMware (kept from original) ────────────────────────────
        "00:0C:29": "VMware",

        # ── Raspberry Pi (kept from original) ──────────────────────
        "B8:27:EB": "Raspberry Pi",

        # ── Cumulus Networks (kept from original) ──────────────────
        "44:38:39": "Cumulus Networks",
    }
    # fmt: on
    prefix = mac[:8].upper()
    return OUI_TABLE.get(prefix, "Unknown")


async def scan_network(cidr: str = None, timeout: float = 3.0) -> list:
    """Perform ARP scan on the local network.
    
    Returns list of dicts: [{"mac_address": "...", "ip_address": "...", "hostname": "...", "vendor": "..."}]
    
    Returns empty list if:
    - scapy not installed
    - Insufficient permissions (not root)
    - Network scan fails
    """
    if not HAS_SCAPY:
        logger.debug("Skipping ARP scan — scapy not available")
        return []
    
    if cidr is None:
        cidr = get_local_network_cidr()
    
    def do_scan():
        try:
            arp = ARP(pdst=cidr)
            ether = Ether(dst="ff:ff:ff:ff:ff:ff")
            packet = ether / arp
            
            result = srp(packet, timeout=timeout, verbose=False)[0]
            
            devices = []
            now = datetime.now(timezone.utc).isoformat()
            
            for sent, received in result:
                mac = received.hwsrc
                ip = received.psrc
                hostname = resolve_hostname(ip)
                vendor = lookup_vendor(mac)
                
                devices.append({
                    "mac_address": mac,
                    "ip_address": ip,
                    "hostname": hostname,
                    "vendor": vendor,
                    "first_seen": now,
                    "last_seen": now,
                })
            
            return devices
            
        except PermissionError:
            logger.warning("ARP scan requires root/sudo — skipping device discovery")
            return []
        except Exception as e:
            logger.warning(f"ARP scan failed: {e}")
            return []
    
    return await asyncio.to_thread(do_scan)


async def collect_and_store_devices(conn, session_id: str):
    """Scan network and store discovered devices."""
    from storage.models import store_device
    
    devices = await scan_network()
    
    for device in devices:
        store_device(conn, device)
    
    logger.info(f"Device scan found {len(devices)} devices")
    return devices
