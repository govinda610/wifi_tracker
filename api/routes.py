"""FastAPI routes for WiFi Doctor."""

import asyncio
import os
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect, UploadFile, File
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from typing import List, Optional, Dict, Any
from datetime import datetime

from storage.models import (
    get_connection,
    create_session,
    get_session,
    list_sessions,
    stop_session,
    get_session_metrics,
    get_latest_metrics,
)
from analysis.incident_detector import detect_incidents
from analysis.scorer import calculate_grade, calculate_all_grades, get_session_scores
from analysis.analytics import (
    get_full_stats, detect_patterns, compute_correlations,
    detect_anomalies, compare_sessions, generate_forensic_summary,
)
from collector.wifi_mapper import WiFiMapper

# WiFi Mapper instance
wifi_mapper = WiFiMapper()


# Pydantic models
class SessionCreate(BaseModel):
    name: Optional[str] = None


class SessionResponse(BaseModel):
    id: int
    name: str
    started_at: str
    ended_at: Optional[str]
    status: str
    incident_count: Optional[int] = None
    overall_grade: Optional[str] = None
    avg_download_mbps: Optional[float] = None
    avg_upload_mbps: Optional[float] = None


class MetricResponse(BaseModel):
    id: int
    session_id: int
    timestamp: str
    metric_type: str
    target: str
    value: float
    unit: Optional[str]


# FastAPI app
app = FastAPI(title="WiFi Doctor")


# WebSocket connection manager
class ConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        self.active_connections.remove(websocket)

    async def broadcast(self, message: dict):
        for connection in self.active_connections:
            try:
                await connection.send_json(message)
            except Exception:
                pass  # Connection may be closed


manager = ConnectionManager()

# Lock to prevent race condition between session creation and scheduled jobs.
# Both create_new_session (async) and _get_active_session_id (in main.py)
# acquire this lock so a scheduled job never reads a stale session ID
# while a session transition is in progress.
session_lock = asyncio.Lock()


def get_auto_session_name() -> str:
    """Generate auto session name from current timestamp."""
    return datetime.now().strftime("%b %d · %I:%M %p")


# Routes
@app.get("/api/config/plan")
def get_plan_config():
    """Get plan speed configuration."""
    plan = app.state.config.get("plan", {})
    return {
        "download_mbps": plan.get("download_mbps", 100),
        "upload_mbps": plan.get("upload_mbps", 100),
    }



@app.post("/api/sessions", response_model=SessionResponse)
async def create_new_session(session: SessionCreate):
    """Create a new monitoring session.

    Auto-stops any currently running session first, then updates
    app.state.session_id so the scheduler writes to the new session.

    The session_lock ensures no scheduled job reads a stale session ID
    during the transition.
    """
    async with session_lock:
        conn = get_connection()
        try:
            # Auto-stop any previous running session
            existing = list_sessions(conn)
            for s in existing:
                if s.get("status") == "RUNNING":
                    stop_session(conn, s["id"])

            name = session.name or get_auto_session_name()
            session_id = create_session(conn, name)

            # Update app.state so scheduler writes to this new session
            app.state.session_id = session_id

            session_data = get_session(conn, session_id)
            if not session_data:
                raise HTTPException(status_code=500, detail="Failed to create session")

            return session_data
        finally:
            conn.close()


@app.get("/api/sessions", response_model=List[SessionResponse])
def get_all_sessions():
    """List all sessions."""
    conn = get_connection()
    try:
        sessions = list_sessions(conn)
        return sessions
    finally:
        conn.close()


@app.get("/api/sessions/compare")
def compare_two_sessions(session_a: int, session_b: int):
    """Compare metrics between two sessions."""
    conn = get_connection()
    try:
        metrics_a = get_session_metrics(conn, session_a)
        metrics_b = get_session_metrics(conn, session_b)
        if not metrics_a:
            raise HTTPException(status_code=404, detail=f"Session {session_a} not found or empty")
        if not metrics_b:
            raise HTTPException(status_code=404, detail=f"Session {session_b} not found or empty")
        comparison = compare_sessions(metrics_a, metrics_b)
        return {"session_a": session_a, "session_b": session_b, "comparison": comparison}
    finally:
        conn.close()


@app.get("/api/sessions/{session_id}", response_model=SessionResponse)
def get_session_by_id(session_id: int):
    """Get a specific session."""
    conn = get_connection()
    try:
        session = get_session(conn, session_id)
        if not session:
            raise HTTPException(status_code=404, detail="Session not found")
        return session
    finally:
        conn.close()


@app.post("/api/sessions/{session_id}/stop", response_model=SessionResponse)
async def stop_session_by_id(session_id: int):
    """Stop a running session."""
    async with session_lock:
        conn = get_connection()
        try:
            stop_session(conn, session_id)
            # Clear active session if this was it
            if app.state.session_id == session_id:
                app.state.session_id = None
            session = get_session(conn, session_id)
            if not session:
                raise HTTPException(status_code=404, detail="Session not found")
            return session
        finally:
            conn.close()


