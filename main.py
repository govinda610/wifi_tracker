"""WiFi Doctor - Network monitoring application entry point."""

import asyncio
import yaml
import webbrowser
import os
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


async def scheduled_ping_with_broadcast(
    conn,
    session_id: int,
    targets: list,
) -> None:
    """Scheduled ping collection that also broadcasts to WebSocket."""
    await collect_and_store_ping(conn, session_id, targets)
    await broadcast_latest_metrics(conn, session_id)


async def main():
    """Main application entry point."""
    # Load configuration
    config = load_config()
    print("Configuration loaded from config.yaml")

    # Initialize database
    conn = get_connection()
    print("Database initialized")

    # Setup static files
    setup_static_files(app)
    print("Web dashboard configured")

    # Create initial session
    session_name = f"Session {asyncio.get_event_loop().time()}"
    session_id = create_session(conn, session_name)
    print(f"Started session: {session_name} (ID: {session_id})")

    # Setup scheduler
    scheduler = PingScheduler()
    ping_interval = config["monitoring"].get("ping_interval_seconds", 30)
    targets = config["targets"]["ping"]

    scheduler.schedule_ping_collection(
        interval_seconds=ping_interval,
        collect_func=scheduled_ping_with_broadcast,
        conn=conn,
        targets=targets,
        session_id=session_id,
    )
    scheduler.start()
    print(f"Scheduled ping collection every {ping_interval} seconds")

    # Get server config
    server_host = config["server"].get("host", "127.0.0.1")
    server_port = config["server"].get("port", 8080)
    auto_open = config["server"].get("auto_open_browser", True)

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
    config = uvicorn.Config(app, host=server_host, port=server_port, log_level="info")
    server = uvicorn.Server(config)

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
