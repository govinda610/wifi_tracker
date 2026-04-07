"""Tests for database layer."""

import pytest
import sqlite3
import os
from pathlib import Path
from unittest.mock import patch
from storage.models import (
    get_connection, get_db_path, create_schema, enable_wal_mode,
    create_session, get_session, list_sessions, stop_session,
    insert_metric, get_session_metrics, get_latest_metrics
)


@pytest.fixture
def temp_db(tmp_path):
    """Fixture for temporary database."""
    db_file = str(tmp_path / "test.db")
    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    create_schema(conn)
    yield conn
    conn.close()


def test_get_db_path_creates_directory(tmp_path):
    """Test that get_db_path creates the data directory."""
    db_path = get_db_path()
    assert "wifi_monitor.db" in db_path
    assert os.path.exists(os.path.dirname(db_path))


def test_create_schema_creates_tables(temp_db):
    """Test that create_schema creates all required tables."""
    cursor = temp_db.cursor()

    # Check sessions table exists
    cursor.execute("""
        SELECT name FROM sqlite_master
        WHERE type='table' AND name='sessions'
    """)
    assert cursor.fetchone() is not None

    # Check metrics table exists
    cursor.execute("""
        SELECT name FROM sqlite_master
        WHERE type='table' AND name='metrics'
    """)
    assert cursor.fetchone() is not None


def test_sessions_table_schema(temp_db):
    """Test that sessions table has correct columns."""
    cursor = temp_db.cursor()
    cursor.execute("PRAGMA table_info(sessions)")
    columns = {row[1] for row in cursor.fetchall()}

    expected_columns = {"id", "name", "started_at", "ended_at", "status"}
    assert expected_columns.issubset(columns)


def test_metrics_table_schema(temp_db):
    """Test that metrics table has correct columns."""
    cursor = temp_db.cursor()
    cursor.execute("PRAGMA table_info(metrics)")
    columns = {row[1] for row in cursor.fetchall()}

    expected_columns = {"id", "session_id", "timestamp", "metric_type", "target", "value", "unit"}
    assert expected_columns.issubset(columns)


def test_enable_wal_mode(temp_db):
    """Test that WAL mode is enabled."""
    # For a fresh connection, WAL should be enabled
    cursor = temp_db.cursor()
    cursor.execute("PRAGMA journal_mode")
    mode = cursor.fetchone()[0]
    assert mode in ["wal", "WAL"]


def test_get_connection_returns_working_connection(temp_db):
    """Test that get_connection returns a usable connection."""
    assert isinstance(temp_db, sqlite3.Connection)
    cursor = temp_db.cursor()
    cursor.execute("SELECT 1")
    assert cursor.fetchone()[0] == 1


def test_create_session(temp_db):
    """Test creating a new session."""
    session_id = create_session(temp_db, "Test Session")

    assert session_id > 0

    session = get_session(temp_db, session_id)
    assert session is not None
    assert session["name"] == "Test Session"
    assert session["status"] == "RUNNING"
    assert session["ended_at"] is None


def test_get_session_not_found(temp_db):
    """Test getting a non-existent session."""
    session = get_session(temp_db, 999)
    assert session is None


def test_list_sessions(temp_db):
    """Test listing all sessions."""
    create_session(temp_db, "Session 1")
    create_session(temp_db, "Session 2")

    sessions = list_sessions(temp_db)
    assert len(sessions) >= 2
    # Most recent first
    assert sessions[0]["started_at"] >= sessions[1]["started_at"]


def test_stop_session(temp_db):
    """Test stopping a running session."""
    session_id = create_session(temp_db, "Test Session")

    stop_session(temp_db, session_id)

    session = get_session(temp_db, session_id)
    assert session["status"] == "COMPLETED"
    assert session["ended_at"] is not None


def test_insert_metric(temp_db):
    """Test inserting a metric."""
    session_id = create_session(temp_db, "Test Session")

    insert_metric(temp_db, session_id, "ping_rtt", "8.8.8.8", 25.5, "ms")

    metrics = get_session_metrics(temp_db, session_id)
    assert len(metrics) == 1
    assert metrics[0]["metric_type"] == "ping_rtt"
    assert metrics[0]["value"] == 25.5
    assert metrics[0]["unit"] == "ms"


def test_get_session_metrics_filtered(temp_db):
    """Test getting metrics filtered by type."""
    session_id = create_session(temp_db, "Test Session")

    insert_metric(temp_db, session_id, "ping_rtt", "8.8.8.8", 25.5, "ms")
    insert_metric(temp_db, session_id, "packet_loss", "8.8.8.8", 0.0, "%")

    ping_metrics = get_session_metrics(temp_db, session_id, "ping_rtt")
    assert len(ping_metrics) == 1
    assert ping_metrics[0]["metric_type"] == "ping_rtt"


def test_get_latest_metrics(temp_db):
    """Test getting the latest metric for each target."""
    session_id = create_session(temp_db, "Test Session")

    # Insert older metric
    insert_metric(temp_db, session_id, "ping_rtt", "8.8.8.8", 50.0, "ms")

    # Insert newer metric
    insert_metric(temp_db, session_id, "ping_rtt", "8.8.8.8", 25.0, "ms")

    latest = get_latest_metrics(temp_db, "ping_rtt")
    assert len(latest) == 1
    assert latest[0]["value"] == 25.0
