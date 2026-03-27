"""Tests for database layer."""

import pytest
import sqlite3
import os
from storage.models import (
    get_connection, get_db_path, create_schema, enable_wal_mode,
    create_session, get_session, list_sessions, stop_session
)


@pytest.fixture
def temp_db(tmp_path):
    """Fixture for temporary database."""
    original_path = os.getcwd()
    os.chdir(tmp_path)

    conn = get_connection()
    yield conn

    conn.close()
    os.chdir(original_path)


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
