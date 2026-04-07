"""Speed test collectors — Ookla full speed test.

The primary frequent speed tester is now collector/librespeed_tester.py,
which runs against a self-hosted LibreSpeed backend every 60 seconds.

This module retains the Ookla speed test, which runs less frequently
(every 15 min) to provide ground-truth calibration readings.
"""

import asyncio
import time
from typing import Dict, Any, Optional

_ookla_server_index = 0  # Module-level rotation counter


async def ookla_speed_test(rotate_servers: bool = True, server_count: int = 5) -> Dict[str, Any]:
    """Full Ookla speed test with server rotation.

    Returns:
        Dict with download_speed_mbps, upload_speed_mbps, ping_ms, server, jitter_ms
    """
    global _ookla_server_index

    def do_test():
        global _ookla_server_index
        try:
            import speedtest
            s = speedtest.Speedtest()

            if rotate_servers:
                servers = s.get_servers()
                all_servers = [srv for sublist in servers.values() for srv in sublist]
                all_servers.sort(key=lambda x: x.get('d', 9999))
                top_servers = all_servers[:server_count]

                if top_servers:
                    chosen = top_servers[_ookla_server_index % len(top_servers)]
                    _ookla_server_index += 1
                    s.get_best_server(servers={chosen['id']: [chosen]})
                else:
                    s.get_best_server()
            else:
                s.get_best_server()

            download = s.download()
            upload = s.upload()
            ping = s.results.ping

            return {
                "download_speed_mbps": round(download / 1_000_000, 2),
                "upload_speed_mbps": round(upload / 1_000_000, 2),
                "ping_ms": round(ping, 2),
                "server": s.results.server.get("sponsor", "Unknown"),
                "server_id": s.results.server.get("id"),
                "jitter_ms": None,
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

    result = await ookla_speed_test(rotate_servers=True, server_count=5)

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
