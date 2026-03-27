"""Scheduler for periodic ping collection."""

import asyncio
from typing import Callable, Optional, Any
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger


class PingScheduler:
    """Manages scheduled ping collection tasks."""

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

    def remove_ping_collection(self) -> None:
        """Remove the scheduled ping collection job."""
        try:
            self.scheduler.remove_job("ping_collection")
        except Exception:
            pass  # Job may not exist

    def is_running(self) -> bool:
        """Check if scheduler is running.

        Returns:
            True if scheduler is running
        """
        return self.scheduler.running
