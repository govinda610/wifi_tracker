"""LibreSpeed-based speed tester — accurate, frequent, self-hosted.

Downloads from and uploads to a self-hosted LibreSpeed backend.
Uses httpx.Client with connection pooling to avoid TLS handshake overhead
on every request, which was causing artificially low speed readings.

Requires a LibreSpeed backend (speedtest-go) deployed on a server
accessible from this machine.
"""

import asyncio
import logging
import os
import time
from typing import Dict, Any, Optional

import httpx

logger = logging.getLogger(__name__)


async def librespeed_download_test(
    server_url: str,
    duration_seconds: float = 10.0,
) -> Dict[str, Any]:
    """Download speed test against LibreSpeed backend.

    Downloads a large chunk of data over a single persistent connection
    and measures sustained throughput.

    Args:
        server_url: Base URL of the LibreSpeed backend (e.g. "https://user:pass@vps/speedtest")
        duration_seconds: Maximum test duration (default 10s)

    Returns:
        Dict with download_speed_mbps, bytes_downloaded, elapsed_seconds, etc.
    """
    def do_test():
        try:
            base = server_url.rstrip("/")
            download_url = f"{base}/backend/garbage.php"

            with httpx.Client(verify=False, timeout=30, follow_redirects=True) as client:
                # Warmup: establish connection (TLS handshake, etc.)
                # This ensures the measurement phase only measures data transfer.
                ck_warmup = 4  # 4MB warmup
                r = client.get(f"{download_url}?ckSize={ck_warmup}")
                if r.status_code != 200:
                    return {
                        "download_speed_mbps": None,
                        "bytes_downloaded": 0,
                        "elapsed_seconds": 0,
                        "error": f"Warmup request failed with status {r.status_code}",
                    }

                # Measurement: download a large chunk and time it
                # 25MB is enough to saturate a 100 Mbps link for ~2 seconds
                ck_size = 25  # 25MB
                start = time.monotonic()
                total_bytes = 0

                while time.monotonic() - start < duration_seconds:
                    with client.stream("GET", f"{download_url}?ckSize={ck_size}") as r:
                        if r.status_code != 200:
                            break
                        for data in r.iter_bytes(chunk_size=65536):
                            total_bytes += len(data)

                elapsed = time.monotonic() - start

            if elapsed <= 0 or total_bytes == 0:
                return {
                    "download_speed_mbps": None,
                    "bytes_downloaded": 0,
                    "elapsed_seconds": 0,
                    "error": "No data received from LibreSpeed server",
                }

            speed_mbps = (total_bytes * 8) / (elapsed * 1_000_000)

            return {
                "download_speed_mbps": round(speed_mbps, 2),
                "bytes_downloaded": total_bytes,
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


async def librespeed_upload_test(
    server_url: str,
    duration_seconds: float = 5.0,
) -> Dict[str, Any]:
    """Upload speed test against LibreSpeed backend.

    POSTs data to the LibreSpeed empty.php endpoint using a persistent
    connection.

    Args:
        server_url: Base URL of the LibreSpeed backend
        duration_seconds: Maximum test duration

    Returns:
        Dict with upload_speed_mbps, bytes_uploaded, etc.
    """
    def do_test():
        try:
            base = server_url.rstrip("/")
            upload_url = f"{base}/backend/empty.php"

            # 2MB upload chunks — use random data to prevent compression inflating results
            payload = os.urandom(2_000_000)

            with httpx.Client(verify=False, timeout=15, follow_redirects=True) as client:
                total_bytes = 0
                start = time.monotonic()

                while time.monotonic() - start < duration_seconds:
                    r = client.post(upload_url, content=payload)
                    if r.status_code in (200, 201, 204):
                        total_bytes += len(payload)
                    else:
                        break

                    # If first upload failed, server may not support uploads
                    if total_bytes == 0 and time.monotonic() - start > 2:
                        break

                elapsed = time.monotonic() - start

            if elapsed <= 0 or total_bytes == 0:
                return {
                    "upload_speed_mbps": None,
                    "bytes_uploaded": 0,
                    "error": "Upload failed — server may not support uploads",
                }

            speed_mbps = (total_bytes * 8) / (elapsed * 1_000_000)

            return {
                "upload_speed_mbps": round(speed_mbps, 2),
                "bytes_uploaded": total_bytes,
                "elapsed_seconds": round(elapsed, 2),
            }
        except Exception as e:
            return {
                "upload_speed_mbps": None,
                "bytes_uploaded": 0,
                "error": str(e),
            }

    return await asyncio.to_thread(do_test)


async def collect_and_store_librespeed_download(
    conn,
    session_id: int,
    server_url: str,
    plan_download_mbps: Optional[float] = None,
) -> Dict[str, Any]:
    """Run LibreSpeed download test and store results.

    Stores download speed as 'download_speed_cdn' metric type (for
    compatibility with existing dashboard charts and analytics).
    Also calculates plan_utilization when plan speed is configured.
    """
    from storage.models import insert_metric

    result = await librespeed_download_test(server_url)
    result["server"] = server_url

    speed = result.get("download_speed_mbps")
    if speed is not None and speed > 0:
        insert_metric(
            conn, session_id, "download_speed_cdn",
            "LibreSpeed", speed, "Mbps",
        )

        if plan_download_mbps and plan_download_mbps > 0:
            utilization = (speed / plan_download_mbps) * 100
            insert_metric(
                conn, session_id, "plan_utilization",
                "LibreSpeed", round(utilization, 1), "%",
            )
    else:
        logger.debug(
            "LibreSpeed download test returned no valid result: %s",
            result.get("error", "unknown"),
        )

    return result


async def collect_and_store_librespeed_upload(
    conn,
    session_id: int,
    server_url: str,
    plan_upload_mbps: Optional[float] = None,
) -> Dict[str, Any]:
    """Run LibreSpeed upload test and store results.

    Stores upload speed as 'upload_speed_cdn' metric type.
    """
    from storage.models import insert_metric

    result = await librespeed_upload_test(server_url)
    result["server"] = server_url

    speed = result.get("upload_speed_mbps")
    if speed is not None and speed > 0:
        insert_metric(
            conn, session_id, "upload_speed_cdn",
            "LibreSpeed", speed, "Mbps",
        )
    else:
        logger.debug(
            "LibreSpeed upload test returned no valid result: %s",
            result.get("error", "unknown"),
        )

    return result