@app.get("/api/sessions/{session_id}/metrics", response_model=List[MetricResponse])
def get_session_metrics_by_id(session_id: int, metric_type: Optional[str] = None):
    """Get metrics for a session."""
    conn = get_connection()
    try:
        metrics = get_session_metrics(conn, session_id, metric_type)
        return metrics
    finally:
        conn.close()


@app.get("/api/status")
def get_live_status(session_id: Optional[int] = None):
    """Get current live status (latest metrics)."""
    conn = get_connection()
    try:
        metrics = get_latest_metrics(conn, session_id=session_id)
        # Group by metric type and target
        status = {}
        for metric in metrics:
            key = f"{metric['metric_type']}_{metric['target']}"
            status[key] = {
                "value": metric["value"],
                "unit": metric["unit"],
                "timestamp": metric["timestamp"],
            }
        return status
    finally:
        conn.close()


@app.websocket("/ws/live")
async def websocket_endpoint(websocket: WebSocket):
    """WebSocket endpoint for live metric updates."""
    await manager.connect(websocket)
    try:
        while True:
            # Keep connection alive, messages sent from scheduler
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception:
        manager.disconnect(websocket)


@app.get("/api/sessions/{session_id}/scores")
def get_session_quality_scores(session_id: int):
    """Get A-F quality scores for a session."""
    conn = get_connection()
    try:
        scores = get_session_scores(conn, session_id)
        return {"session_id": session_id, "scores": scores}
    finally:
        conn.close()


@app.get("/api/sessions/{session_id}/incidents")
def get_session_incidents(session_id: int, limit: int = 100):
    """Get detected incidents for a session."""
    from storage.models import get_incidents
    conn = get_connection()
    try:
        incidents = get_incidents(conn, session_id, limit)
        return {"session_id": session_id, "incidents": incidents}
    finally:
        conn.close()


@app.get("/api/sessions/{session_id}/traffic")
def get_session_traffic(session_id: int, limit: int = 200):
    """Get traffic samples for a session."""
    conn = get_connection()
    try:
        cursor = conn.execute(
            "SELECT * FROM traffic_samples WHERE session_id = ? ORDER BY timestamp DESC LIMIT ?",
            (session_id, limit)
        )
        samples = [dict(row) for row in cursor.fetchall()]
        return {"session_id": session_id, "traffic_samples": samples}
    finally:
        conn.close()


@app.get("/api/devices")
def get_devices(active_only: bool = True):
    """Get all discovered devices."""
    conn = get_connection()
    try:
        if active_only:
            cursor = conn.execute("SELECT * FROM devices WHERE is_active = 1 ORDER BY last_seen DESC")
        else:
            cursor = conn.execute("SELECT * FROM devices ORDER BY last_seen DESC")
        devices = [dict(row) for row in cursor.fetchall()]
        return {"devices": devices}
    finally:
        conn.close()


@app.get("/api/sessions/{session_id}/grade/{category}")
def get_session_category_grade(session_id: int, category: str):
    """Get quality grade for a specific category."""
    conn = get_connection()
    try:
        metrics = get_session_metrics(conn, session_id)
        result = calculate_grade(category, metrics)
        return {"session_id": session_id, "category": category, "result": result}
    finally:
        conn.close()


@app.get("/api/sessions/{session_id}/report", response_class=HTMLResponse)
def get_session_report(session_id: int):
    """Generate and return an HTML report for a session."""
    from reports.generator import generate_report
    conn = get_connection()
    try:
        plan_mbps = app.state.config.get("plan", {}).get("download_mbps", 100.0)
        html = generate_report(conn, session_id, plan_mbps=plan_mbps)
        return HTMLResponse(content=html)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    finally:
        conn.close()


@app.get("/api/sessions/{session_id}/analytics/stats")
def get_session_analytics_stats(session_id: int):
    """Get statistical summary for a session."""
    conn = get_connection()
    try:
        metrics = get_session_metrics(conn, session_id)
        stats = get_full_stats(metrics)
        return {"session_id": session_id, "statistics": stats}
    finally:
        conn.close()


@app.get("/api/sessions/{session_id}/analytics/patterns")
def get_session_analytics_patterns(session_id: int):
    """Get detected patterns for a session."""
    conn = get_connection()
    try:
        metrics = get_session_metrics(conn, session_id)
        patterns = detect_patterns(metrics)
        return {"session_id": session_id, "patterns": patterns}
    finally:
        conn.close()


@app.get("/api/sessions/{session_id}/analytics/correlations")
def get_session_analytics_correlations(session_id: int):
    """Get metric correlations for a session."""
    conn = get_connection()
    try:
        metrics = get_session_metrics(conn, session_id)
        corrs = compute_correlations(metrics)
        return {"session_id": session_id, "correlations": corrs}
    finally:
        conn.close()


