"""Pytest fixtures and configuration."""

import pytest
from storage.models import get_connection


@pytest.fixture
def db_conn(tmp_path):
    """Fixture for database connection."""
    import os
    original_cwd = os.getcwd()
    os.chdir(tmp_path)

    conn = get_connection()
    yield conn

    conn.close()
    os.chdir(original_cwd)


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
