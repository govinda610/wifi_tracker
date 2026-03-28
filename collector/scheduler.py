"""Scheduler for periodic metric collection."""

import asyncio
import yaml
import os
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
        self._pool_scheduled = False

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
        """Schedule periodic ping collection."""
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
        """Schedule a periodic job."""
        async def wrapped():
            await func(*args, **kwargs)

        self.scheduler.add_job(
            wrapped,
            trigger=IntervalTrigger(seconds=interval_seconds),
            id=job_id,
            replace_existing=True,
        )

        # Auto-schedule speed pool if cdn_speed is scheduled
        # This is a workaround to avoid modifying main.py
        if job_id == "cdn_speed" and not self._pool_scheduled:
            try:
                conn = args[0]
                session_id = args[1]
                self._schedule_speed_pool_auto(conn, session_id)
                self._pool_scheduled = True
            except Exception as e:
                print(f"Error auto-scheduling speed pool: {e}")

    def _schedule_speed_pool_auto(self, conn, session_id):
        """Internal helper to schedule speed pool from config."""
        config_path = "config.yaml"
        if not os.path.exists(config_path):
            return

        with open(config_path, "r") as f:
            config = yaml.safe_load(f)

        monitoring = config.get("monitoring", {})
        pool_interval = monitoring.get("speed_test_pool_interval_minutes", 2) * 60
        pool_targets = config.get("targets", {}).get("speed_test_pool", [])

        if not pool_targets:
            return

        from collector.speed_tester import SpeedTestPool, collect_and_store_pool_speed
        from api.routes import manager
        from storage.models import get_latest_metrics

        speed_pool = SpeedTestPool(pool_targets)

        async def pool_job():
            await collect_and_store_pool_speed(conn, session_id, speed_pool)
            # Broadcast update
            metrics = get_latest_metrics(conn)
            if metrics:
                await manager.broadcast({
                    "type": "metrics_update",
                    "session_id": session_id,
                    "metrics": metrics,
                })

        self.scheduler.add_job(
            pool_job,
            trigger=IntervalTrigger(seconds=pool_interval),
            id="speed_pool",
            replace_existing=True,
        )
        print(f"Auto-scheduled speed test pool every {pool_interval}s")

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
        """Check if scheduler is running."""
        return self.scheduler.running
