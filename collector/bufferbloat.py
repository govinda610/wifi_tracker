"""Bufferbloat detection - latency under load test."""

import asyncio
from typing import Dict, Any

from collector.ping_monitor import ping_target


from collector.speed_tester import cdn_speed_test


async def bufferbloat_test(
    target: str = "8.8.8.8",
    ping_count: int = 10,
    test_duration: float = 3.0,
    cdn_url: str = "speed.cloudflare.com",
) -> Dict[str, Any]:
    """Test bufferbloat by measuring latency before and during a load.

    Bufferbloat is the increase in latency when the connection is under load.
 It occurs
    when router buffers are too large, causing packets to queue up.

    Args:
        target: Target to ping for baseline measurement
        ping_count: Number of pings per measurement
        test_duration: How long to run the load test
        cdn_url: CDN URL for generating load

    Returns:
        Dict with idle_ping_ms, loaded_ping_ms, delta_ms, bufferbloat_grade
    """
    # Step 1: Measure idle (baseline) latency
    idle_result = await ping_target(target, count=ping_count)
    idle_ping = idle_result.get("avg_rtt_ms")

    if idle_ping is None:
        return {"error": "Could not measure baseline ping"}

    # Step 2: Generate load while measuring latency
    load_result = await cdn_speed_test(cdn_url, duration_seconds=test_duration)

    # Step 3: Measure loaded latency (after load test)
    loaded_result = await ping_target(target, count=ping_count)
    loaded_ping = loaded_result.get("avg_rtt_ms")

    if loaded_ping is None:
        return {"error": "Could not measure loaded ping"}

    delta = loaded_ping - idle_ping

    # Grade the bufferbloat
    if delta < 5:
        grade = "Excellent"
    elif delta < 30:
        grade = "Good"
    elif delta < 100:
        grade = "Fair"
    else:
        grade = "Poor"

    return {
        "idle_ping_ms": idle_ping,
        "loaded_ping_ms": loaded_ping,
        "delta_ms": round(delta, 2),
        "bufferbloat_grade": grade,
    }


async def collect_and_store_bufferbloat(
    conn,
    session_id: int,
    target: str = "8.8.8.8",
    cdn_url: str = "speed.cloudflare.com",
) -> Dict[str, Any]:
    """Run bufferbloat test and store results.

    Args:
        conn: SQLite connection object
        session_id: Current session ID
        target: Target to ping
        cdn_url: CDN URL for generating load
    Returns:
        Bufferbloat test results
    """
    from storage.models import insert_metric

    result = await bufferbloat_test(target, cdn_url=cdn_url)

    if result.get("error"):
        return result

    insert_metric(
        conn, session_id, "bufferbloat_idle_ping",
        "Bufferbloat", result["idle_ping_ms"], "ms",
    )
    insert_metric(
        conn, session_id, "bufferbloat_loaded_ping",
        "Bufferbloat", result["loaded_ping_ms"], "ms",
    )
    insert_metric(
        conn, session_id, "bufferbloat_delta",
        "Bufferbloat", result["delta_ms"], "ms",
    )

    return result
