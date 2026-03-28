"""Speed test collectors - CDN micro-test and Ookla speed test."""

import asyncio
import time
import random
import concurrent.futures
from typing import List, Dict, Any, Optional

import httpx

_ookla_server_index = 0  # Module-level counter


async def cdn_speed_test(
    host: str,
    duration_seconds: float = 8.0,
) -> Dict[str, Any]:
    """Progressive parallel CDN speed test.

    Uses multiple small parallel downloads to saturate the link,
    avoiding rate limits and single-connection bottlenecks.
    """
    def do_test():
        try:
            # Progressive sizing — start small, get bigger
            test_plan = [
                (100_000, 4),    # 4 x 100KB  (warmup)
                (1_000_000, 4),  # 4 x 1MB    (main test)
            ]

            # Build URL based on host
            if "cloudflare" in host:
                # If host contains protocol, extract netloc
                clean_host = host
                if "://" in host:
                    from urllib.parse import urlparse
                    clean_host = urlparse(host).netloc
                make_url = lambda size: f"https://{clean_host}/__down?bytes={size}"
            else:
                if "://" in host:
                    make_url = lambda _: host
                else:
                    make_url = lambda _: f"https://{host}/"

            total_bytes = 0
            start = time.monotonic()

            for chunk_size, count in test_plan:
                if time.monotonic() - start >= duration_seconds:
                    break

                url = make_url(chunk_size)

                def download_chunk(url):
                    """Download a single chunk, return bytes downloaded."""
                    try:
                        with httpx.stream("GET", url, timeout=10, follow_redirects=True) as r:
                            if r.status_code == 429:
                                return 0  # Rate limited — skip
                            if r.status_code != 200:
                                return 0
                            downloaded = 0
                            for data in r.iter_bytes(chunk_size=16384):
                                downloaded += len(data)
                                if downloaded >= chunk_size:
                                    break
                            return downloaded
                    except Exception:
                        return 0

                # Run downloads in parallel
                with concurrent.futures.ThreadPoolExecutor(max_workers=count) as pool:
                    futures = [pool.submit(download_chunk, url) for _ in range(count)]
                    for f in concurrent.futures.as_completed(futures):
                        total_bytes += f.result()

            elapsed = time.monotonic() - start
            speed_mbps = (total_bytes * 8) / (elapsed * 1_000_000) if elapsed > 0 else 0

            return {
                "download_speed_mbps": round(speed_mbps, 2),
                "bytes_downloaded": total_bytes,
                "elapsed_seconds": round(elapsed, 2),
                "connections": sum(c for _, c in test_plan),
            }
        except Exception as e:
            return {
                "download_speed_mbps": None,
                "bytes_downloaded": 0,
                "elapsed_seconds": 0,
                "error": str(e),
            }

    return await asyncio.to_thread(do_test)


async def cloudflare_upload_test(duration_seconds: float = 5.0) -> Dict[str, Any]:
    """Upload speed test using Cloudflare's __up endpoint.

    POSTs random data to speed.cloudflare.com/__up.
    Cloudflare discards the data and responds when complete.
    """
    def do_test():
        try:
            url = "https://speed.cloudflare.com/__up"
            # Generate random payload (1MB chunks)
            payload = b'\x00' * 1_000_000  # 1MB of null bytes
            total_bytes = 0
            start = time.monotonic()

            while time.monotonic() - start < duration_seconds:
                try:
                    response = httpx.post(url, content=payload, timeout=10)
                    if response.status_code == 200:
                        total_bytes += len(payload)
                    elif response.status_code == 429:
                        break  # Rate limited
                except Exception:
                    break

            elapsed = time.monotonic() - start
            speed_mbps = (total_bytes * 8) / (elapsed * 1_000_000) if elapsed > 0 else 0

            return {
                "upload_speed_mbps": round(speed_mbps, 2),
                "bytes_uploaded": total_bytes,
                "elapsed_seconds": round(elapsed, 2),
            }
        except Exception as e:
            return {"upload_speed_mbps": None, "error": str(e)}

    return await asyncio.to_thread(do_test)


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
                # Flatten server list and pick from top N by distance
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

            download = s.download()  # bits per second
            upload = s.upload()      # bits per second
            ping = s.results.ping   # ms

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


class SpeedTestPool:
    """Rotates through multiple speed test providers."""

    def __init__(self, pool_config: list):
        self.providers = pool_config
        self.current_index = 0

    def next_provider(self) -> dict:
        """Get the next provider in rotation."""
        if not self.providers:
            return {}
        provider = self.providers[self.current_index % len(self.providers)]
        self.current_index += 1
        return provider

    async def run_next_test(self) -> Dict[str, Any]:
        """Run the next speed test in the rotation."""
        provider = self.next_provider()
        if not provider:
            return {"error": "No providers configured"}

        name = provider.get("name", "Unknown")
        result = {"provider": name}

        if "download_url" in provider:
            host = provider["download_url"]
            dl_result = await cdn_speed_test(host)
            result.update(dl_result)
            result["test_type"] = "download"

        if "upload_url" in provider:
            ul_result = await cloudflare_upload_test()
            result.update(ul_result)
            result["test_type"] = "upload"

        return result


async def collect_and_store_speed(
    conn,
    session_id: int,
    cdn_hosts: List[str],
    plan_download_mbps: Optional[float] = None,
) -> List[Dict[str, Any]]:
    """Run CDN speed tests and store results."""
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


async def collect_and_store_pool_speed(
    conn,
    session_id: int,
    pool: SpeedTestPool,
) -> Dict[str, Any]:
    """Run speed test from pool and store results."""
    from storage.models import insert_metric

    result = await pool.run_next_test()
    provider = result.get("provider", "Unknown")

    if result.get("download_speed_mbps") is not None:
        insert_metric(
            conn, session_id, "download_speed_cdn",
            provider, result["download_speed_mbps"], "Mbps",
        )

    if result.get("upload_speed_mbps") is not None:
        insert_metric(
            conn, session_id, "upload_speed_cdn",
            provider, result["upload_speed_mbps"], "Mbps",
        )

    return result


async def collect_and_store_ookla(
    conn,
    session_id: int,
    plan_download_mbps: Optional[float] = None,
    plan_upload_mbps: Optional[float] = None,
) -> Dict[str, Any]:
    """Run Ookla speed test and store results."""
    from storage.models import insert_metric

    # Use default rotation settings or could be pulled from config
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
