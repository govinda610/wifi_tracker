"""Integration tests for the complete application."""

import pytest
import sqlite3
from storage.models import create_session, get_session_metrics, create_schema
from collector.ping_monitor import collect_and_store_ping


@pytest.mark.asyncio
async def test_full_collection_flow(tmp_path):
    """Test complete flow: create session, collect pings, verify data."""
    db_file = str(tmp_path / "test.db")
    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    create_schema(conn)

    try:
        session_id = create_session(conn, "Integration Test Session")
        targets = [{"name": "Localhost", "host": "127.0.0.1"}]

        results = await collect_and_store_ping(conn, session_id, targets)

        assert len(results) > 0
        assert results[0]["name"] == "Localhost"

        metrics = get_session_metrics(conn, session_id)
        assert len(metrics) >= 3  # ping_rtt, packet_loss, jitter
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_scheduler_integration(tmp_path):
    """Test scheduler properly triggers collection."""
    import asyncio
    from collector.scheduler import PingScheduler
    from collector.ping_monitor import collect_and_store_ping

    db_file = str(tmp_path / "test.db")
    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    create_schema(conn)

    try:
        session_id = create_session(conn, "Scheduler Test")
        targets = [{"name": "Localhost", "host": "127.0.0.1"}]

        scheduler = PingScheduler()

        collection_count = 0

        async def counting_collect(conn, sid, tgts):
            nonlocal collection_count
            collection_count += 1
            await collect_and_store_ping(conn, sid, tgts)

        scheduler.schedule_job(
            "ping_collection", 1,
            counting_collect, conn, session_id, targets,
        )
        scheduler.start()

        await asyncio.sleep(2.5)

        scheduler.stop()

        assert collection_count >= 1

        metrics = get_session_metrics(conn, session_id)
        assert len(metrics) >= 3
    finally:
        conn.close()
