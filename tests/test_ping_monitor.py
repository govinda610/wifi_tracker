"""Tests for ping monitor."""

import pytest
from collector.ping_monitor import ping_target, ping_multiple_targets, resolve_auto_targets, collect_and_store_ping


@pytest.mark.asyncio
async def test_ping_target_localhost():
    """Test pinging localhost (should always work)."""
    result = await ping_target("127.0.0.1", count=2)

    assert "avg_rtt_ms" in result
    assert "packet_loss_pct" in result
    assert "jitter_ms" in result
    assert result["sent"] == 2
    # Localhost should have minimal packet loss
    assert result["packet_loss_pct"] < 100


@pytest.mark.asyncio
async def test_ping_multiple_targets():
    """Test pinging multiple targets concurrently."""
    targets = [
        {"name": "Localhost", "host": "127.0.0.1"},
        {"name": "Test", "host": "127.0.0.1"},  # Same, different name
    ]

    results = await ping_multiple_targets(targets)

    assert len(results) == 2
    for result in results:
        assert "name" in result
        assert "host" in result
        assert "avg_rtt_ms" in result


def test_resolve_auto_targets():
    """Test that 'auto' host is resolved to gateway."""
    targets = [
        {"name": "Router", "host": "auto"},
        {"name": "Google", "host": "8.8.8.8"},
    ]

    resolved = resolve_auto_targets(targets)

    assert len(resolved) == 2
    assert resolved[0]["host"] != "auto"
    # Should be an IP address
    assert "." in resolved[0]["host"]
    # Second target unchanged
    assert resolved[1]["host"] == "8.8.8.8"


def test_get_default_gateway():
    """Test gateway detection returns something plausible."""
    from collector.ping_monitor import get_default_gateway

    gateway = get_default_gateway()

    assert isinstance(gateway, str)
    assert gateway != "auto"
    # Should be an IP address format
    assert "." in gateway or gateway == "127.0.0.1"


@pytest.mark.asyncio
async def test_collect_and_store_ping(db_conn):
    """Test full flow: ping and store in database."""
    from storage.models import create_session, get_session_metrics

    session_id = create_session(db_conn, "Test Session")

    targets = [
        {"name": "Localhost", "host": "127.0.0.1"},
    ]

    results = await collect_and_store_ping(db_conn, session_id, targets)

    # Verify results returned
    assert len(results) == 1
    assert results[0]["name"] == "Localhost"

    # Verify stored in database
    ping_metrics = get_session_metrics(db_conn, session_id)
    assert len(ping_metrics) > 0
    assert ping_metrics[0]["target"] == "Localhost"

    loss_metrics = get_session_metrics(db_conn, session_id, "packet_loss")
    assert len(loss_metrics) > 0

    jitter_metrics = get_session_metrics(db_conn, session_id, "jitter")
    assert len(jitter_metrics) > 0
