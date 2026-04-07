"""Ping monitor using icmplib for cross-platform ICMP pings."""

import asyncio
import socket
from typing import List, Dict, Any
import icmplib


async def ping_target(host: str, count: int = 4) -> Dict[str, Any]:
    """Ping a single target and return statistics.

    Args:
        host: Target host IP or hostname
        count: Number of ping packets to send

    Returns:
        Dict with keys: avg_rtt_ms, packet_loss_pct, jitter_ms, sent, received
    """
    def do_ping():
        try:
            result = icmplib.ping(
                host,
                count=count,
                interval=0.2,
                timeout=2,
                privileged=False,  # May not work on Linux without cap_net_raw
            )
            return {
                "avg_rtt_ms": result.avg_rtt,
                "packet_loss_pct": result.packet_loss,
                "jitter_ms": result.jitter,
                "sent": result.packets_sent,
                "received": result.packets_received,
            }
        except (socket.gaierror, icmplib.ICMPError) as e:
            # Host unreachable or DNS failure
            return {
                "avg_rtt_ms": None,
                "packet_loss_pct": 100.0,
                "jitter_ms": None,
                "sent": count,
                "received": 0,
            }

    # Run in thread to avoid blocking
    return await asyncio.to_thread(do_ping)


async def ping_multiple_targets(targets: List[Dict[str, str]]) -> List[Dict[str, Any]]:
    """Ping multiple targets concurrently.

    Args:
        targets: List of dicts with 'name' and 'host' keys

    Returns:
        List of dicts with ping results for each target
    """
    coroutines = []
    target_info = []
    for target in targets:
        host = target["host"]
        if host == "auto":
            # Skip auto detection in test/mock scenarios
            # In real usage, gateway detection happens elsewhere
            continue
        coroutines.append(ping_target(host))
        target_info.append(target)

    results = []
    ping_results = await asyncio.gather(*coroutines, return_exceptions=True)
    for target, result in zip(target_info, ping_results):
        if isinstance(result, Exception):
            # Log error but don't fail other pings
            results.append({
                "name": target["name"],
                "host": target["host"],
                "avg_rtt_ms": None,
                "packet_loss_pct": 100.0,
                "jitter_ms": None,
                "error": str(result),
            })
        else:
            results.append({
                "name": target["name"],
                "host": target["host"],
                **result,
            })

    return results


def get_default_gateway() -> str:
    """Detect the default gateway IP address.

    Returns:
        Gateway IP address or '127.0.0.1' if detection fails
    """
    try:
        import platform
        if platform.system() == "Windows":
            import subprocess
            result = subprocess.run(
                ["route", "print", "0.0.0.0"],
                capture_output=True,
                text=True,
                check=True,
            )
            # Parse output to find gateway
            for line in result.stdout.split('\n'):
                if '0.0.0.0' in line:
                    parts = line.split()
                    if len(parts) >= 3:
                        return parts[2]
        elif platform.system() == "Darwin":  # macOS
            import subprocess
            result = subprocess.run(
                ["netstat", "-nr"],
                capture_output=True,
                text=True,
                check=True,
            )
            for line in result.stdout.split('\n'):
                if line.startswith('default') or line.startswith('0.0.0.0'):
                    parts = line.split()
                    if len(parts) >= 2:
                        return parts[1]
        else:  # Linux
            import subprocess
            result = subprocess.run(
                ["ip", "route", "show", "default"],
                capture_output=True,
                text=True,
                check=True,
            )
            parts = result.stdout.split()
            if len(parts) >= 3:
                return parts[2]
    except Exception:
        pass

    # Fallback
    return "127.0.0.1"


def resolve_auto_targets(targets: List[Dict[str, str]]) -> List[Dict[str, str]]:
    """Replace 'auto' host entries with detected gateway IP.

    Args:
        targets: List of target dicts with 'name' and 'host' keys

    Returns:
        List of target dicts with 'auto' resolved to actual gateway IP
    """
    resolved = []
    for target in targets:
        if target["host"] == "auto":
            gateway = get_default_gateway()
            resolved.append({"name": target["name"], "host": gateway})
        else:
            resolved.append(target)
    return resolved


async def collect_and_store_ping(
    conn,
    session_id: int,
    targets: List[Dict[str, str]],
) -> List[Dict[str, Any]]:
    """Ping targets and store results in database.

    Args:
        conn: SQLite connection object
        session_id: Current session ID
        targets: List of target dicts with 'name' and 'host' keys

    Returns:
        List of ping results with database IDs
    """
    from storage.models import insert_metric

    resolved_targets = resolve_auto_targets(targets)
    ping_results = await ping_multiple_targets(resolved_targets)

    for result in ping_results:
        if result.get("avg_rtt_ms") is not None:
            insert_metric(
                conn,
                session_id,
                "ping_rtt",
                result["name"],
                result["avg_rtt_ms"],
                "ms",
            )

        if result.get("packet_loss_pct") is not None:
            insert_metric(
                conn,
                session_id,
                "packet_loss",
                result["name"],
                result["packet_loss_pct"],
                "%",
            )

        if result.get("jitter_ms") is not None:
            insert_metric(
                conn,
                session_id,
                "jitter",
                result["name"],
                result["jitter_ms"],
                "ms",
            )

    return ping_results
