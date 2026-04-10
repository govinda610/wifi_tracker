"""Report generator - self-contained HTML reports with charts."""

import base64
import io
import os
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional

from html import escape as html_escape
from jinja2 import Template

from storage.models import get_session_metrics, get_session
from analysis.scorer import calculate_all_grades
from analysis.incident_detector import detect_incidents


def _generate_metric_chart(
    metrics: List[Dict[str, Any]],
    metric_type: str,
    title: str,
    ylabel: str = "",
) -> str:
    """Generate a base64-encoded PNG chart for a metric type.

    Args:
        metrics: List of metric dicts
        metric_type: Type of metric to chart
        title: Chart title
        ylabel: Y-axis label

    Returns:
        Base64-encoded PNG image as data URI
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    filtered = [m for m in metrics if m["metric_type"] == metric_type and m.get("value") is not None]
    if not filtered:
        return ""

    # Group by target
    by_target = {}
    for m in filtered:
        target = m.get("target", "unknown")
        if target not in by_target:
            by_target[target] = []
        by_target[target].append(m)

    fig, ax = plt.subplots(figsize=(10, 4))
    fig.patch.set_facecolor("#1a1a2e")
    ax.set_facecolor("#16213e")

    colors = ["#4fc3f7", "#81c784", "#ffb74d", "#e57373", "#ba68c8"]
    for i, (target, target_metrics) in enumerate(by_target.items()):
        # Parse ISO timestamps to HH:MM:SS for readable labels
        time_labels = []
        for m in target_metrics:
            try:
                dt = datetime.fromisoformat(m["timestamp"])
                time_labels.append(dt.strftime("%H:%M:%S"))
            except (ValueError, TypeError):
                time_labels.append(str(m["timestamp"])[-8:])
        values = [m["value"] for m in target_metrics]
        ax.plot(time_labels, values, label=target, color=colors[i % len(colors)], linewidth=1.5, marker="", markersize=3)
        ax.fill_between(time_labels, values, alpha=0.1, color=colors[i % len(colors)])

    ax.set_title(title, color="white", fontsize=12, pad=10)
    ax.set_ylabel(ylabel, color="white", fontsize=10)
    ax.tick_params(colors="white", labelsize=8)
    ax.legend(fontsize=8, facecolor="#16213e", edgecolor="#333", labelcolor="white")
    ax.grid(True, alpha=0.2, color="white")
    ax.spines["bottom"].set_color("#333")
    ax.spines["left"].set_color("#333")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    # Only show every Nth label to avoid crowding
    if len(time_labels) > 10:
        step = len(time_labels) // 10
        ticks = list(range(0, len(time_labels), step))
        ax.set_xticks(ticks)
        ax.set_xticklabels([time_labels[i] for i in ticks])

    plt.tight_layout()

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=100, facecolor=fig.get_facecolor())
    plt.close(fig)
    buf.seek(0)
    return base64.b64encode(buf.read()).decode("utf-8")


def _generate_grade_badge(grade: str) -> str:
    """Generate an HTML badge for a grade."""
    colors = {
        "A": "#4caf50", "B": "#8bc34a", "C": "#ffc107",
        "D": "#ff9800", "F": "#f44336", "N/A": "#9e9e9e",
    }
    color = colors.get(grade, "#9e9e9e")
    safe_grade = html_escape(grade)
    return f'<span style="background:{color};color:#fff;padding:4px 12px;border-radius:4px;font-weight:bold;font-size:18px;">{safe_grade}</span>'


def _generate_incident_row(incident: Dict[str, Any]) -> str:
    """Generate an HTML row for an incident."""
    severity_colors = {"CRITICAL": "#f44336", "WARNING": "#ff9800", "INFO": "#2196f3"}
    color = severity_colors.get(incident.get("severity", ""), "#9e9e9e")
    severity = html_escape(incident.get("severity", ""))
    inc_type = html_escape(incident.get("type", ""))
    description = html_escape(incident.get("description", ""))
    timestamp = html_escape(incident.get("timestamp", "N/A"))
    return (
        f'<tr>'
        f'<td><span style="color:{color};font-weight:bold;">{severity}</span></td>'
        f'<td>{inc_type}</td>'
        f'<td>{description}</td>'
        f'<td>{timestamp}</td>'
        f'</tr>'
    )


REPORT_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>WiFi Doctor Report - {{ session_name }}</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; background: #0f0f23; color: #e0e0e0; padding: 20px; }
        .container { max-width: 960px; margin: 0 auto; }
        h1 { text-align: center; font-size: 28px; color: #4fc3f7; margin-bottom: 5px; }
        .subtitle { text-align: center; color: #888; margin-bottom: 30px; font-size: 14px; }
        .card { background: #1a1a2e; border-radius: 12px; padding: 24px; margin-bottom: 20px; border: 1px solid #2a2a4a; }
        .card h2 { color: #4fc3f7; margin-bottom: 16px; font-size: 18px; border-bottom: 1px solid #2a2a4a; padding-bottom: 8px; }
        .grades-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 16px; }
        .grade-item { text-align: center; padding: 16px; background: #16213e; border-radius: 8px; }
        .grade-item .label { font-size: 14px; color: #aaa; margin-bottom: 8px; }
        .grade-item .explanation { font-size: 12px; color: #888; margin-top: 8px; }
        .chart-container { text-align: center; margin: 16px 0; }
        .chart-container img { max-width: 100%; border-radius: 8px; }
        .incidents-table { width: 100%; border-collapse: collapse; }
        .incidents-table th { text-align: left; padding: 8px; border-bottom: 1px solid #2a2a4a; color: #aaa; font-size: 12px; }
        .incidents-table td { padding: 8px; border-bottom: 1px solid #1a1a3a; font-size: 13px; }
        .summary-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; margin-bottom: 16px; }
        .summary-item { text-align: center; padding: 12px; background: #16213e; border-radius: 8px; }
        .summary-item .value { font-size: 24px; font-weight: bold; color: #4fc3f7; }
        .summary-item .label { font-size: 11px; color: #888; margin-top: 4px; }
        .footer { text-align: center; color: #555; font-size: 11px; margin-top: 30px; }
    </style>
</head>
<body>
    <div class="container">
        <h1>WiFi Doctor Report</h1>
        <p class="subtitle">{{ session_name }} | Generated {{ generated_at }}</p>

        <!-- Summary Stats -->
        <div class="card">
            <h2>Session Summary</h2>
            <div class="summary-grid">
                <div class="summary-item">
                    <div class="value">{{ summary.duration }}</div>
                    <div class="label">Duration</div>
                </div>
                <div class="summary-item">
                    <div class="value">{{ summary.total_metrics }}</div>
                    <div class="label">Data Points</div>
                </div>
                <div class="summary-item">
                    <div class="value">{{ summary.incident_count }}</div>
                    <div class="label">Incidents</div>
                </div>
                <div class="summary-item">
                    <div class="value">{{ summary.avg_ping }}</div>
                    <div class="label">Avg Ping (ms)</div>
                </div>
            </div>
        </div>

        <!-- Quality Grades -->
        <div class="card">
            <h2>Quality Grades</h2>
            <div class="grades-grid">
                {% for category, result in grades.items() %}
                <div class="grade-item">
                    <div class="label">{{ result.category }}</div>
                    {{ result.badge_html | safe }}
                    <div class="explanation">{{ result.explanation }}</div>
                </div>
                {% endfor %}
            </div>
        </div>

        <!-- Ping Latency Chart -->
        {% if charts.ping_rtt %}
        <div class="card">
            <h2>Ping Latency Over Time</h2>
            <div class="chart-container">
                <img src="data:image/png;base64,{{ charts.ping_rtt }}" alt="Ping Latency">
            </div>
        </div>
        {% endif %}

        <!-- Packet Loss Chart -->
        {% if charts.packet_loss %}
        <div class="card">
            <h2>Packet Loss Over Time</h2>
            <div class="chart-container">
                <img src="data:image/png;base64,{{ charts.packet_loss }}" alt="Packet Loss">
            </div>
        </div>
        {% endif %}

        <!-- Jitter Chart -->
        {% if charts.jitter %}
        <div class="card">
            <h2>Jitter Over Time</h2>
            <div class="chart-container">
                <img src="data:image/png;base64,{{ charts.jitter }}" alt="Jitter">
            </div>
        </div>
        {% endif %}

        <!-- Download Speed Chart -->
        {% if charts.download_speed_cdn %}
        <div class="card">
            <h2>Download Speed Over Time</h2>
            <div class="chart-container">
                <img src="data:image/png;base64,{{ charts.download_speed_cdn }}" alt="Download Speed">
            </div>
        </div>
        {% endif %}

        <!-- Bufferbloat Chart -->
        {% if charts.bufferbloat_delta %}
        <div class="card">
            <h2>Bufferbloat Delta Over Time</h2>
            <div class="chart-container">
                <img src="data:image/png;base64,{{ charts.bufferbloat_delta }}" alt="Bufferbloat">
            </div>
        </div>
        {% endif %}

        <!-- Incidents -->
        {% if incidents %}
        <div class="card">
            <h2>Detected Incidents ({{ incidents | length }})</h2>
            <table class="incidents-table">
                <thead>
                    <tr><th>Severity</th><th>Type</th><th>Description</th><th>Time</th></tr>
                </thead>
                <tbody>
                    {% for incident in incidents %}
                    {{ incident.row_html | safe }}
                    {% endfor %}
                </tbody>
            </table>
        </div>
        {% endif %}

        <div class="footer">
            Generated by WiFi Doctor on {{ generated_at }} | Self-contained report - no external dependencies
        </div>
    </div>
</body>
</html>"""