@app.get("/api/sessions/{session_id}/analytics/anomalies")
def get_session_analytics_anomalies(session_id: int):
    """Get detected anomalies for a session."""
    conn = get_connection()
    try:
        metrics = get_session_metrics(conn, session_id)
        anomalies = detect_anomalies(metrics)
        return {"session_id": session_id, "anomalies": anomalies}
    finally:
        conn.close()


@app.get("/api/sessions/{session_id}/forensics")
def get_session_forensics(session_id: int):
    """Get complete forensic analysis for a session."""
    conn = get_connection()
    try:
        metrics = get_session_metrics(conn, session_id)
        summary = generate_forensic_summary(metrics)
        return {"session_id": session_id, "forensics": summary}
    finally:
        conn.close()


def get_session_metrics_as_dicts(session_id: int) -> List[Dict[str, Any]]:
    """Helper to get session metrics as a list of dicts."""
    conn = get_connection()
    try:
        return get_session_metrics(conn, session_id)
    finally:
        conn.close()


@app.get("/api/sessions/{session_id}/analytics/peak-hours")
async def get_peak_hours(session_id: int):
    from analysis.analytics import detect_peak_hours
    metrics = get_session_metrics_as_dicts(session_id)
    return detect_peak_hours(metrics)


@app.get("/api/sessions/{session_id}/analytics/prediction")
async def get_prediction(session_id: int):
    from analysis.analytics import predict_next_hour
    metrics = get_session_metrics_as_dicts(session_id)
    return predict_next_hour(metrics)


@app.get("/api/sessions/{session_id}/analytics/health-score")
async def get_health_score(session_id: int):
    from analysis.modeler import NetworkHealthModeler
    metrics = get_session_metrics_as_dicts(session_id)
    plan_mbps = app.state.config.get("plan", {}).get("download_mbps", 100.0)
    modeler = NetworkHealthModeler()
    return modeler.compute_health_score(metrics, plan_speed=plan_mbps)


@app.get("/api/sessions/{session_id}/analytics/trend")
async def get_trend(session_id: int):
    from analysis.modeler import NetworkHealthModeler
    metrics = get_session_metrics_as_dicts(session_id)
    modeler = NetworkHealthModeler()
    return modeler.trend_analysis(metrics)


@app.get("/api/sessions/{session_id}/forensic-timeline")
async def get_forensic_timeline(session_id: int):
    from analysis.analytics import build_forensic_timeline
    from storage.models import get_incidents
    metrics = get_session_metrics_as_dicts(session_id)
    conn = get_connection()
    try:
        incidents = get_incidents(conn, session_id)
        return {"timeline": build_forensic_timeline(metrics, incidents)}
    finally:
        conn.close()


# --- WiFi Signal Map Endpoints ---

@app.post("/api/wifi-map/upload-floor-plan")
async def upload_floor_plan(file: UploadFile = File(...)):
    """Upload a floor plan image."""
    ALLOWED_EXTENSIONS = {'.png', '.jpg', '.jpeg', '.gif', '.webp', '.svg'}
    base = os.path.basename(file.filename)
    name, ext = os.path.splitext(base)
    if ext.lower() not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"File type {ext} not allowed. Use: {', '.join(sorted(ALLOWED_EXTENSIONS))}")

    upload_dir = os.path.join("data", "floor_plans")
    os.makedirs(upload_dir, exist_ok=True)

    from datetime import datetime as dt
    timestamp = dt.now().strftime("%Y%m%d_%H%M%S")
    filename = f"floorplan_{timestamp}{ext}"
    file_path = os.path.join(upload_dir, filename)
    with open(file_path, "wb") as f:
        content = await file.read()
        f.write(content)

    wifi_mapper.set_floor_plan(file_path)
    return {"status": "ok", "filename": filename}

@app.post("/api/wifi-map/sample")
async def take_sample(x: float, y: float):
    """Take a WiFi signal sample at (x, y) on the floor plan."""
    sample = await wifi_mapper.sample_at_location(x, y)
    return sample

@app.get("/api/wifi-map/samples")
async def get_samples():
    """Get all WiFi map samples."""
    return {
        "floor_plan": wifi_mapper.floor_plan_path,
        "samples": wifi_mapper.get_samples(),
    }

@app.delete("/api/wifi-map/samples")
async def clear_samples():
    """Clear all WiFi map samples."""
    wifi_mapper.clear_samples()
    return {"status": "cleared"}


# Serve static files (will be mounted in main.py)
def setup_static_files(app: FastAPI):
    """Setup static file serving for web dashboard."""
    import os
    web_dir = os.path.join(os.path.dirname(__file__), "..", "web")
    if os.path.exists(web_dir):
        app.mount("/", StaticFiles(directory=web_dir, html=True), name="web")
