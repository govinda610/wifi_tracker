"""Tests for scheduler."""

import pytest
import asyncio
from collector.scheduler import PingScheduler


def test_scheduler_initialization():
    """Test scheduler can be initialized."""
    scheduler = PingScheduler()
    assert not scheduler.is_running()
    assert scheduler.current_session_id is None


@pytest.mark.asyncio
async def test_scheduler_start_stop():
    """Test starting and stopping scheduler."""
    scheduler = PingScheduler()

    scheduler.start()
    assert scheduler.is_running()

    scheduler.stop()
    # Give scheduler time to shutdown
    await asyncio.sleep(0.1)
    assert not scheduler.is_running()


@pytest.mark.asyncio
async def test_schedule_ping_collection(db_conn):
    """Test scheduling ping collection."""
    from storage.models import create_session
    from unittest.mock import AsyncMock

    scheduler = PingScheduler()
    scheduler.start()

    # Mock collect function
    mock_collect = AsyncMock()

    session_id = create_session(db_conn, "Test")
    targets = [{"name": "Test", "host": "127.0.0.1"}]

    # Schedule with short interval for testing
    scheduler.schedule_ping_collection(
        interval_seconds=1,
        collect_func=mock_collect,
        conn=db_conn,
        targets=targets,
        session_id=session_id,
    )

    # Wait for at least one execution
    await asyncio.sleep(1.5)

    # Verify collect was called
    assert mock_collect.call_count >= 1

    scheduler.stop()


@pytest.mark.asyncio
async def test_remove_ping_collection():
    """Test removing scheduled job."""
    from unittest.mock import AsyncMock

    scheduler = PingScheduler()
    scheduler.start()

    async def dummy_collect(conn, session_id, targets):
        pass

    scheduler.schedule_ping_collection(
        interval_seconds=30,
        collect_func=dummy_collect,
        conn=None,
        targets=[],
        session_id=1,
    )

    scheduler.remove_ping_collection()

    # Should not raise exception
    scheduler.remove_ping_collection()  # Call again, should be idempotent

    scheduler.stop()
