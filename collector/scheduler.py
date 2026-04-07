"""Scheduler for periodic metric collection."""

import asyncio
import os
from typing import Callable, Optional, Any

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger


class PingScheduler:
    """Manages scheduled collection of all metric types."""

    def __init__(self):
        """Initialize the scheduler."""
        self.scheduler = AsyncIOScheduler()
        self.current_session_id: Optional[int] = None
        self.ping_targets: list = []

    def start(self) -> None:
        """Start the scheduler."""
        if not self.scheduler.running:
            self.scheduler.start()

    def stop(self) -> None:
        """Stop the scheduler."""
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)

    def schedule_job(
        self,
        job_id: str,
        interval_seconds: int,
        func: Callable,
        *args: Any,
        **kwargs: Any,
    ) -> None:
        """Schedule a periodic job."""
        async def wrapped():
            await func(*args, **kwargs)

        self.scheduler.add_job(
            wrapped,
            trigger=IntervalTrigger(seconds=interval_seconds),
            id=job_id,
            replace_existing=True,
        )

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
