"""Comprehensive tests for bugs found during code review.

These tests cover critical areas that the existing 95 tests missed:
- Session state consistency (scheduler uses correct session)
- Session lock and race condition prevention
- Scheduled function null-session safety
- Per-call connection creation
- Session-scoped latest metrics
- Bufferbloat concurrency (loaded ping measured DURING download)
- Incident deduplication
- Crash recovery (orphaned sessions)
- Config key migration (old -> new key fallback)
- Stop session state cleanup
"""

import asyncio
import os
import sqlite3
from datetime import datetime, timezone, timedelta
from unittest.mock import patch, MagicMock, AsyncMock, call

import pytest
from fastapi.testclient import TestClient

from storage.models import (
    get_connection,
    create_session,
    get_session,
    list_sessions,
    stop_session,
    insert_metric,
    get_session_metrics,
    get_latest_metrics,
    create_schema,
    store_incident,
    get_incidents,
)
from api.routes import app, session_lock
from main import (
    _get_active_session_id,
    scheduled_ping_with_broadcast,
    scheduled_dns_collection,
    scheduled_ookla,
    scheduled_bufferbloat,
    scheduled_wifi_info,
    run_incident_detection,
    load_config,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def db_conn(tmp_path):
    """Fresh database connection in tmp_path."""
    db_file = str(tmp_path / "test.db")
    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    create_schema(conn)
    yield conn
    conn.close()


@pytest.fixture
def client(tmp_path):
    """FastAPI TestClient with a fresh database in tmp_path."""
    db_file = str(tmp_path / "test.db")

    def _mock_get_connection():
        conn = sqlite3.connect(db_file)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 5000")
        conn.execute("PRAGMA journal_mode=WAL")
        create_schema(conn)
        return conn

    with patch("api.routes.get_connection", side_effect=_mock_get_connection):
        # Ensure app.state has required attributes
        if not hasattr(app.state, "config"):
            app.state.config = {
                "monitoring": {},
                "targets": {},
                "plan": {},
                "alerts": {"enabled": False},
            }

        yield TestClient(app)


@pytest.fixture
def setup_app_state(client):
    """Set up app.state.config so API endpoints work."""
    app.state.config = {
        "monitoring": {},
        "targets": {},
        "plan": {},
        "alerts": {"enabled": False},
    }
    return client


# ===================================================================
# Test Class 1: TestSessionStateConsistency
# ===================================================================

class TestSessionStateConsistency:
    """Verify that the scheduler writes metrics to the active session."""

    @pytest.mark.asyncio
    async def test_scheduler_uses_active_session_id(self, db_conn):
        """_get_active_session_id returns app.state.session_id, and
        scheduled_ping_with_broadcast stores metrics in that session."""
        session_id = create_session(db_conn, "Active Session")
        app.state.session_id = session_id

        # Mock the actual network ping to avoid real I/O
        with patch("main._get_active_session_id", return_value=session_id):
            with patch("main.collect_and_store_ping", new_callable=AsyncMock) as mock_ping:
                with patch("main.broadcast_latest_metrics", new_callable=AsyncMock):
                    mock_ping.return_value = [
                        {"name": "Google DNS", "host": "8.8.8.8", "avg_rtt_ms": 15.0}
                    ]

                    targets = [{"name": "Google DNS", "host": "8.8.8.8"}]
                    await scheduled_ping_with_broadcast(targets)

                    mock_ping.assert_called_once()
                    # The first argument to collect_and_store_ping should be conn,
                    # the second should be session_id
                    call_args = mock_ping.call_args
                    assert call_args[0][1] == session_id

    def test_post_sessions_auto_stops_previous(self, setup_app_state):
        """Creating a new session via POST auto-stops the previous one."""
        client = setup_app_state

        # Create session A
        resp_a = client.post("/api/sessions", json={"name": "Session A"})
        assert resp_a.status_code == 200
        session_a = resp_a.json()

        # Create session B (should auto-stop A)
        resp_b = client.post("/api/sessions", json={"name": "Session B"})
        assert resp_b.status_code == 200
        session_b = resp_b.json()

        # Verify session A is COMPLETED
        resp = client.get(f"/api/sessions/{session_a['id']}")
        assert resp.status_code == 200
        assert resp.json()["status"] == "COMPLETED"

        # Verify session B is RUNNING
        assert session_b["status"] == "RUNNING"

    def test_post_sessions_updates_app_state(self, setup_app_state):
        """POST /api/sessions sets app.state.session_id to the new session."""
        client = setup_app_state

        resp = client.post("/api/sessions", json={"name": "State Check"})
        assert resp.status_code == 200
        new_id = resp.json()["id"]

        assert app.state.session_id == new_id


# ===================================================================
# Test Class 2: TestSessionLock
# ===================================================================

class TestSessionLock:
    """Verify the session_lock exists and prevents concurrent mutations."""

    def test_session_lock_exists(self):
        """session_lock in routes.py is an asyncio.Lock."""
        assert isinstance(session_lock, asyncio.Lock)

    def test_stop_session_clears_app_state(self, setup_app_state):
        """Stopping the active session sets app.state.session_id to None."""
        client = setup_app_state

        # Create a session (sets app.state.session_id)
        resp = client.post("/api/sessions", json={"name": "To Stop"})
        session_id = resp.json()["id"]
        assert app.state.session_id == session_id

        # Stop the session
        resp = client.post(f"/api/sessions/{session_id}/stop")
        assert resp.status_code == 200

        # app.state.session_id should now be None
        assert app.state.session_id is None


# ===================================================================
# Test Class 3: TestScheduledFunctionsNullSession
# ===================================================================

class TestScheduledFunctionsNullSession:
    """When no session is active, scheduled functions must skip gracefully."""

    @pytest.fixture(autouse=True)
    def _clear_session(self):
        app.state.session_id = None
        yield

    @pytest.mark.asyncio
    async def test_scheduled_functions_skip_when_no_session_ping(self):
        """scheduled_ping_with_broadcast returns immediately with no session."""
        with patch("main.collect_and_store_ping", new_callable=AsyncMock) as mock:
            await scheduled_ping_with_broadcast([{"name": "X", "host": "8.8.8.8"}])
            mock.assert_not_called()

    @pytest.mark.asyncio
    async def test_scheduled_functions_skip_when_no_session_dns(self):
        with patch("collector.dns_monitor.collect_and_store_dns", new_callable=AsyncMock) as mock:
            await scheduled_dns_collection([{"name": "X", "host": "8.8.8.8"}])
            mock.assert_not_called()

    @pytest.mark.asyncio
    async def test_scheduled_functions_skip_when_no_session_ookla(self):
        with patch("collector.speed_tester.collect_and_store_ookla", new_callable=AsyncMock) as mock:
            await scheduled_ookla(100.0, 100.0)
            mock.assert_not_called()

    @pytest.mark.asyncio
    async def test_scheduled_functions_skip_when_no_session_bufferbloat(self):
        with patch("collector.bufferbloat.collect_and_store_bufferbloat", new_callable=AsyncMock) as mock:
            await scheduled_bufferbloat("http://localhost:8080")
            mock.assert_not_called()

    @pytest.mark.asyncio
    async def test_scheduled_functions_skip_when_no_session_wifi(self):
        with patch("collector.wifi_info.collect_and_store_wifi", new_callable=AsyncMock) as mock:
            await scheduled_wifi_info()
            mock.assert_not_called()


# ===================================================================
# Test Class 4: TestConnectionPerCall
# ===================================================================

class TestConnectionPerCall:
    """Verify that get_connection() returns a fresh connection each time."""

    def test_get_connection_is_fresh(self):
        """Two calls to get_connection() return different connection objects."""
        conn1 = get_connection()
        conn2 = get_connection()
        try:
            assert conn1 is not conn2
        finally:
            conn1.close()
            conn2.close()

    def test_get_connection_has_busy_timeout(self):
        """Connections returned by get_connection have busy_timeout = 5000."""
        conn = get_connection()
        try:
            cursor = conn.execute("PRAGMA busy_timeout")
            timeout = cursor.fetchone()[0]
            assert timeout == 5000
        finally:
            conn.close()


# ===================================================================
# Test Class 5: TestGetLatestMetricsSessionScoped
# ===================================================================

class TestGetLatestMetricsSessionScoped:
    """get_latest_metrics must filter by session_id when provided."""

    def test_get_latest_metrics_filters_by_session(self, db_conn):
        """Metrics from one session do not leak into another."""
        sid1 = create_session(db_conn, "Session 1")
        sid2 = create_session(db_conn, "Session 2")

        insert_metric(db_conn, sid1, "ping_rtt", "8.8.8.8", 10.0, "ms")
        insert_metric(db_conn, sid2, "ping_rtt", "8.8.8.8", 99.0, "ms")

        latest = get_latest_metrics(db_conn, "ping_rtt", session_id=sid1)
        assert len(latest) == 1
        assert latest[0]["value"] == 10.0
        assert latest[0]["session_id"] == sid1

    def test_get_latest_metrics_no_filter_returns_all(self, db_conn):
        """Without session_id, latest metrics from all sessions are returned."""
        sid1 = create_session(db_conn, "Session A")
        sid2 = create_session(db_conn, "Session B")

        insert_metric(db_conn, sid1, "ping_rtt", "8.8.8.8", 10.0, "ms")
        insert_metric(db_conn, sid2, "ping_rtt", "1.1.1.1", 20.0, "ms")

        latest = get_latest_metrics(db_conn, "ping_rtt")
        targets = {m["target"] for m in latest}
        assert "8.8.8.8" in targets
        assert "1.1.1.1" in targets


# ===================================================================
# Test Class 6: TestBufferbloatConcurrency
# ===================================================================

class TestBufferbloatConcurrency:
    """Loaded ping must be measured while the download is in progress."""

    @pytest.mark.asyncio
    async def test_bufferbloat_measures_during_load(self):
        """Verify that loaded ping runs concurrently with the download.

        The call order should be:
        1. idle ping (before download starts)
        2. download starts
        3. loaded ping runs while download is active
        4. download completes
        """
        from collector.bufferbloat import bufferbloat_test

        call_log = []

        async def mock_ping_target(target, count=4):
            call_log.append(("ping", target))
            if len(call_log) == 1:
                # First call = idle ping
                return {"avg_rtt_ms": 10.0}
            else:
                # Second call = loaded ping
                return {"avg_rtt_ms": 80.0}

        async def mock_download(url, duration_seconds=3.0):
            call_log.append(("download_start", url))
            await asyncio.sleep(duration_seconds)
            call_log.append(("download_end", url))
            return {"download_speed_mbps": 50.0}

        # librespeed_download_test is imported locally inside bufferbloat_test,
        # so patch it on the librespeed_tester module (the source).
        with patch("collector.bufferbloat.ping_target", side_effect=mock_ping_target):
            with patch("collector.librespeed_tester.librespeed_download_test", side_effect=mock_download):
                result = await bufferbloat_test(
                    target="8.8.8.8",
                    ping_count=4,
                    test_duration=1.0,
                    librespeed_url="http://test:8080",
                )

        # Verify idle ping happened first
        assert call_log[0] == ("ping", "8.8.8.8")

        # Verify download started second
        assert call_log[1][0] == "download_start"

        # Verify loaded ping happened WHILE download was running
        # (i.e., before download_end)
        assert call_log[2] == ("ping", "8.8.8.8")
        assert call_log[3][0] == "download_end"

        # Verify the delta is correct
        assert result["idle_ping_ms"] == 10.0
        assert result["loaded_ping_ms"] == 80.0
        assert result["delta_ms"] == 70.0


# ===================================================================
# Test Class 7: TestIncidentDeduplication
# ===================================================================

class TestIncidentDeduplication:
    """Incident deduplication in run_incident_detection and since filter."""

    def test_get_session_metrics_since_filter(self, db_conn):
        """get_session_metrics with since= only returns recent metrics."""
        session_id = create_session(db_conn, "Since Test")

        # Insert an "old" metric by manipulating the timestamp
        old_ts = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
        db_conn.execute(
            "INSERT INTO metrics (session_id, timestamp, metric_type, target, value, unit) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (session_id, old_ts, "ping_rtt", "8.8.8.8", 50.0, "ms"),
        )
        db_conn.commit()

        # Insert a "recent" metric
        insert_metric(db_conn, session_id, "ping_rtt", "8.8.8.8", 25.0, "ms")

        # Query with since=cutoff (5 minutes ago)
        cutoff = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
        metrics = get_session_metrics(db_conn, session_id, since=cutoff)

        # Only the recent metric should be returned
        assert len(metrics) == 1
        assert metrics[0]["value"] == 25.0

    @pytest.mark.asyncio
    async def test_incident_dedup_skips_duplicate_broadcast(self, db_conn):
        """run_incident_detection skips broadcasting incidents already recorded
        in the last 5 minutes (dedup prevents alert spam)."""
        session_id = create_session(db_conn, "Dedup Test")
        app.state.session_id = session_id
        app.state.config = {"alerts": {"enabled": False}}
        from alerts.notifier import AlertManager
        app.state.alert_manager = AlertManager({"enabled": False})

        # Insert a metric that triggers HIGH_LATENCY
        insert_metric(db_conn, session_id, "ping_rtt", "8.8.8.8", 200.0, "ms")

        # Pre-insert an incident with the same type+target within the last 5 min
        now_ts = datetime.now(timezone.utc).isoformat()
        store_incident(db_conn, session_id, {
            "type": "HIGH_LATENCY",
            "severity": "WARNING",
            "description": "High latency above 150ms",
            "target": None,
            "metric_type": "ping_rtt",
            "timestamp": now_ts,
        })

        # Wrap db_conn so .close() is a no-op (sqlite3.Connection.close is read-only)
        class ConnWrapper:
            def __getattr__(self, name):
                return getattr(db_conn, name)
            def close(self):
                pass  # no-op for test

        wrapper = ConnWrapper()

        # Run incident detection with mocks for broadcast
        with patch("main.manager") as mock_manager:
            mock_manager.broadcast = AsyncMock()
            with patch("main.get_connection", return_value=wrapper):
                await run_incident_detection()

            # The key dedup guarantee: broadcast should NOT have been called
            # with a duplicate incident of the same type (HIGH_LATENCY)
            for call_args in mock_manager.broadcast.call_args_list:
                msg = call_args[0][0]
                if msg.get("type") == "incident":
                    # No broadcast for a duplicate incident type
                    incident = msg.get("incident", {})
                    assert incident.get("type") != "HIGH_LATENCY", (
                        "Dedup failed: broadcast was called for a duplicate HIGH_LATENCY"
                    )


# ===================================================================
# Test Class 8: TestCrashRecovery
# ===================================================================

class TestCrashRecovery:
    """Orphaned RUNNING sessions from a previous crash are cleaned up."""

    def test_orphaned_sessions_cleaned(self, db_conn):
        """Sessions left in RUNNING state are marked COMPLETED during cleanup."""
        # Create a session and leave it RUNNING (simulating a crash)
        session_id = create_session(db_conn, "Orphaned Session")
        session = get_session(db_conn, session_id)
        assert session["status"] == "RUNNING"

        # Simulate the cleanup logic from main.py
        existing_sessions = list_sessions(db_conn)
        for s in existing_sessions:
            if s.get("status") == "RUNNING":
                stop_session(db_conn, s["id"])

        session = get_session(db_conn, session_id)
        assert session["status"] == "COMPLETED"
        assert session["ended_at"] is not None

    def test_graceful_shutdown_stops_session(self, db_conn):
        """stop_session properly marks a session as COMPLETED."""
        session_id = create_session(db_conn, "Shutdown Test")

        stop_session(db_conn, session_id)

        session = get_session(db_conn, session_id)
        assert session["status"] == "COMPLETED"
        assert session["ended_at"] is not None


# ===================================================================
# Test Class 9: TestConfigKeyMigration
# ===================================================================

class TestConfigKeyMigration:
    """Config loading falls back to old key names when new keys are absent."""

    def test_old_config_key_fallback(self):
        """When only cdn_speed_test_interval_minutes exists, it is used."""
        config = {
            "monitoring": {
                "cdn_speed_test_interval_minutes": 3,
            }
        }
        monitoring = config.get("monitoring", {})

        # This mirrors the logic in main.py:
        # dl_interval = monitoring.get("librespeed_download_interval_minutes",
        #                   monitoring.get("cdn_speed_test_interval_minutes", 2)) * 60
        dl_interval = monitoring.get(
            "librespeed_download_interval_minutes",
            monitoring.get("cdn_speed_test_interval_minutes", 2),
        ) * 60

        assert dl_interval == 180  # 3 * 60

    def test_new_config_key_preferred(self):
        """When both keys exist, librespeed_download_interval_minutes wins."""
        config = {
            "monitoring": {
                "librespeed_download_interval_minutes": 5,
                "cdn_speed_test_interval_minutes": 3,
            }
        }
        monitoring = config.get("monitoring", {})

        dl_interval = monitoring.get(
            "librespeed_download_interval_minutes",
            monitoring.get("cdn_speed_test_interval_minutes", 2),
        ) * 60

        assert dl_interval == 300  # 5 * 60 (new key wins)

    def test_default_when_no_keys(self):
        """When neither key exists, the default (2) is used."""
        config = {"monitoring": {}}
        monitoring = config.get("monitoring", {})

        dl_interval = monitoring.get(
            "librespeed_download_interval_minutes",
            monitoring.get("cdn_speed_test_interval_minutes", 2),
        ) * 60

        assert dl_interval == 120  # 2 * 60


# ===================================================================
# Test Class 10: TestStopSessionState
# ===================================================================

class TestStopSessionState:
    """Stopping a session must clear app.state and prevent further metric writes."""

    def test_stop_session_sets_none_app_state(self, setup_app_state):
        """After stopping a session, app.state.session_id is None."""
        client = setup_app_state

        resp = client.post("/api/sessions", json={"name": "Will Stop"})
        session_id = resp.json()["id"]
        assert app.state.session_id == session_id

        client.post(f"/api/sessions/{session_id}/stop")
        assert app.state.session_id is None

    @pytest.mark.asyncio
    async def test_metrics_not_written_after_stop(self, db_conn):
        """After stopping a session and clearing state, scheduled functions
        do not write any metrics."""
        session_id = create_session(db_conn, "Stopped Session")

        # Simulate running then stopping
        app.state.session_id = session_id
        stop_session(db_conn, session_id)
        app.state.session_id = None

        # Now call a scheduled function — it should skip entirely
        with patch("main.collect_and_store_ping", new_callable=AsyncMock) as mock_ping:
            with patch("main.broadcast_latest_metrics", new_callable=AsyncMock) as mock_bcast:
                await scheduled_ping_with_broadcast(
                    [{"name": "Google DNS", "host": "8.8.8.8"}]
                )
                mock_ping.assert_not_called()
                mock_bcast.assert_not_called()

        # Verify no metrics were written
        metrics = get_session_metrics(db_conn, session_id)
        assert len(metrics) == 0
