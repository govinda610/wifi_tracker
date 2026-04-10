"""Scheduler for periodic metric collection."""

import asyncio
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Callable, Any

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

logger = logging.getLogger(__name__)


class PingScheduler:
    """Manages scheduled collection of all metric types."""

    def __init__(self):
        """Initialize the scheduler."""
        self.scheduler = AsyncIOScheduler()

    def start(self) -> None:
        """Start the scheduler."""
        if not self.scheduler.running:
            self.scheduler.start()

    def stop(self) -> None:
        """Stop the scheduler."""
        if self.scheduler.running:
            self.scheduler.shutdown(wait=True)

    def schedule_job(
        self,
        job_id: str,
        interval_seconds: int,
        func: Callable,
        *args: Any,
        start_delay: float = 0,
        **kwargs: Any,
    ) -> None:
        """Schedule a periodic job.

        Args:
            start_delay: Seconds to wait before first run. Prevents all jobs
                         firing simultaneously on startup.
        """
        async def wrapped():
            try:
                await func(*args, **kwargs)
            except Exception:
                logger.exception("Scheduled job '%s' failed", job_id)

        job_kwargs = {
            "trigger": IntervalTrigger(seconds=interval_seconds),
            "id": job_id,
            "replace_existing": True,
        }
        if start_delay > 0:
            job_kwargs["next_run_time"] = datetime.now(timezone.utc) + timedelta(seconds=start_delay)

        self.scheduler.add_job(wrapped, **job_kwargs)

    def remove_job(self, job_id: str) -> None:
        """Remove a scheduled job by ID."""
        try:
            self.scheduler.remove_job(job_id)
        except Exception:
            pass

    def list_jobs(self) -> list:
        """List all scheduled job IDs."""
        return [job.id for job in self.scheduler.get_jobs()]

    def is_running(self) -> bool:
        """Check if scheduler is running."""
        return self.scheduler.running
