"""Tests for FastAPI routes."""

import sqlite3
import pytest
from unittest.mock import patch
from fastapi.testclient import TestClient
from api.routes import app
from storage.models import create_schema


@pytest.fixture
def client(tmp_path):
    """Fixture for test client."""
    db_file = str(tmp_path / "test.db")

    def _mock_get_connection():
        conn = sqlite3.connect(db_file)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 5000")
        conn.execute("PRAGMA journal_mode=WAL")
        create_schema(conn)
        return conn

    with patch("storage.models.get_connection", side_effect=_mock_get_connection), \
         patch("api.routes.get_connection", side_effect=_mock_get_connection):
        if not hasattr(app.state, "config"):
            app.state.config = {"monitoring": {}, "targets": {}, "plan": {}, "alerts": {"enabled": False}}
        yield TestClient(app)


def test_create_session(client):
    """Test creating a new session."""
    response = client.post("/api/sessions", json={"name": "Test Session"})

    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "Test Session"
    assert data["status"] == "RUNNING"
    assert "id" in data


def test_create_session_auto_name(client):
    """Test creating session with auto-generated name."""
    response = client.post("/api/sessions", json={})

    assert response.status_code == 200
    data = response.json()
    assert data["name"] is not None
    assert data["status"] == "RUNNING"


def test_get_all_sessions(client):
    """Test listing all sessions."""
    # Create two sessions
    client.post("/api/sessions", json={"name": "Session 1"})
    client.post("/api/sessions", json={"name": "Session 2"})

    response = client.get("/api/sessions")

    assert response.status_code == 200
    sessions = response.json()
    assert len(sessions) >= 2


def test_get_session_by_id(client):
    """Test getting a specific session."""
    create_response = client.post("/api/sessions", json={"name": "Test"})
    session_id = create_response.json()["id"]

    response = client.get(f"/api/sessions/{session_id}")

    assert response.status_code == 200
    data = response.json()
    assert data["id"] == session_id
    assert data["name"] == "Test"


def test_get_session_not_found(client):
    """Test getting non-existent session."""
    response = client.get("/api/sessions/99999")

    assert response.status_code == 404


def test_stop_session(client):
    """Test stopping a session."""
    create_response = client.post("/api/sessions", json={"name": "Test"})
    session_id = create_response.json()["id"]

    response = client.post(f"/api/sessions/{session_id}/stop")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "COMPLETED"
    assert data["ended_at"] is not None


def test_get_session_metrics(client):
    """Test getting metrics for a session."""
    import storage.models as models

    # Create session
    create_response = client.post("/api/sessions", json={"name": "Test"})
    session_id = create_response.json()["id"]

    # Add a metric manually using the same mocked connection
    conn = models.get_connection()
    models.insert_metric(conn, session_id, "ping_rtt", "8.8.8.8", 25.0, "ms")
    conn.close()

    response = client.get(f"/api/sessions/{session_id}/metrics")

    assert response.status_code == 200
    metrics = response.json()
    assert len(metrics) > 0


def test_get_status_empty(client):
    """Test getting status when no metrics exist."""
    response = client.get("/api/status")

    assert response.status_code == 200
    data = response.json()
    assert isinstance(data, dict)


def test_websocket_connection(client):
    """Test WebSocket connection."""
    with client.websocket_connect("/ws/live") as websocket:
        # Connection should be established
        assert websocket is not None
