"""Incident detection based on threshold rules."""

from typing import List, Dict, Any, Optional
from datetime import datetime, timezone


def _any_above_threshold(metrics: List[Dict[str, Any]], threshold_value: float) -> bool:
    """Check if any metric value is above a threshold."""
    for m in metrics:
        if m.get("value") is not None and m["value"] > threshold_value:
            return True
    return False


def _all_targets_failed(metrics: List[Dict[str, Any]], consecutive: int = 3) -> bool:
    """Check if all ping targets failed for N consecutive readings."""
    by_target = {}
    for m in metrics:
        if m.get("metric_type") == "ping_rtt":
            target = m.get("target", "unknown")
            if target not in by_target:
                by_target[target] = []
            by_target[target].append(m)

    if not by_target:
        return False

    for target_metrics in by_target.values():
        if len(target_metrics) < consecutive:
            return False  # Not enough data to declare outage
        all_failed = all(
            m.get("value") is None or m.get("packet_loss", 100) >= 50
            for m in target_metrics[-consecutive:]
        )
        if not all_failed:
            return False  # At least one target is reachable
    return True


def _below_plan_percent(metrics: List[Dict[str, Any]], percent: float, plan_mbps: float) -> bool:
    """Check if speed dropped below X% of plan."""
    for m in metrics:
        if m.get("value") is not None:
            if m["value"] < (plan_mbps * (percent / 100.0)):
                return True
    return False


# Incident detection rules
INCIDENT_RULES = [
    {
        "type": "OUTAGE",
        "severity": "CRITICAL",
        "description": "Complete internet outage detected",
        "metric_type": "ping_rtt",
        "check": lambda metrics: _all_targets_failed(metrics, 3),
    },
    {
        "type": "PACKET_LOSS_SPIKE",
        "severity": "WARNING",
        "description": "Packet loss above 2% — VPN and calls affected",
        "metric_type": "packet_loss",
        "threshold_value": 2.0,
        "check": lambda metrics: _any_above_threshold(metrics, 2.0),
    },
    {
        "type": "PACKET_LOSS_SPIKE",
        "severity": "CRITICAL",
        "description": "Severe packet loss above 10% — connection is unstable",
        "metric_type": "packet_loss",
        "threshold_value": 10.0,
        "check": lambda metrics: _any_above_threshold(metrics, 10.0),
    },
    {
        "type": "SPEED_DROP",
        "severity": "WARNING",
        "description": "Speed dropped below 30% of plan — significant slowdown",
        "metric_type": "download_speed_cdn",
        "threshold_value": None,
        "check": lambda metrics: _below_plan_percent(metrics, 30, 100.0),
    },
    {
        "type": "HIGH_LATENCY",
        "severity": "WARNING",
        "description": "High latency above 150ms — browsing and calls degraded",
        "metric_type": "ping_rtt",
        "threshold_value": 150.0,
        "check": lambda metrics: _any_above_threshold(metrics, 150.0),
    },
    {
        "type": "HIGH_JITTER",
        "severity": "WARNING",
        "description": "Jitter spike above 40ms — video calls and gaming affected",
        "metric_type": "jitter",
        "threshold_value": 40.0,
        "check": lambda metrics: _any_above_threshold(metrics, 40.0),
    },
    {
        "type": "DNS_FAILURE",
        "severity": "WARNING",
        "description": "DNS failure rate above 5% — internet may feel broken",
        "metric_type": "dns_failure_rate",
        "threshold_value": 5.0,
        "check": lambda metrics: _any_above_threshold(metrics, 5.0),
    },
    {
        "type": "BUFFERBLOAT",
        "severity": "WARNING",
        "description": "Bufferbloat detected — ping increased significantly under load",
        "metric_type": "bufferbloat_delta",
        "threshold_value": 30.0,
        "check": lambda metrics: _any_above_threshold(metrics, 30.0),
    },
]


def detect_incidents(
    metrics: List[Dict[str, Any]],
    thresholds: Optional[Dict[str, Any]] = None,
    plan_mbps: Optional[float] = None,
    conn: Optional[Any] = None,
    session_id: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """Detect incidents from a list of metrics based on rules.

    Args:
        metrics: List of metric dicts with 'metric_type', 'target', 'value' keys
        thresholds: Optional custom thresholds
        plan_mbps: Plan speed for speed drop detection
        conn: Optional SQLite connection to store incidents
        session_id: Optional session ID

    Returns:
        List of detected incidents
    """
    from storage.models import store_incident
    detected = []

    for rule in INCIDENT_RULES:
        rule_metric_type = rule.get("metric_type")
        relevant_metrics = [
            m for m in metrics
            if m.get("metric_type") == rule_metric_type
        ]
        if not relevant_metrics:
            continue
        if rule["check"](relevant_metrics):
            incident = {
                "type": rule["type"],
                "severity": rule["severity"],
                "description": rule["description"],
                "metric_type": rule_metric_type,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
            detected.append(incident)
            
            # Store if connection provided
            if conn and session_id:
                store_incident(conn, session_id, incident)

    return detected