def generate_report(conn, session_id: int, plan_mbps: float = 100.0) -> str:
    """Generate a self-contained HTML report for a session.

    Args:
        conn: Database connection
        session_id: Session ID to report on
        plan_mbps: Plan download speed for incident detection

    Returns:
        Complete HTML string for the report
    """
    session = get_session(conn, session_id)
    if not session:
        raise ValueError(f"Session {session_id} not found")

    metrics = get_session_metrics(conn, session_id)

    # Calculate grades
    raw_grades = calculate_all_grades(metrics)
    grades = {}
    for category, result in raw_grades.items():
        grades[category] = {
            "category": result.get("category", category),
            "badge_html": _generate_grade_badge(result.get("grade", "N/A")),
            "explanation": result.get("explanation", "No data"),
        }

    # Detect incidents
    raw_incidents = detect_incidents(metrics, plan_mbps=plan_mbps)
    incidents = []
    for inc in raw_incidents:
        inc_copy = dict(inc)
        inc_copy["row_html"] = _generate_incident_row(inc)
        incidents.append(inc_copy)

    # Generate charts
    chart_types = {
        "ping_rtt": ("Ping Latency (ms)", "ms"),
        "packet_loss": ("Packet Loss (%)", "%"),
        "jitter": ("Jitter (ms)", "ms"),
        "download_speed_cdn": ("Download Speed (Mbps)", "Mbps"),
        "bufferbloat_delta": ("Bufferbloat Delta (ms)", "ms"),
    }
    charts = {}
    for metric_type, (title, ylabel) in chart_types.items():
        chart_data = _generate_metric_chart(metrics, metric_type, title, ylabel)
        if chart_data:
            charts[metric_type] = chart_data

    # Calculate summary stats
    ping_values = [m["value"] for m in metrics if m["metric_type"] == "ping_rtt" and m.get("value") is not None]
    avg_ping = f"{sum(ping_values) / len(ping_values):.1f}" if ping_values else "N/A"

    started = session.get("started_at", "N/A")
    ended = session.get("ended_at", datetime.now(timezone.utc).isoformat())
    try:
        start_dt = datetime.fromisoformat(started)
        end_dt = datetime.fromisoformat(ended) if ended != "N/A" else datetime.now(timezone)
        duration_secs = int((end_dt - start_dt).total_seconds())
        hours, remainder = divmod(duration_secs, 3600)
        minutes, secs = divmod(remainder, 60)
        duration = f"{hours}h {minutes}m {secs}s" if hours else f"{minutes}m {secs}s"
    except Exception:
        duration = "N/A"

    summary = {
        "duration": duration,
        "total_metrics": len(metrics),
        "incident_count": len(incidents),
        "avg_ping": avg_ping,
    }

    # Render template
    template = Template(REPORT_TEMPLATE)
    html = template.render(
        session_name=session.get("name", "WiFi Session"),
        generated_at=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        summary=summary,
        grades=grades,
        incidents=incidents,
        charts=charts,
    )

    return html


def save_report(conn, session_id: int, output_dir: str = "reports") -> str:
    """Generate and save an HTML report to disk.

    Args:
        conn: Database connection
        session_id: Session ID to report on
        output_dir: Directory to save the report

    Returns:
        Path to the saved report file
    """
    html = generate_report(conn, session_id)

    os.makedirs(output_dir, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    filename = f"report_session_{session_id}_{timestamp}.html"
    filepath = os.path.join(output_dir, filename)

    with open(filepath, "w") as f:
        f.write(html)

    return filepath
