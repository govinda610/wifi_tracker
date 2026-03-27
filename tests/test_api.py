"""Tests for FastAPI routes."""

import pytest
from fastapi.testclient import TestClient
from api.routes import app


@pytest.fixture
def client(tmp_path):
    """Fixture for test client."""
    import os
    original_cwd = os.getcwd()
    os.chdir(tmp_path)

    from storage.models import get_connection
    # Ensure DB exists
    conn = get_connection()
    conn.close()

    yield TestClient(app)

    os.chdir(original_cwd)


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
    from storage.models import get_connection, insert_metric

    # Create session
    create_response = client.post("/api/sessions", json={"name": "Test"})
    session_id = create_response.json()["id"]

    # Add a metric manually
    conn = get_connection()
    insert_metric(conn, session_id, "ping_rtt", "8.8.8.8", 25.0, "ms")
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
