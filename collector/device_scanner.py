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
    
    Uses a minimal built-in lookup table. For comprehensive lookup,
    consider querying macvendors.com API (future enhancement).
    """
    # Minimal OUI table — expand as needed
    OUI_TABLE = {
        "00:50:56": "VMware",
        "00:0C:29": "VMware",
        "00:1A:79": "Apple",
        "3C:22:FB": "Apple",
        "F8:4D:89": "Apple",
        "B8:27:EB": "Raspberry Pi",
        "DC:A6:32": "Raspberry Pi",
        "44:38:39": "Cumulus Networks",
        "00:15:5D": "Microsoft Hyper-V",
    }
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
