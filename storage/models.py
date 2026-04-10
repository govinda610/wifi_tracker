"""Database schema definitions for WiFi Doctor."""

import sqlite3
import json
from typing import List, Dict, Any, Optional
from datetime import datetime, timezone


def get_db_path() -> str:
    """Get the path to the SQLite database file."""
    from pathlib import Path
    # Use project-relative path so it works regardless of cwd
    data_dir = Path(__file__).parent.parent / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    return str(data_dir / "wifi_monitor.db")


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
            status TEXT DEFAULT 'RUNNING',
            incident_count INTEGER DEFAULT 0,
            overall_grade TEXT,
            avg_download_mbps REAL,
            avg_upload_mbps REAL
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

    # Incidents table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS incidents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id INTEGER NOT NULL,
            timestamp TEXT NOT NULL,
            severity TEXT NOT NULL CHECK(severity IN ('CRITICAL', 'WARNING', 'INFO')),
            incident_type TEXT NOT NULL,
            description TEXT,
            target TEXT,
            metric_type TEXT,
            metric_value REAL,
            threshold_value REAL,
            duration_seconds REAL,
            resolved INTEGER DEFAULT 0,
            resolved_at TEXT,
            root_cause TEXT,
            FOREIGN KEY(session_id) REFERENCES sessions(id)
        )
    """)

    # Devices table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS devices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            mac_address TEXT UNIQUE NOT NULL,
            ip_address TEXT,
            hostname TEXT,
            vendor TEXT,
            first_seen TEXT NOT NULL,
            last_seen TEXT NOT NULL,
            is_active INTEGER DEFAULT 1,
            device_type TEXT,
            custom_name TEXT,
            notes TEXT
        )
    """)

    # Traffic samples table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS traffic_samples (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id INTEGER NOT NULL,
            timestamp TEXT NOT NULL,
            interface TEXT,
            bytes_sent INTEGER,
            bytes_recv INTEGER,
            packets_sent INTEGER,
            packets_recv INTEGER,
            bandwidth_up_mbps REAL,
            bandwidth_down_mbps REAL,
            top_connections TEXT,
            FOREIGN KEY(session_id) REFERENCES sessions(id)
        )
    """)

    # Reports table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id INTEGER NOT NULL,
            generated_at TEXT NOT NULL,
            file_path TEXT NOT NULL,
            report_type TEXT DEFAULT 'full',
            summary TEXT,
            overall_grade TEXT,
            FOREIGN KEY(session_id) REFERENCES sessions(id)
        )
    """)

    # Indexes for performance
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_metrics_session_time
        ON metrics(session_id, timestamp)
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_incidents_session ON incidents(session_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_incidents_timestamp ON incidents(timestamp)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_incidents_severity ON incidents(severity)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_devices_mac ON devices(mac_address)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_devices_active ON devices(is_active)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_traffic_timestamp ON traffic_samples(timestamp)")

    conn.commit()


def enable_wal_mode(conn: sqlite3.Connection) -> None:
    """Enable WAL mode for concurrent read/write access.

    Args:
        conn: SQLite connection object
    """
    cursor = conn.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    conn.commit()


_schema_initialized = False


def get_connection() -> sqlite3.Connection:
    """Get a database connection with WAL mode enabled.

    Returns:
        SQLite connection object
    """
    global _schema_initialized
    db_path = get_db_path()
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row  # Enable column access by name
    conn.execute("PRAGMA busy_timeout = 5000")  # Retry for up to 5s on SQLITE_BUSY
    enable_wal_mode(conn)
    if not _schema_initialized:
        create_schema(conn)
        _schema_initialized = True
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
    started_at = datetime.now(timezone.utc).isoformat()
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
    ended_at = datetime.now(timezone.utc).isoformat()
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
    timestamp = datetime.now(timezone.utc).isoformat()
    cursor.execute("""
        INSERT INTO metrics (session_id, timestamp, metric_type, target, value, unit)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (session_id, timestamp, metric_type, target, value, unit))
    conn.commit()


def get_session_metrics(
    conn: sqlite3.Connection,
    session_id: int,
    metric_type: Optional[str] = None,
    since: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Get metrics for a session.

    Args:
        conn: SQLite connection object
        session_id: Session ID
        metric_type: Optional filter by metric type
        since: Optional ISO-format timestamp to filter metrics from (inclusive)

    Returns:
        List of metric dicts
    """
    cursor = conn.cursor()
    conditions = ["session_id = ?"]
    params: list = [session_id]

    if metric_type:
        conditions.append("metric_type = ?")
        params.append(metric_type)
    if since:
        conditions.append("timestamp >= ?")
        params.append(since)

    where_clause = " AND ".join(conditions)
    cursor.execute(
        f"SELECT * FROM metrics WHERE {where_clause} ORDER BY timestamp ASC",
        params,
    )
    return [dict(row) for row in cursor.fetchall()]


def get_latest_metrics(
    conn: sqlite3.Connection,
    metric_type: Optional[str] = None,
    session_id: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """Get the most recent metric for each target.

    Args:
        conn: SQLite connection object
        metric_type: Optional filter by metric type
        session_id: Optional filter by session ID. When None, queries all sessions.

    Returns:
        List of most recent metric dicts
    """
    cursor = conn.cursor()
    if metric_type:
        if session_id is not None:
            cursor.execute("""
                SELECT m1.* FROM metrics m1
                INNER JOIN (
                    SELECT target, MAX(timestamp) as max_time
                    FROM metrics
                    WHERE metric_type = ? AND session_id = ?
                    GROUP BY target
                ) m2 ON m1.target = m2.target AND m1.timestamp = m2.max_time
                WHERE m1.metric_type = ? AND m1.session_id = ?
            """, (metric_type, session_id, metric_type, session_id))
        else:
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
        if session_id is not None:
            cursor.execute("""
                SELECT m1.* FROM metrics m1
                INNER JOIN (
                    SELECT metric_type, target, MAX(timestamp) as max_time
                    FROM metrics
                    WHERE session_id = ?
                    GROUP BY metric_type, target
                ) m2 ON m1.metric_type = m2.metric_type
                    AND m1.target = m2.target
                    AND m1.timestamp = m2.max_time
                WHERE m1.session_id = ?
            """, (session_id, session_id))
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


def store_incident(conn: sqlite3.Connection, session_id: int, incident: dict):
    """Store a detected incident in the database."""
    conn.execute("""
        INSERT INTO incidents (session_id, timestamp, severity, incident_type,
                              description, target, metric_type, metric_value,
                              threshold_value, duration_seconds)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        session_id,
        incident.get('timestamp', datetime.now(timezone.utc).isoformat()),
        incident['severity'],
        incident['type'],
        incident.get('description', ''),
        incident.get('target'),
        incident.get('metric_type'),
        incident.get('metric_value'),
        incident.get('threshold_value'),
        incident.get('duration_seconds'),
    ))
    conn.commit()


def get_incidents(conn: sqlite3.Connection, session_id: int, limit: int = 100) -> list:
    """Get incidents for a session."""
    cursor = conn.execute("""
        SELECT * FROM incidents WHERE session_id = ?
        ORDER BY timestamp DESC LIMIT ?
    """, (session_id, limit))
    return [dict(row) for row in cursor.fetchall()]


def store_device(conn: sqlite3.Connection, device: dict):
    """Insert or update a discovered device. Caller must commit."""
    conn.execute("""
        INSERT INTO devices (mac_address, ip_address, hostname, vendor, first_seen, last_seen, is_active)
        VALUES (?, ?, ?, ?, ?, ?, 1)
        ON CONFLICT(mac_address) DO UPDATE SET
            ip_address = excluded.ip_address,
            hostname = excluded.hostname,
            last_seen = excluded.last_seen,
            is_active = 1
    """, (
        device['mac_address'],
        device.get('ip_address'),
        device.get('hostname'),
        device.get('vendor'),
        device.get('first_seen', datetime.now(timezone.utc).isoformat()),
        device.get('last_seen', datetime.now(timezone.utc).isoformat()),
    ))


def store_traffic_sample(conn: sqlite3.Connection, session_id: int, sample: dict):
    """Store a traffic bandwidth sample. Caller must commit."""
    conn.execute("""
        INSERT INTO traffic_samples (session_id, timestamp, interface,
                                     bytes_sent, bytes_recv, packets_sent, packets_recv,
                                     bandwidth_up_mbps, bandwidth_down_mbps, top_connections)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        session_id,
        sample.get('timestamp', datetime.now(timezone.utc).isoformat()),
        sample.get('interface'),
        sample.get('bytes_sent'),
        sample.get('bytes_recv'),
        sample.get('packets_sent'),
        sample.get('packets_recv'),
        sample.get('bandwidth_up_mbps'),
        sample.get('bandwidth_down_mbps'),
        json.dumps(sample.get('top_connections', [])),
    ))
