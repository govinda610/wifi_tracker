"""DNS resolution time monitoring collector."""

import asyncio
import socket
import time
from typing import List, Dict, Any, Optional

try:
    import dns.resolver
    import dns.rdatatype
    HAS_DNSPYTHON = True
except ImportError:
    HAS_DNSPYTHON = False


async def dns_lookup(hostname: str, dns_server: Optional[str] = None, timeout: float = 5.0) -> Dict[str, Any]:
    """Measure DNS resolution time for a hostname.

    Args:
        hostname: Domain to resolve (e.g., 'google.com')
        dns_server: DNS server to use (None for system default)
        timeout: Timeout in seconds

    Returns:
        Dict with resolution_time_ms, success, error
    """
    def do_lookup():
        try:
            start = time.monotonic()

            if dns_server and HAS_DNSPYTHON:
                # Use dnspython to query the specific DNS server
                resolver = dns.resolver.Resolver()
                resolver.nameservers = [dns_server]
                resolver.timeout = timeout
                resolver.lifetime = timeout
                resolver.resolve(hostname, dns.rdatatype.A)
            else:
                # Fall back to system resolver
                socket.getaddrinfo(hostname, None)

            elapsed_ms = (time.monotonic() - start) * 1000
            return {
                "resolution_time_ms": round(elapsed_ms, 2),
                "success": True,
                "error": None,
            }
        except Exception as e:
            return {
                "resolution_time_ms": None,
                "success": False,
                "error": str(e),
            }

    return await asyncio.to_thread(do_lookup)


async def check_multiple_dns(
    dns_servers: List[Dict[str, str]],
    test_hostname: str = "google.com",
) -> List[Dict[str, Any]]:
    """Check DNS resolution time for multiple DNS servers.

    Args:
        dns_servers: List of dicts with 'name' and 'host' keys
        test_hostname: Domain to resolve for testing

    Returns:
        List of DNS check results
    """
    results = []
    for server in dns_servers:
        host = server["host"]
        if host == "auto":
            host = None  # Use system default

        result = await dns_lookup(test_hostname, dns_server=host)
        result["name"] = server["name"]
        result["dns_server"] = server["host"]
        results.append(result)

    return results


async def collect_and_store_dns(
    conn,
    session_id: int,
    dns_servers: List[Dict[str, str]],
    test_hostname: str = "google.com",
) -> List[Dict[str, Any]]:
    """Check DNS servers and store results.

    Args:
        conn: SQLite connection object
        session_id: Current session ID
        dns_servers: List of DNS server configs
        test_hostname: Domain to resolve for testing

    Returns:
        List of DNS check results
    """
    from storage.models import insert_metric

    results = await check_multiple_dns(dns_servers, test_hostname)

    for result in results:
        if result.get("resolution_time_ms") is not None:
            insert_metric(
                conn, session_id, "dns_resolution_time",
                result["name"], result["resolution_time_ms"], "ms",
            )

    # Calculate aggregate failure rate
    total = len(results)
    failures = sum(1 for r in results if not r.get("success", True))
    if total > 0:
        failure_rate = (failures / total) * 100
        insert_metric(
            conn, session_id, "dns_failure_rate",
            "All DNS", round(failure_rate, 1), "%",
        )

    return results
