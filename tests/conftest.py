"""Pytest fixtures and configuration."""

import pytest
import sqlite3
from storage.models import create_schema


@pytest.fixture
def db_conn(tmp_path):
    """Fixture for database connection."""
    db_file = str(tmp_path / "test.db")
    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    create_schema(conn)
    yield conn
    conn.close()


@pytest.fixture
def sample_config():
    """Fixture for sample configuration."""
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
