"""Incident detection based on threshold rules."""

from typing import List, Dict, Any, Optional
from datetime import datetime, timezone


def _any_above_threshold(metrics: List[Dict[str, Any]], threshold_value: float) -> bool:
    for m in metrics:
        if m.get("value") is not None and m["value"] > threshold_value:
            return True
    return False


def _n_consecutive_above_threshold(
    metrics: List[Dict[str, Any]], threshold_value: float, n: int = 2
) -> bool:
    count = 0
    for m in metrics:
        if m.get("value") is not None and m["value"] > threshold_value:
            count += 1
            if count >= n:
                return True
        else:
            count = 0
    return False


def _n_consecutive_below_threshold(
    metrics: List[Dict[str, Any]], threshold_value: float, n: int = 2
) -> bool:
    count = 0
    for m in metrics:
        if m.get("value") is not None and m["value"] < threshold_value:
            count += 1
            if count >= n:
                return True
        else:
            count = 0
    return False


def _all_targets_failed(metrics: List[Dict[str, Any]], consecutive: int = 3) -> bool:
    by_target: Dict[str, list] = {}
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
            return False
        all_failed = all(
            m.get("value") is None
            for m in target_metrics[-consecutive:]
        )
        if not all_failed:
            return False
    return True


def _all_targets_had_total_loss(metrics: List[Dict[str, Any]], consecutive: int = 3) -> bool:
    """Check if all targets had 100% packet loss for consecutive readings."""
    by_target: Dict[str, list] = {}
    for m in metrics:
        if m.get("metric_type") == "packet_loss":
            target = m.get("target", "unknown")
            if target not in by_target:
                by_target[target] = []
            by_target[target].append(m)

    if not by_target:
        return False

    for target_metrics in by_target.values():
        if len(target_metrics) < consecutive:
            return False
        all_lost = all(
            m.get("value") is not None and m["value"] >= 100.0
            for m in target_metrics[-consecutive:]
        )
        if not all_lost:
            return False
    return True


_DEFAULT_THRESHOLDS = {
    "packet_loss_percent": 2.0,
    "ping_ms": 150.0,
    "jitter_ms": 40.0,
    "speed_below_percent_of_plan": 30.0,
    "outage_duration_seconds": 60,
}


def build_incident_rules(
    thresholds: Optional[Dict[str, Any]] = None,
    plan_mbps: Optional[float] = None,
) -> List[Dict[str, Any]]:
    t = {**_DEFAULT_THRESHOLDS, **(thresholds or {})}
    plan = plan_mbps if plan_mbps is not None else 100.0

    return [
        {
            "type": "OUTAGE",
            "severity": "CRITICAL",
            "description": "Complete internet outage detected",
            "metric_type": "ping_rtt",
            "consecutive": True,
            "check": lambda metrics: _all_targets_failed(metrics, 3),
        },
        {
            "type": "OUTAGE",
            "severity": "CRITICAL",
            "description": "Complete internet outage detected (100% packet loss)",
            "metric_type": "packet_loss",
            "consecutive": True,
            "check": lambda metrics: _all_targets_had_total_loss(metrics, 3),
        },
        {
            "type": "PACKET_LOSS_SPIKE",
            "severity": "WARNING",
            "description": f"Packet loss above {t['packet_loss_percent']}% — VPN and calls affected",
            "metric_type": "packet_loss",
            "threshold_value": t["packet_loss_percent"],
            "check": lambda metrics, tv=t["packet_loss_percent"]: _any_above_threshold(metrics, tv),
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
            "description": f"Speed dropped below {t['speed_below_percent_of_plan']}% of plan — significant slowdown",
            "metric_type": "download_speed_cdn",
            "threshold_value": None,
            "consecutive": True,
            "check": lambda metrics, pct=t["speed_below_percent_of_plan"], p=plan: _n_consecutive_below_threshold(
                metrics, p * (pct / 100.0), n=2
            ),
        },
        {
            "type": "HIGH_LATENCY",
            "severity": "WARNING",
            "description": f"High latency above {t['ping_ms']}ms — browsing and calls degraded",
            "metric_type": "ping_rtt",
            "threshold_value": t["ping_ms"],
            "consecutive": True,
            "check": lambda metrics, tv=t["ping_ms"]: _n_consecutive_above_threshold(metrics, tv, n=2),
        },
        {
            "type": "HIGH_JITTER",
            "severity": "WARNING",
            "description": f"Jitter spike above {t['jitter_ms']}ms — video calls and gaming affected",
            "metric_type": "jitter",
            "threshold_value": t["jitter_ms"],
            "check": lambda metrics, tv=t["jitter_ms"]: _any_above_threshold(metrics, tv),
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
    rules = build_incident_rules(thresholds, plan_mbps)
    detected = []
    seen = set()  # Deduplicate by (type, severity, metric_type)

    for rule in rules:
        rule_metric_type = rule.get("metric_type")
        relevant_metrics = [
            m for m in metrics
            if m.get("metric_type") == rule_metric_type
        ]
        if not relevant_metrics:
            continue
        if rule["check"](relevant_metrics):
            target = "All Targets" if rule["type"] == "OUTAGE" else None
            if target is None:
                for m in relevant_metrics:
                    if m.get("value") is not None:
                        target = m.get("target")
                        break
                if target is None:
                    target = relevant_metrics[0].get("target") if relevant_metrics else None

            dedup_key = (rule["type"], rule["severity"], rule_metric_type)
            if dedup_key in seen:
                continue
            seen.add(dedup_key)

            incident = {
                "type": rule["type"],
                "severity": rule["severity"],
                "description": rule["description"],
                "metric_type": rule_metric_type,
                "target": target,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
            detected.append(incident)

    return detected
