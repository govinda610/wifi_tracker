"""Database schema definitions for WiFi Doctor."""

import sqlite3
from typing import List, Dict, Any, Optional
from datetime import datetime


def get_db_path() -> str:
    """Get the path to the SQLite database file."""
    import os
    # Ensure data directory exists
    data_dir = os.path.join(os.getcwd(), "data")
    os.makedirs(data_dir, exist_ok=True)
    return os.path.join(data_dir, "wifi_monitor.db")


def create_schema(conn: sqlite3.Connection) -> None:
    """Create all database tables if they don't exist.

    Args:
        conn: SQLite connection object
    """
    cursor = conn.cursor()

    # Sessions table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            started_at DATETIME NOT NULL,
            ended_at DATETIME,
            status TEXT DEFAULT 'RUNNING'
        )
    """)

    # Metrics table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS metrics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id INTEGER NOT NULL REFERENCES sessions(id),
            timestamp DATETIME NOT NULL,
            metric_type TEXT NOT NULL,
            target TEXT NOT NULL,
            value REAL NOT NULL,
            unit TEXT
        )
    """)

    # Index for performance
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_metrics_session_time
        ON metrics(session_id, timestamp)
    """)

    conn.commit()


def enable_wal_mode(conn: sqlite3.Connection) -> None:
    """Enable WAL mode for concurrent read/write access.

    Args:
        conn: SQLite connection object
    """
    cursor = conn.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    conn.commit()


def get_connection() -> sqlite3.Connection:
    """Get a database connection with WAL mode enabled.

    Returns:
        SQLite connection object
    """
    db_path = get_db_path()
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row  # Enable column access by name
    enable_wal_mode(conn)
    create_schema(conn)
    return conn


def create_session(conn: sqlite3.Connection, name: str) -> int:
    """Create a new monitoring session.

    Args:
        conn: SQLite connection object
        name: Human-readable session name

    Returns:
        ID of the created session
    """
    cursor = conn.cursor()
    started_at = datetime.utcnow().isoformat()
    cursor.execute("""
        INSERT INTO sessions (name, started_at, status)
        VALUES (?, ?, 'RUNNING')
    """, (name, started_at))
    conn.commit()
    return cursor.lastrowid


def get_session(conn: sqlite3.Connection, session_id: int) -> Optional[Dict[str, Any]]:
    """Get a session by ID.

    Args:
        conn: SQLite connection object
        session_id: Session ID to retrieve

    Returns:
        Session dict or None if not found
    """
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM sessions WHERE id = ?", (session_id,))
    row = cursor.fetchone()
    if row:
        return dict(row)
    return None


def list_sessions(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    """List all sessions, most recent first.

    Args:
        conn: SQLite connection object

    Returns:
        List of session dicts
    """
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM sessions ORDER BY started_at DESC")
    return [dict(row) for row in cursor.fetchall()]


def stop_session(conn: sqlite3.Connection, session_id: int) -> None:
    """Stop a running session.

    Args:
        conn: SQLite connection object
        session_id: Session ID to stop
    """
    cursor = conn.cursor()
    ended_at = datetime.utcnow().isoformat()
    cursor.execute("""
        UPDATE sessions
        SET status = 'COMPLETED', ended_at = ?
        WHERE id = ? AND status = 'RUNNING'
    """, (ended_at, session_id))
    conn.commit()


def insert_metric(
    conn: sqlite3.Connection,
    session_id: int,
    metric_type: str,
    target: str,
    value: float,
    unit: str,
) -> None:
    """Insert a metric reading.

    Args:
        conn: SQLite connection object
        session_id: Session ID
        metric_type: Type of metric (e.g., 'ping_rtt', 'packet_loss')
        target: Target host (e.g., '8.8.8.8')
        value: Metric value
        unit: Unit of measurement (e.g., 'ms', '%')
    """
    cursor = conn.cursor()
    timestamp = datetime.utcnow().isoformat()
    cursor.execute("""
        INSERT INTO metrics (session_id, timestamp, metric_type, target, value, unit)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (session_id, timestamp, metric_type, target, value, unit))
    conn.commit()


def get_session_metrics(
    conn: sqlite3.Connection,
    session_id: int,
    metric_type: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Get metrics for a session.

    Args:
        conn: SQLite connection object
        session_id: Session ID
        metric_type: Optional filter by metric type

    Returns:
        List of metric dicts
    """
    cursor = conn.cursor()
    if metric_type:
        cursor.execute("""
            SELECT * FROM metrics
            WHERE session_id = ? AND metric_type = ?
            ORDER BY timestamp ASC
        """, (session_id, metric_type))
    else:
        cursor.execute("""
            SELECT * FROM metrics
            WHERE session_id = ?
            ORDER BY timestamp ASC
        """, (session_id,))
    return [dict(row) for row in cursor.fetchall()]


def get_latest_metrics(
    conn: sqlite3.Connection,
    metric_type: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Get the most recent metric for each target.

    Args:
        conn: SQLite connection object
        metric_type: Optional filter by metric type

    Returns:
        List of most recent metric dicts
    """
    cursor = conn.cursor()
    if metric_type:
        cursor.execute("""
            SELECT m1.* FROM metrics m1
            INNER JOIN (
                SELECT target, MAX(timestamp) as max_time
                FROM metrics
                WHERE metric_type = ?
                GROUP BY target
            ) m2 ON m1.target = m2.target AND m1.timestamp = m2.max_time
            WHERE m1.metric_type = ?
        """, (metric_type, metric_type))
    else:
        cursor.execute("""
            SELECT m1.* FROM metrics m1
            INNER JOIN (
                SELECT metric_type, target, MAX(timestamp) as max_time
                FROM metrics
                GROUP BY metric_type, target
            ) m2 ON m1.metric_type = m2.metric_type
                AND m1.target = m2.target
                AND m1.timestamp = m2.max_time
        """)
    return [dict(row) for row in cursor.fetchall()]
