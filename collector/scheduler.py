"""Scheduler for periodic metric collection."""

import asyncio
from typing import Callable, Optional, Any, Dict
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

    def schedule_ping_collection(
        self,
        interval_seconds: int,
        collect_func: Callable,
        conn: Any,
        targets: list,
        session_id: int,
    ) -> None:
        """Schedule periodic ping collection.

        Args:
            interval_seconds: How often to collect pings
            collect_func: Async function to call for collection
            conn: Database connection
            targets: List of ping targets
            session_id: Current session ID
        """
        self.current_session_id = session_id
        self.ping_targets = targets

        async def wrapped_collect():
            await collect_func(conn, session_id, targets)

        self.scheduler.add_job(
            wrapped_collect,
            trigger=IntervalTrigger(seconds=interval_seconds),
            id="ping_collection",
            replace_existing=True,
        )

    def schedule_job(
        self,
        job_id: str,
        interval_seconds: int,
        func: Callable,
        *args: Any,
        **kwargs: Any,
    ) -> None:
        """Schedule a periodic job.

        Args:
            job_id: Unique job identifier
            interval_seconds: How often to run
            func: Async callable to run
            *args: Positional args for func
            **kwargs: Keyword args for func
        """
        async def wrapped():
            await func(*args, **kwargs)

        self.scheduler.add_job(
            wrapped,
            trigger=IntervalTrigger(seconds=interval_seconds),
            id=job_id,
            replace_existing=True,
        )

    def remove_ping_collection(self) -> None:
        """Remove the scheduled ping collection job."""
        try:
            self.scheduler.remove_job("ping_collection")
        except Exception:
            pass  # Job may not exist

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
        """Check if scheduler is running.

        Returns:
            True if scheduler is running
        """
        return self.scheduler.running
