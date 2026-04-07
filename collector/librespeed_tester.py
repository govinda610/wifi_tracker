"""LibreSpeed-based speed tester — accurate, frequent, self-hosted.

Downloads from and uploads to a self-hosted LibreSpeed backend.
Uses multiple parallel connections to better saturate the link,
which is essential for accurate measurements on higher-bandwidth plans.
"""

import asyncio
import logging
import os
import time
from typing import Dict, Any, Optional

import httpx

logger = logging.getLogger(__name__)

# Number of parallel connections for download test
PARALLEL_CONNECTIONS = 4
# Chunk size in MB requested from LibreSpeed backend per connection
DOWNLOAD_CHUNK_MB = 25
# Warmup chunk in MB (establishes TLS connection before timing)
WARMUP_CHUNK_MB = 4
# Upload payload size in bytes
UPLOAD_PAYLOAD_SIZE = 2_000_000
# Read chunk size for streaming
STREAM_CHUNK_SIZE = 65536


async def librespeed_download_test(
    server_url: str,
    duration_seconds: float = 10.0,
) -> Dict[str, Any]:
    """Download speed test using multiple parallel connections.

    Uses PARALLEL_CONNECTIONS concurrent streams to better saturate
    the link, similar to how real speed test tools work.

    Args:
        server_url: Base URL of the LibreSpeed backend
        duration_seconds: Maximum test duration (default 10s)

    Returns:
        Dict with download_speed_mbps, bytes_downloaded, elapsed_seconds, etc.
    """
    def do_test():
        try:
            base = server_url.rstrip("/")
            download_url = f"{base}/backend/garbage.php"

            with httpx.Client(verify=False, timeout=60, follow_redirects=True) as client:
                # Warmup: establish TLS connection on all parallel streams
                for _ in range(PARALLEL_CONNECTIONS):
                    client.get(f"{download_url}?ckSize={WARMUP_CHUNK_MB}")

                # Download phase: run parallel streams, each downloading chunks
                results = _parallel_download(
                    client, download_url, DOWNLOAD_CHUNK_MB,
                    duration_seconds, PARALLEL_CONNECTIONS,
                )

            total_bytes, elapsed = results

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


def _parallel_download(
    client: httpx.Client,
    url: str,
    chunk_mb: int,
    duration: float,
    num_connections: int,
) -> tuple:
    """Run parallel download streams and return (total_bytes, elapsed_seconds).

    Each connection independently downloads chunks for the duration.
    All connections start simultaneously for accurate aggregate measurement.
    """
    import concurrent.futures

    total_bytes = 0
    start = time.monotonic()

    def _single_stream(stream_id: int) -> int:
        """Single connection downloading chunks for the duration."""
        stream_bytes = 0
        while time.monotonic() - start < duration:
            try:
                with client.stream("GET", f"{url}?ckSize={chunk_mb}") as resp:
                    if resp.status_code != 200:
                        break
                    for data in resp.iter_bytes(chunk_size=STREAM_CHUNK_SIZE):
                        stream_bytes += len(data)
                        # Check duration mid-stream too
                        if time.monotonic() - start >= duration:
                            break
            except Exception:
                break
        return stream_bytes

    with concurrent.futures.ThreadPoolExecutor(max_workers=num_connections) as executor:
        futures = [executor.submit(_single_stream, i) for i in range(num_connections)]
        for future in concurrent.futures.as_completed(futures):
            total_bytes += future.result()

    elapsed = time.monotonic() - start
    return total_bytes, elapsed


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

            payload = os.urandom(UPLOAD_PAYLOAD_SIZE)

            with httpx.Client(verify=False, timeout=30, follow_redirects=True) as client:
                total_bytes = 0
                start = time.monotonic()

                while time.monotonic() - start < duration_seconds:
                    r = client.post(upload_url, content=payload)
                    if r.status_code in (200, 201, 204):
                        total_bytes += len(payload)
                    else:
                        break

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
    """Run LibreSpeed download test and store results."""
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
    """Run LibreSpeed upload test and store results."""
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
