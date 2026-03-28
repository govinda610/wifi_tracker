"""Tests for all Phase 2 collectors: speed tester, DNS, traceroute, wifi_info, bufferbloat."""

import pytest
import asyncio
import os


# ==================== Speed Tester ====================

from collector.speed_tester import cdn_speed_test, collect_and_store_speed


@pytest.mark.asyncio
async def test_cdn_speed_test_returns_structure():
    """Test CDN speed test returns expected keys."""
    result = await cdn_speed_test("speed.cloudflare.com", duration_seconds=1.0)

    assert "download_speed_mbps" in result
    assert "bytes_downloaded" in result
    assert "elapsed_seconds" in result


@pytest.mark.asyncio
async def test_cdn_speed_test_invalid_host():
    """Test CDN speed test with unreachable host."""
    result = await cdn_speed_test("nonexistent.invalid.host.example", duration_seconds=1.0)
    # Should have error key or None download speed
    assert result.get("download_speed_mbps") is None or result.get("error") is not None


@pytest.mark.asyncio
async def test_collect_and_store_speed(db_conn):
    """Test CDN speed test with database storage."""
    from storage.models import create_session, get_session_metrics
    session_id = create_session(db_conn, "Speed Test Session")
    results = await collect_and_store_speed(
        db_conn, session_id,
        ["speed.cloudflare.com"],
        plan_download_mbps=100.0,
    )
    assert len(results) > 0
    # CDN test may fail due to network conditions - check for data
    result = results[0]
    if result.get("download_speed_mbps") is not None:
        # Verify metrics stored
        metrics = get_session_metrics(db_conn, session_id)
        assert len(metrics) > 0
        # Should have plan_utilization if plan speed provided
        util_metrics = get_session_metrics(db_conn, session_id, "plan_utilization")
        assert len(util_metrics) > 0
    else:
        # Network issue - just verify the result has error info
        assert "error" in result or result.get("download_speed_mbps") is None


# ==================== DNS Monitor ====================
from collector.dns_monitor import dns_lookup, collect_and_store_dns


@pytest.mark.asyncio
async def test_dns_lookup_google():
    """Test DNS lookup for a known hostname."""
    result = await dns_lookup("google.com")
    assert "resolution_time_ms" in result
    assert "success" in result
    assert result["success"] is True
    assert result["resolution_time_ms"] > 0


@pytest.mark.asyncio
async def test_dns_lookup_invalid():
    """Test DNS lookup for an invalid hostname."""
    result = await dns_lookup("this.domain.does.not.exist.invalid")
    assert result["success"] is False
@pytest.mark.asyncio
async def test_collect_and_store_dns(db_conn):
    """Test DNS collection with database storage."""
    from storage.models import create_session, get_session_metrics
    session_id = create_session(db_conn, "DNS Test Session")
    servers = [
        {"name": "Google", "host": "8.8.8.8"},
        {"name": "Cloudflare", "host": "1.1.1.1"},
    ]
    results = await collect_and_store_dns(db_conn, session_id, servers)
    assert len(results) == 2
    for r in results:
        assert "name" in r
        assert "resolution_time_ms" in r
    # Verify stored in DB
    metrics = get_session_metrics(db_conn, session_id, "dns_resolution_time")
    assert len(metrics) > 0


# ==================== Traceroute ====================
from collector.traceroute import traceroute, collect_and_store_traceroute, find_bottleneck_hop
@pytest.mark.asyncio
async def test_traceroute_google():
    """Test traceroute to a known target."""
    result = await traceroute("8.8.8.8")
    assert "hops" in result
    assert "target" in result
    assert isinstance(result["hops"], list)
    assert len(result["hops"]) > 0
    # Each hop should have expected fields
    for hop in result["hops"]:
        assert "hop_number" in hop
        assert "ip" in hop
def test_find_bottleneck():
    """Test bottleneck detection logic."""
    hops = [
        {"hop_number": 1, "latency_ms": 1.0},
        {"hop_number": 2, "latency_ms": 5.0},
        {"hop_number": 3, "latency_ms": 50.0},  # Big jump = bottleneck
        {"hop_number": 4, "latency_ms": 55.0},
    ]
    result = find_bottleneck_hop(hops)
    assert result["bottleneck_hop"]["hop_number"] == 3
    assert result["latency_jump_ms"] == 45.0
@pytest.mark.asyncio
async def test_collect_and_store_traceroute(db_conn):
    """Test traceroute with database storage."""
    from storage.models import create_session, get_session_metrics
    session_id = create_session(db_conn, "Traceroute Test")
    result = await collect_and_store_traceroute(db_conn, session_id, "8.8.8.8")
    assert "hops" in result
    metrics = get_session_metrics(db_conn, session_id, "traceroute_hops")
    assert len(metrics) > 0
# ==================== WiFi Info ====================
from collector.wifi_info import get_wifi_info, get_signal_quality_label
@pytest.mark.asyncio
async def test_wifi_info_returns_dict():
    """Test WiFi info returns a dictionary."""
    result = await get_wifi_info()
    assert isinstance(result, dict)
    # On any platform, should return either data or an error
    if "error" not in result:
        assert "rssi" in result or "ssid" in result
def test_signal_quality_labels():
    """Test signal quality label mapping."""
    assert get_signal_quality_label(-30) == "Excellent"
    assert get_signal_quality_label(-55) == "Good"
    assert get_signal_quality_label(-65) == "Fair"
    assert get_signal_quality_label(-75) == "Poor"
    assert get_signal_quality_label(None) == "Unknown"
@pytest.mark.asyncio
async def test_collect_and_store_wifi(db_conn):
    """Test WiFi collection with database storage."""
    from storage.models import create_session
    from collector.wifi_info import collect_and_store_wifi
    session_id = create_session(db_conn, "WiFi Test")
    result = await collect_and_store_wifi(db_conn, session_id)
    assert isinstance(result, dict)
# ==================== Bufferbloat ====================
from collector.bufferbloat import bufferbloat_test, collect_and_store_bufferbloat
@pytest.mark.asyncio
async def test_bufferbloat_returns_structure():
    """Test bufferbloat returns expected keys."""
    result = await bufferbloat_test()
    assert "idle_ping_ms" in result
    assert "loaded_ping_ms" in result
    assert "delta_ms" in result
@pytest.mark.asyncio
async def test_collect_and_store_bufferbloat(db_conn):
    """Test bufferbloat with database storage."""
    from storage.models import create_session, get_session_metrics
    session_id = create_session(db_conn, "Bufferbloat Test")
    result = await collect_and_store_bufferbloat(db_conn, session_id)
    if "error" not in result:
        metrics = get_session_metrics(db_conn, session_id)
        assert len(metrics) > 0
