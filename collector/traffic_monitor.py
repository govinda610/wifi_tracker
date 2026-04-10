"""Network traffic bandwidth monitoring using psutil.

Samples bytes sent/received per interface and computes bandwidth.
Gracefully degrades if psutil is not installed.
"""

import asyncio
import logging
import time
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

try:
    import psutil
    HAS_PSUTIL = True
except ImportError:
    HAS_PSUTIL = False
    logger.info("psutil not installed — traffic monitoring disabled")


class TrafficMonitor:
    """Samples network interface counters and computes bandwidth."""
    
    def __init__(self):
        self._last_sample = None
        self._last_time = None
    
    async def sample(self) -> dict:
        """Take a bandwidth sample.
        
        Returns bandwidth in Mbps (computed from delta since last sample).
        First call returns zeroes (no delta available).
        """
        if not HAS_PSUTIL:
            return None
        
        def do_sample():
            counters = psutil.net_io_counters()
            now = time.monotonic()
            
            result = {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "bytes_sent": counters.bytes_sent,
                "bytes_recv": counters.bytes_recv,
                "packets_sent": counters.packets_sent,
                "packets_recv": counters.packets_recv,
                "bandwidth_up_mbps": 0.0,
                "bandwidth_down_mbps": 0.0,
            }
            
            if self._last_sample is not None and self._last_time is not None:
                elapsed = now - self._last_time
                if elapsed > 0:
                    bytes_sent_delta = counters.bytes_sent - self._last_sample.bytes_sent
                    bytes_recv_delta = counters.bytes_recv - self._last_sample.bytes_recv
                    result["bandwidth_up_mbps"] = round((bytes_sent_delta * 8) / (elapsed * 1_000_000), 2)
                    result["bandwidth_down_mbps"] = round((bytes_recv_delta * 8) / (elapsed * 1_000_000), 2)
            
            self._last_sample = counters
            self._last_time = now
            return result
        
        return await asyncio.to_thread(do_sample)
    
    async def get_top_connections(self, limit: int = 10) -> list:
        """Get top network connections by remote address.
        
        Returns list of active connections with remote address and status.
        """
        if not HAS_PSUTIL:
            return []
        
        def do_get():
            try:
                connections = psutil.net_connections(kind='inet')
                active = [c for c in connections if c.status == 'ESTABLISHED' and c.raddr]
                
                # Count connections per remote IP
                from collections import Counter
                remote_counts = Counter(c.raddr.ip for c in active)
                
                return [
                    {"remote_ip": ip, "connection_count": count}
                    for ip, count in remote_counts.most_common(limit)
                ]
            except (psutil.AccessDenied, PermissionError):
                logger.debug("Cannot access connection list — insufficient permissions")
                return []
        
        return await asyncio.to_thread(do_get)


async def collect_and_store_traffic(conn, session_id: int, monitor: TrafficMonitor):
    """Sample traffic and store in database."""
    from storage.models import store_traffic_sample
    
    sample = await monitor.sample()
    if sample is None:
        return
    
    # Add top connections
    top_conns = await monitor.get_top_connections()
    sample["top_connections"] = top_conns
    sample["interface"] = "all"  # Aggregate
    
    store_traffic_sample(conn, session_id, sample)
    conn.commit()
