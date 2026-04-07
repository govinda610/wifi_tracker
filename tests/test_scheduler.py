"""Tests for scheduler."""

import pytest
import asyncio
from collector.scheduler import PingScheduler


def test_scheduler_initialization():
    """Test scheduler can be initialized."""
    scheduler = PingScheduler()
    assert not scheduler.is_running()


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
async def test_schedule_job():
    """Test scheduling a periodic job."""
    from storage.models import create_session, get_connection
    from unittest.mock import AsyncMock

    scheduler = PingScheduler()
    scheduler.start()

    # Mock collect function
    mock_collect = AsyncMock()

    # Schedule with short interval for testing
    scheduler.schedule_job("test_job", 1, mock_collect, "arg1", "arg2")

    # Wait for at least one execution
    await asyncio.sleep(1.5)

    # Verify collect was called
    assert mock_collect.call_count >= 1
    mock_collect.assert_called_with("arg1", "arg2")

    scheduler.stop()


@pytest.mark.asyncio
async def test_remove_job():
    """Test removing a scheduled job."""
    from unittest.mock import AsyncMock

    scheduler = PingScheduler()
    scheduler.start()

    async def dummy_job():
        pass

    scheduler.schedule_job("test_job", 30, dummy_job)

    scheduler.remove_job("test_job")

    # Should not raise exception
    scheduler.remove_job("test_job")  # Call again, should be idempotent

    scheduler.stop()


def test_list_jobs():
    """Test listing scheduled jobs."""
    scheduler = PingScheduler()

    async def dummy():
        pass

    scheduler.schedule_job("job_a", 10, dummy)
    scheduler.schedule_job("job_b", 30, dummy)

    jobs = scheduler.list_jobs()
    assert "job_a" in jobs
    assert "job_b" in jobs
