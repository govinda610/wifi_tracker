"""Traceroute collector for hop-by-hop path analysis."""

import asyncio
import platform
import subprocess
import re
from typing import List, Dict, Any


async def traceroute(target: str, max_hops: int = 30, timeout: int = 5) -> Dict[str, Any]:
    """Run a traceroute to the target host.

    Works cross-platform using system traceroute/tracert commands.

    Args:
        target: Target IP or hostname
        max_hops: Maximum number of hops
        timeout: Timeout per hop in seconds

    Returns:
        Dict with hops list, Each hop has: hop_number, ip, latency_ms, hostname
    """
    def do_traceroute():
        system = platform.system()
        try:
            if system == "Windows":
                cmd = ["tracert", "-h", str(max_hops), "-w", str(timeout * 1000), target]
            elif system == "Darwin":  # macOS
                cmd = ["traceroute", "-m", str(max_hops), "-w", str(timeout), target]
            else:  # Linux
                cmd = ["traceroute", "-m", str(max_hops), "-w", str(timeout), target]

            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=max_hops * timeout + 10
            )
            return _parse_traceroute_output(result.stdout, system)
        except subprocess.TimeoutExpired:
            return {"hops": [], "error": "Traceroute timed out", "target": target}
        except FileNotFoundError:
            return {"hops": [], "error": "traceroute command not found", "target": target}
        except Exception as e:
            return {"hops": [], "error": str(e), "target": target}

    return await asyncio.to_thread(do_traceroute)


def _parse_traceroute_output(output: str, system: str) -> Dict[str, Any]:
    """Parse traceroute command output into structured data.

    Args:
        output: Raw traceroute output text
        system: Operating system name

    Returns:
        Dict with parsed hops
    """
    hops = []
    lines = output.strip().split('\n')

    for line in lines[1:]:  # Skip header line
        line = line.strip()
        if not line:
            continue

        # Parse hop number and latency
        # Format varies by OS, but generally: <hop> <hostname> (<ip>) <latency> <latency> <latency>
        parts = line.split()

        if not parts:
            continue

        try:
            hop_number = int(re.match(r'\d+', parts[0]).group())
        except (ValueError, AttributeError):
            continue

        # Extract IP address if present
        ip_match = re.search(r'\((\d+\.\d+\.\d+\.\d+)\)', line)
        ip = ip_match.group(1) if ip_match else None

        # Extract latency values (numbers in ms)
        latencies = []
        for part in parts:
            try:
                val = float(part)
                latencies.append(val)
            except ValueError:
                continue

        avg_latency = sum(latencies) / len(latencies) if latencies else None

        # Extract hostname (text before IP in parentheses)
        hostname = None
        if ip:
            host_match = re.search(r'(\S+)\s*\(' + re.escape(ip), line)
            if host_match:
                hostname = host_match.group(1)

        hops.append({
            "hop_number": hop_number,
            "ip": ip or "*",
            "hostname": hostname,
            "latency_ms": round(avg_latency, 2) if avg_latency else None,
        })

    return {"hops": hops, "target": lines[0] if lines else "unknown"}


def find_bottleneck_hop(hops: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Find the hop with the highest latency jump (bottleneck).

    Args:
        hops: List of parsed hop dicts

    Returns:
        Dict with bottleneck hop info
    """
    if len(hops) < 2:
        return {"bottleneck_hop": None, "latency_jump_ms": 0}

    max_jump = 0
    bottleneck = None
    prev_latency = 0

    for hop in hops:
        latency = hop.get("latency_ms")
        if latency is not None:
            jump = latency - prev_latency
            if jump > max_jump:
                max_jump = jump
                bottleneck = hop
            prev_latency = latency

    return {
        "bottleneck_hop": bottleneck,
        "latency_jump_ms": round(max_jump, 2),
    }


async def collect_and_store_traceroute(
    conn,
    session_id: int,
    target: str,
) -> Dict[str, Any]:
    """Run traceroute and store results.

    Args:
        conn: SQLite connection object
        session_id: Current session ID
        target: Target to trace to

    Returns:
        Traceroute results
    """
    from storage.models import insert_metric

    result = await traceroute(target)

    hops = result.get("hops", [])
    hop_count = len(hops)

    # Store hop count
    insert_metric(
        conn, session_id, "traceroute_hops",
        target, hop_count, "count",
    )

    # Store per-hop latency
    for hop in hops:
        if hop.get("latency_ms") is not None:
            insert_metric(
                conn, session_id, "traceroute_hop_latency",
                f"Hop {hop['hop_number']}", hop["latency_ms"], "ms",
            )

    # Find and store bottleneck
    bottleneck = find_bottleneck_hop(hops)
    if bottleneck.get("latency_jump_ms"):
        insert_metric(
            conn, session_id, "traceroute_bottleneck",
            target, bottleneck["latency_jump_ms"], "ms",
        )

    return result
