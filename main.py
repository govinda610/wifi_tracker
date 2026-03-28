"""WiFi Doctor - Network monitoring application entry point."""

import asyncio
import yaml
import webbrowser
import os
from datetime import datetime
from pathlib import Path

from storage.models import get_connection, create_session, get_session
from collector.scheduler import PingScheduler
from collector.ping_monitor import collect_and_store_ping
from api.routes import app, manager, setup_static_files


def load_config(config_path: str = "config.yaml") -> dict:
    """Load configuration from YAML file.

    Args:
        config_path: Path to config file

    Returns:
        Configuration dict
    """
    if not os.path.exists(config_path):
        print(f"Warning: {config_path} not found, using defaults")
        return {
            "monitoring": {"ping_interval_seconds": 30},
            "targets": {
                "ping": [
                    {"name": "Google DNS", "host": "8.8.8.8"},
                    {"name": "Cloudflare", "host": "1.1.1.1"},
                ]
            },
            "server": {"host": "127.0.0.1", "port": 8080, "auto_open_browser": True},
        }

    with open(config_path, "r") as f:
        return yaml.safe_load(f)


async def broadcast_latest_metrics(conn, session_id: int) -> None:
    """Broadcast latest metrics to WebSocket clients."""
    from storage.models import get_latest_metrics

    metrics = get_latest_metrics(conn)
    if metrics:
        await manager.broadcast({
            "type": "metrics_update",
            "session_id": session_id,
            "metrics": metrics,
        })


async def run_incident_detection(conn, session_id: int) -> None:
    """Run incident detection on recent metrics and send alerts."""
    from storage.models import get_session_metrics
    from analysis.incident_detector import detect_incidents
    from alerts.notifier import AlertManager

    config = load_config()
    alert_config = config.get("alerts", {})
    alert_manager = AlertManager(alert_config)

    metrics = get_session_metrics(conn, session_id)
    incidents = detect_incidents(metrics, conn=conn, session_id=session_id)

    for incident in incidents:
        alert_manager.send_alert(incident)
        # Broadcast incident to dashboard
        await manager.broadcast({
            "type": "incident",
            "session_id": session_id,
            "incident": incident,
        })


async def scheduled_ping_with_broadcast(
    conn,
    session_id: int,
    targets: list,
) -> None:
    """Scheduled ping collection that also broadcasts to WebSocket."""
    await collect_and_store_ping(conn, session_id, targets)
    await broadcast_latest_metrics(conn, session_id)


async def scheduled_dns_collection(conn, session_id: int, dns_servers: list) -> None:
    """Scheduled DNS collection."""
    from collector.dns_monitor import collect_and_store_dns
    await collect_and_store_dns(conn, session_id, dns_servers)
    await broadcast_latest_metrics(conn, session_id)


async def scheduled_cdn_speed(conn, session_id: int, cdn_hosts: list, plan_mbps: float) -> None:
    """Scheduled CDN speed test."""
    from collector.speed_tester import collect_and_store_speed
    await collect_and_store_speed(conn, session_id, cdn_hosts, plan_mbps)
    await broadcast_latest_metrics(conn, session_id)


async def scheduled_bufferbloat(conn, session_id: int) -> None:
    """Scheduled bufferbloat test."""
    from collector.bufferbloat import collect_and_store_bufferbloat
    await collect_and_store_bufferbloat(conn, session_id)
    await broadcast_latest_metrics(conn, session_id)


async def scheduled_wifi_info(conn, session_id: int) -> None:
    """Scheduled WiFi info collection."""
    from collector.wifi_info import collect_and_store_wifi
    await collect_and_store_wifi(conn, session_id)
    await broadcast_latest_metrics(conn, session_id)


async def scheduled_traceroute(conn, session_id: int, target: str) -> None:
    """Scheduled traceroute."""
    from collector.traceroute import collect_and_store_traceroute
    await collect_and_store_traceroute(conn, session_id, target)
    await broadcast_latest_metrics(conn, session_id)


