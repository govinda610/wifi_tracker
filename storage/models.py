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
