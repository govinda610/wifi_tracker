"""Speed test collectors - CDN micro-test and Ookla speed test."""

import asyncio
import time
from typing import List, Dict, Any, Optional

import httpx


async def cdn_speed_test(
    url: str,
    duration_seconds: float = 5.0,
) -> Dict[str, Any]:
    """Run a lightweight CDN-based speed test by downloading a file.

    Downloads from a CDN URL and measures throughput. No rate limits,
    unlike Ookla. Good for frequent, lightweight speed checks.

    Args:
        url: CDN URL to download from (e.g., 'speed.cloudflare.com')
        duration_seconds: How long to test (capped to avoid large downloads)

    Returns:
        Dict with download_speed_mbps, bytes_downloaded, elapsed_seconds
    """
    def do_test():
        try:
            bytes_downloaded = 0
            start = time.monotonic()
            deadline = start + duration_seconds

            # Build a URL that returns a reasonably-sized file
            # Cloudflare speed test endpoint returns random data
            if "cloudflare" in url:
                test_url = f"https://{url}/__down?bytes=10000000"  # 10MB
            else:
                test_url = f"https://{url}/"

            with httpx.stream("GET", test_url, timeout=10, follow_redirects=True) as response:
                if response.status_code != 200:
                    return {
                        "download_speed_mbps": None,
                        "bytes_downloaded": 0,
                        "elapsed_seconds": 0,
                        "error": f"HTTP {response.status_code}",
                    }
                for chunk in response.iter_bytes(chunk_size=65536):
                    bytes_downloaded += len(chunk)
                    if time.monotonic() >= deadline:
                        break

            elapsed = time.monotonic() - start
            speed_mbps = (bytes_downloaded * 8) / (elapsed * 1_000_000) if elapsed > 0 else 0

            return {
                "download_speed_mbps": round(speed_mbps, 2),
                "bytes_downloaded": bytes_downloaded,
                "elapsed_seconds": round(elapsed, 2),
            }
        except Exception as e:
            return {
                "download_speed_mbps": None,
                "bytes_downloaded": 0,
                "elapsed_seconds": 0,
                "error": str(e),
            }

    return await asyncio.to_thread(do_test)


async def ookla_speed_test() -> Dict[str, Any]:
    """Run a full Ookla speed test using speedtest-cli.

    This is a more accurate but heavier test. Should be run less frequently
    (every 15+ minutes) to avoid rate limiting.

    Returns:
        Dict with download_speed_mbps, upload_speed_mbps, ping_ms, server, jitter_ms
    """
    def do_test():
        try:
            import speedtest
            s = speedtest.Speedtest()
            s.get_best_server()
            download = s.download()  # bits per second
            upload = s.upload()      # bits per second
            ping = s.results.ping   # ms

            return {
                "download_speed_mbps": round(download / 1_000_000, 2),
                "upload_speed_mbps": round(upload / 1_000_000, 2),
                "ping_ms": round(ping, 2),
                "server": s.results.server.get("sponsor", "Unknown"),
                "jitter_ms": None,  # speedtest-cli doesn't expose jitter directly
            }
        except Exception as e:
            return {
                "download_speed_mbps": None,
                "upload_speed_mbps": None,
                "ping_ms": None,
                "server": None,
                "jitter_ms": None,
                "error": str(e),
            }

    return await asyncio.to_thread(do_test)


async def collect_and_store_speed(
    conn,
    session_id: int,
    cdn_hosts: List[str],
    plan_download_mbps: Optional[float] = None,
) -> List[Dict[str, Any]]:
    """Run CDN speed tests and store results.

    Args:
        conn: SQLite connection object
        session_id: Current session ID
        cdn_hosts: List of CDN host URLs to test against
        plan_download_mbps: Subscribed plan speed for utilization calculation

    Returns:
        List of speed test results
    """
    from storage.models import insert_metric

    results = []

    for host in cdn_hosts:
        result = await cdn_speed_test(host)
        result["host"] = host
        results.append(result)

        if result.get("download_speed_mbps") is not None:
            insert_metric(
                conn, session_id, "download_speed_cdn",
                host, result["download_speed_mbps"], "Mbps",
            )

            # Calculate plan utilization if plan speed provided
            if plan_download_mbps and plan_download_mbps > 0:
                utilization = (result["download_speed_mbps"] / plan_download_mbps) * 100
                insert_metric(
                    conn, session_id, "plan_utilization",
                    host, round(utilization, 1), "%",
                )

    return results


async def collect_and_store_ookla(
    conn,
    session_id: int,
    plan_download_mbps: Optional[float] = None,
    plan_upload_mbps: Optional[float] = None,
) -> Dict[str, Any]:
    """Run Ookla speed test and store results.

    Args:
        conn: SQLite connection object
        session_id: Current session ID
        plan_download_mbps: Subscribed plan download speed
        plan_upload_mbps: Subscribed plan upload speed

    Returns:
        Ookla speed test results
    """
    from storage.models import insert_metric

    result = await ookla_speed_test()

    if result.get("download_speed_mbps") is not None:
        insert_metric(
            conn, session_id, "download_speed_ookla",
            "Ookla", result["download_speed_mbps"], "Mbps",
        )

    if result.get("upload_speed_mbps") is not None:
        insert_metric(
            conn, session_id, "upload_speed_ookla",
            "Ookla", result["upload_speed_mbps"], "Mbps",
        )

    if result.get("ping_ms") is not None:
        insert_metric(
            conn, session_id, "ping_rtt",
            "Ookla Server", result["ping_ms"], "ms",
        )

    return result