def check_and_migrate_schema(db_path: str):
    """Check if database needs schema updates and apply them."""
    import sqlite3
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    # Get existing tables
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
    existing_tables = {row[0] for row in cursor.fetchall()}

    # Migration 1: Add incidents table
    if 'incidents' not in existing_tables:
        cursor.execute("""
            CREATE TABLE incidents (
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
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_incidents_session ON incidents(session_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_incidents_timestamp ON incidents(timestamp)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_incidents_severity ON incidents(severity)")

    # Migration 2: Add devices table
    if 'devices' not in existing_tables:
        cursor.execute("""
            CREATE TABLE devices (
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
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_devices_mac ON devices(mac_address)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_devices_active ON devices(is_active)")

    # Migration 3: Add traffic_samples table
    if 'traffic_samples' not in existing_tables:
        cursor.execute("""
            CREATE TABLE traffic_samples (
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
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_traffic_timestamp ON traffic_samples(timestamp)")

    # Migration 4: Add reports table
    if 'reports' not in existing_tables:
        cursor.execute("""
            CREATE TABLE reports (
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

    # Migration 5: Add columns to sessions table if missing (only if table exists)
    if 'sessions' not in existing_tables:
        conn.commit()
        conn.close()
        return  # Fresh DB — create_schema() will handle all tables
    cursor.execute("PRAGMA table_info(sessions)")
    existing_columns = {row[1] for row in cursor.fetchall()}

    if 'incident_count' not in existing_columns:
        cursor.execute("ALTER TABLE sessions ADD COLUMN incident_count INTEGER DEFAULT 0")
    if 'overall_grade' not in existing_columns:
        cursor.execute("ALTER TABLE sessions ADD COLUMN overall_grade TEXT")
    if 'avg_download_mbps' not in existing_columns:
        cursor.execute("ALTER TABLE sessions ADD COLUMN avg_download_mbps REAL")
    if 'avg_upload_mbps' not in existing_columns:
        cursor.execute("ALTER TABLE sessions ADD COLUMN avg_upload_mbps REAL")

    conn.commit()
    conn.close()


async def main():
    """Main application entry point."""
    # Load configuration
    config = load_config()
    print("Configuration loaded from config.yaml")

    # Initialize database
    from storage.models import get_connection, get_db_path
    db_path = get_db_path()
    check_and_migrate_schema(db_path)
    conn = get_connection()
    print("Database initialized")

    # Setup static files
    setup_static_files(app)
    print("Web dashboard configured")

    # Create initial session
    session_name = datetime.now().strftime("%b %d · %I:%M %p")
    session_id = create_session(conn, session_name)
    print(f"Started session: {session_name} (ID: {session_id})")

    # Store config and session in app state for API access
    app.state.db_conn = conn
    app.state.session_id = session_id
    app.state.config = config

    # Setup scheduler
    scheduler = PingScheduler()
    monitoring = config.get("monitoring", {})
    targets = config.get("targets", {})
    plan_mbps = config.get("plan", {}).get("download_mbps", 100.0)

    # Ping collection (every 30s by default)
    ping_interval = monitoring.get("ping_interval_seconds", 30)
    ping_targets = targets.get("ping", [])
    scheduler.schedule_job(
        "ping_collection", ping_interval,
        scheduled_ping_with_broadcast, conn, session_id, ping_targets,
    )
    print(f"Scheduled ping collection every {ping_interval}s")

    # DNS monitoring (every 5 min by default)
    dns_interval = monitoring.get("dns_check_interval_minutes", 5) * 60
    dns_servers = targets.get("dns_servers", [])
    if dns_servers:
        scheduler.schedule_job(
            "dns_collection", dns_interval,
            scheduled_dns_collection, conn, session_id, dns_servers,
        )
        print(f"Scheduled DNS monitoring every {dns_interval}s")

    # CDN speed test (every 5 min by default)
    cdn_interval = monitoring.get("cdn_speed_test_interval_minutes", 5) * 60
    cdn_hosts = targets.get("cdn_speed_hosts", [])
    if cdn_hosts:
        scheduler.schedule_job(
            "cdn_speed", cdn_interval,
            scheduled_cdn_speed, conn, session_id, cdn_hosts, plan_mbps,
        )
        print(f"Scheduled CDN speed test every {cdn_interval}s")

    # Bufferbloat (every 30 min by default)
    bloat_interval = monitoring.get("bufferbloat_interval_minutes", 30) * 60
    scheduler.schedule_job(
        "bufferbloat", bloat_interval,
        scheduled_bufferbloat, conn, session_id,
    )
    print(f"Scheduled bufferbloat test every {bloat_interval}s")

    # WiFi info (every 1 min by default)
    wifi_interval = monitoring.get("wifi_scan_interval_minutes", 1) * 60
    scheduler.schedule_job(
        "wifi_info", wifi_interval,
        scheduled_wifi_info, conn, session_id,
    )
    print(f"Scheduled WiFi info every {wifi_interval}s")

    # Traceroute (every 15 min) by default
    trace_interval = monitoring.get("traceroute_interval_minutes", 15) * 60
    trace_target = targets.get("traceroute_target", "8.8.8.8")
    scheduler.schedule_job(
        "traceroute", trace_interval,
        scheduled_traceroute, conn, session_id, trace_target,
    )
    print(f"Scheduled traceroute every {trace_interval}s")

    # Device scan (every 5 min)
    from collector.device_scanner import collect_and_store_devices
    device_scan_interval = monitoring.get("device_scan_interval_minutes", 5) * 60
    scheduler.schedule_job(
        "device_scan",
        device_scan_interval,
        collect_and_store_devices,
        conn, session_id
    )
    # Run once at startup so dashboard isn't empty initially
    asyncio.create_task(collect_and_store_devices(conn, session_id))
    print(f"Scheduled device scan every {device_scan_interval}s and triggered initial scan")

    # Traffic sample (every 30 seconds)
    from collector.traffic_monitor import TrafficMonitor, collect_and_store_traffic
    traffic_monitor = TrafficMonitor()
    scheduler.schedule_job(
        "traffic_sample",
        30,
        collect_and_store_traffic,
        conn, session_id, traffic_monitor
    )
    print("Scheduled traffic monitoring every 30s")

    # Incident detection (every 60s)

    scheduler.schedule_job(
        "incident_detection", 60,
        run_incident_detection, conn, session_id,
    )
    print("Scheduled incident detection every 60s")

    scheduler.start()
    print(f"\nAll {len(scheduler.list_jobs())} collection jobs scheduled")

    # Get server config
    server_config = config.get("server", {})
    server_host = server_config.get("host", "127.0.0.1")
    server_port = server_config.get("port", 8080)
    auto_open = server_config.get("auto_open_browser", True)

    # Build URL
    base_url = f"http://{server_host}:{server_port}"

    print("\n" + "="*50)
    print("WiFi Doctor is running!")
    print("="*50)
    print(f"Dashboard: {base_url}")
    print(f"API docs:  {base_url}/docs")
    print("="*50 + "\n")

    # Open browser if configured
    if auto_open and server_host != "0.0.0.0":
        print("Opening browser...")
        webbrowser.open(base_url)

    # Run server (this blocks)
    import uvicorn
    uvicorn_config = uvicorn.Config(app, host=server_host, port=server_port, log_level="info")
    server = uvicorn.Server(uvicorn_config)

    try:
        await server.serve()
    finally:
        # Cleanup
        scheduler.stop()
        conn.close()
        print("WiFi Doctor stopped cleanly")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n\nShutting down WiFi Doctor...")
    except Exception as e:
        print(f"\n\nError: {e}")
        raise
