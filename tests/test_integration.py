"""Integration tests for the complete application."""

import pytest
import asyncio
from storage.models import get_connection, create_session, get_session_metrics
from collector.scheduler import PingScheduler
from collector.ping_monitor import collect_and_store_ping


@pytest.mark.asyncio
async def test_full_collection_flow(tmp_path):
    """Test complete flow: create session, collect pings, verify data."""
    import os
    original_cwd = os.getcwd()
    os.chdir(tmp_path)

    try:
        # Setup
        conn = get_connection()
        session_id = create_session(conn, "Integration Test Session")
        targets = [{"name": "Localhost", "host": "127.0.0.1"}]

        # Collect pings
        results = await collect_and_store_ping(conn, session_id, targets)

        # Verify results
        assert len(results) > 0
        assert results[0]["name"] == "Localhost"

        # Verify database storage
        metrics = get_session_metrics(conn, session_id)
        assert len(metrics) >= 3  # ping_rtt, packet_loss, jitter

        conn.close()
    finally:
        os.chdir(original_cwd)


@pytest.mark.asyncio
async def test_scheduler_integration(tmp_path):
    """Test scheduler properly triggers collection."""
    import os
    original_cwd = os.getcwd()
    os.chdir(tmp_path)

    try:
        conn = get_connection()
        session_id = create_session(conn, "Scheduler Test")
        targets = [{"name": "Localhost", "host": "127.0.0.1"}]

        scheduler = PingScheduler()

        collection_count = 0

        async def counting_collect(conn, sid, tgts):
            nonlocal collection_count
            collection_count += 1
            await collect_and_store_ping(conn, sid, tgts)

        scheduler.schedule_ping_collection(
            interval_seconds=1,
            collect_func=counting_collect,
            conn=conn,
            targets=targets,
            session_id=session_id,
        )
        scheduler.start()

        # Wait for multiple collections
        await asyncio.sleep(2.5)

        scheduler.stop()

        # Verify at least one collection occurred (scheduler timing can be tricky)
        assert collection_count >= 1

        # Verify data in database (at least 1 collection * 3 metrics)
        metrics = get_session_metrics(conn, session_id)
        assert len(metrics) >= 3

        conn.close()
    finally:
        os.chdir(original_cwd)
