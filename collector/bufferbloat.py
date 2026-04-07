"""Bufferbloat detection - latency under load test."""

import asyncio
from typing import Dict, Any

from collector.ping_monitor import ping_target


async def bufferbloat_test(
    target: str = "8.8.8.8",
    ping_count: int = 10,
    test_duration: float = 3.0,
    librespeed_url: str = "http://localhost:8080",
) -> Dict[str, Any]:
    """Test bufferbloat by measuring latency before and during a load.

    Bufferbloat is the increase in latency when the connection is under load.
    It occurs when router buffers are too large, causing packets to queue up.

    Args:
        target: Target to ping for baseline measurement
        ping_count: Number of pings per measurement
        test_duration: How long to run the load test
        librespeed_url: LibreSpeed server URL for generating load

    Returns:
        Dict with idle_ping_ms, loaded_ping_ms, delta_ms, bufferbloat_grade
    """
    # Step 1: Measure idle (baseline) latency
    idle_result = await ping_target(target, count=ping_count)
    idle_ping = idle_result.get("avg_rtt_ms")

    if idle_ping is None:
        return {"error": "Could not measure baseline ping"}

    # Step 2: Start download and ping concurrently to measure latency DURING load
    from collector.librespeed_tester import librespeed_download_test
    download_task = asyncio.create_task(
        librespeed_download_test(librespeed_url, duration_seconds=test_duration)
    )
    # Small delay to let the download ramp up and saturate the buffer
    await asyncio.sleep(0.5)
    loaded_result = await ping_target(target, count=ping_count)

    # Wait for download to finish (should already be done or nearly done)
    load_result = await download_task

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
    librespeed_url: str = "http://localhost:8080",
) -> Dict[str, Any]:
    """Run bufferbloat test and store results.

    Args:
        conn: SQLite connection object
        session_id: Current session ID
        target: Target to ping
        librespeed_url: LibreSpeed server URL for generating load
    Returns:
        Bufferbloat test results
    """
    from storage.models import insert_metric

    result = await bufferbloat_test(target, librespeed_url=librespeed_url)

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
