"""Speed test collector — Official Ookla CLI binary.

Uses the official Ookla speedtest CLI binary (same engine as speedtest.net)
for accurate ground-truth speed measurements. Runs every 15 minutes.

The official binary is far more accurate than the abandoned Python
`speedtest-cli` package, which has known bugs with server rotation
and severely underreports upload speeds.
"""

import asyncio
import json
import logging
import subprocess
import shutil
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)


def _find_speedtest_binary() -> Optional[str]:
    """Find the official Ookla speedtest binary on the system."""
    # Check common locations
    for path in [
        "/opt/homebrew/bin/speedtest",
        "/usr/local/bin/speedtest",
        "/usr/bin/speedtest",
    ]:
        if shutil.which(path):
            return path
    # Fall back to PATH lookup
    return shutil.which("speedtest")


def _run_ookla_test() -> Dict[str, Any]:
    """Run the official Ookla speedtest CLI and parse JSON output.

    Returns:
        Dict with download_speed_mbps, upload_speed_mbps, ping_ms,
        jitter_ms, packet_loss, server info, etc.
    """
    binary = _find_speedtest_binary()
    if not binary:
        return {
            "download_speed_mbps": None,
            "upload_speed_mbps": None,
            "ping_ms": None,
            "error": "Ookla speedtest binary not found. Install with: brew tap teamookla/speedtest && brew install speedtest",
        }

    try:
        result = subprocess.run(
            [binary, "--accept-license", "--accept-gdpr", "--format=json", "-p", "no"],
            capture_output=True,
            text=True,
            timeout=120,
        )

        if result.returncode != 0:
            stderr = result.stderr.strip()
            logger.error("Ookla CLI failed (exit %d): %s", result.returncode, stderr)
            return {
                "download_speed_mbps": None,
                "upload_speed_mbps": None,
                "ping_ms": None,
                "error": f"Ookla CLI exit code {result.returncode}: {stderr[:200]}",
            }

        data = json.loads(result.stdout)

        # bandwidth is in bytes/sec — convert to Mbps
        dl_bandwidth = data.get("download", {}).get("bandwidth", 0)
        ul_bandwidth = data.get("upload", {}).get("bandwidth", 0)
        ping_info = data.get("ping", {})
        packet_loss = data.get("packetLoss", 0)
        server_info = data.get("server", {})

        return {
            "download_speed_mbps": round(dl_bandwidth * 8 / 1_000_000, 2) if dl_bandwidth else None,
            "upload_speed_mbps": round(ul_bandwidth * 8 / 1_000_000, 2) if ul_bandwidth else None,
            "ping_ms": round(ping_info.get("latency", 0), 2),
            "jitter_ms": round(ping_info.get("jitter", 0), 2),
            "packet_loss": packet_loss,
            "server": server_info.get("name", "Unknown"),
            "server_id": server_info.get("id"),
            "server_location": server_info.get("location", ""),
            "result_url": data.get("result", {}).get("url", ""),
        }

    except subprocess.TimeoutExpired:
        return {
            "download_speed_mbps": None,
            "upload_speed_mbps": None,
            "ping_ms": None,
            "error": "Ookla CLI timed out after 120s",
        }
    except json.JSONDecodeError as e:
        return {
            "download_speed_mbps": None,
            "upload_speed_mbps": None,
            "ping_ms": None,
            "error": f"Failed to parse Ookla output: {e}",
        }
    except Exception as e:
        return {
            "download_speed_mbps": None,
            "upload_speed_mbps": None,
            "ping_ms": None,
            "error": str(e),
        }


async def ookla_speed_test() -> Dict[str, Any]:
    """Run Ookla speed test in a thread to avoid blocking the event loop."""
    return await asyncio.to_thread(_run_ookla_test)


async def collect_and_store_ookla(
    conn,
    session_id: int,
    plan_download_mbps: Optional[float] = None,
    plan_upload_mbps: Optional[float] = None,
) -> Dict[str, Any]:
    """Run Ookla speed test and store results.

    Stores as separate metric types (download_speed_ookla, upload_speed_ookla)
    so the dashboard can display Ookla data alongside LibreSpeed data.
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

    if result.get("error"):
        logger.warning("Ookla speed test error: %s", result["error"])
    else:
        logger.info(
            "Ookla: DL=%.1f Mbps, UL=%.1f Mbps, Ping=%.1f ms, Server=%s",
            result.get("download_speed_mbps", 0),
            result.get("upload_speed_mbps", 0),
            result.get("ping_ms", 0),
            result.get("server", "Unknown"),
        )

    return result
