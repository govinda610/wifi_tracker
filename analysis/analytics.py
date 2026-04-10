"""Analytics engine - statistical analysis, pattern detection, and forensics."""

from typing import Dict, Any, List, Optional, Tuple
from datetime import datetime, timedelta
import statistics

try:
    import numpy as np
    HAS_NUMPY = True
except ImportError:
    HAS_NUMPY = False


def compute_statistics(values: List[float]) -> Dict[str, Any]:
    """Compute descriptive statistics for a list of values.

    Args:
        values: List of numeric values

    Returns:
        Dict with mean, median, std, min, max, p95, p99
    """
    if not values:
        return {
            "count": 0, "mean": None, "median": None, "std": None,
            "min": None, "max": None, "p95": None, "p99": None,
        }

    sorted_vals = sorted(values)
    n = len(sorted_vals)

    # Use nearest-rank method for percentiles
    def _percentile(data, pct):
        """Nearest-rank percentile: index = ceil(pct/100 * n) - 1."""
        k = max(0, min(len(data) - 1, int(len(data) * pct / 100 + 0.5) - 1))
        return data[k]

    return {
        "count": n,
        "mean": round(statistics.mean(values), 2),
        "median": round(statistics.median(values), 2),
        "std": round(statistics.stdev(values), 2) if n > 1 else 0.0,
        "min": round(min(values), 2),
        "max": round(max(values), 2),
        "p95": round(_percentile(sorted_vals, 95), 2) if n >= 2 else round(sorted_vals[0], 2),
        "p99": round(_percentile(sorted_vals, 99), 2) if n >= 2 else round(sorted_vals[0], 2),
    }


def get_metric_stats(
    metrics: List[Dict[str, Any]],
    metric_type: str,
) -> Dict[str, Any]:
    """Get statistics for a specific metric type.

    Args:
        metrics: List of metric dicts
        metric_type: Type of metric to analyze

    Returns:
        Statistics dict
    """
    values = [
        m["value"] for m in metrics
        if m["metric_type"] == metric_type and m.get("value") is not None
    ]
    return compute_statistics(values)


def get_full_stats(metrics: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Get statistics for all metric types present in the data.

    Args:
        metrics: List of metric dicts

    Returns:
        Dict mapping metric_type to its statistics
    """
    metric_types = set(m["metric_type"] for m in metrics)
    return {mt: get_metric_stats(metrics, mt) for mt in metric_types}


def detect_patterns(metrics: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Detect patterns and trends in metric data.

    Looks for:
    - Gradual degradation (increasing latency over time)
    - Cyclical patterns (repeated spikes)
    - Sudden changes (step changes)
    - Consistent issues (always bad)

    Args:
        metrics: List of metric dicts with timestamps

    Returns:
        List of detected patterns
    """
    patterns = []

    # Group by metric type
    by_type: Dict[str, List[Dict]] = {}
    for m in metrics:
        mt = m["metric_type"]
        if mt not in by_type:
            by_type[mt] = []
        by_type[mt].append(m)

    for metric_type, type_metrics in by_type.items():
        values = [m["value"] for m in type_metrics if m.get("value") is not None]
        if len(values) < 5:
            continue

        # Check for gradual degradation (trend)
        trend = _detect_trend(values)
        if trend:
            patterns.append({
                "type": "TREND",
                "metric_type": metric_type,
                "direction": trend["direction"],
                "description": trend["description"],
            })

        # Check for spikes
        spikes = _detect_spikes(values)
        if spikes:
            patterns.append({
                "type": "SPIKES",
                "metric_type": metric_type,
                "count": len(spikes),
                "description": f"Detected {len(spikes)} spike(s) in {metric_type}",
            })

        # Check for consistent issues
        consistency = _check_consistency(values, metric_type)
        if consistency:
            patterns.append(consistency)

    return patterns


def _detect_trend(values: List[float]) -> Optional[Dict[str, Any]]:
    """Detect linear trend in values using simple regression."""
    n = len(values)
    if n < 5:
        return None

    # Simple linear regression: y = mx + b
    x = list(range(n))
    x_mean = statistics.mean(x)
    y_mean = statistics.mean(values)

    numerator = sum((x[i] - x_mean) * (values[i] - y_mean) for i in range(n))
    denominator = sum((x[i] - x_mean) ** 2 for i in range(n))

    if denominator == 0:
        return None

    slope = numerator / denominator
    y_range = max(values) - min(values) if max(values) != min(values) else 1

    # Normalize slope to percentage of range
    slope_pct = (slope * n) / y_range * 100

    if slope_pct > 30:
        return {
            "direction": "increasing",
            "description": f"{values[0]:.1f} -> {values[-1]:.1f} (worsening trend)",
        }
    elif slope_pct < -30:
        return {
            "direction": "decreasing",
            "description": f"{values[0]:.1f} -> {values[-1]:.1f} (improving trend)",
        }
    return None


def _detect_spikes(values: List[float], threshold_factor: float = 2.0) -> List[int]:
    """Detect spike indices where values exceed mean + threshold * std."""
    if len(values) < 3:
        return []

    mean = statistics.mean(values)
    std = statistics.stdev(values) if len(values) > 1 else 0

    if std == 0:
        return []

    spike_threshold = mean + threshold_factor * std
    return [i for i, v in enumerate(values) if v > spike_threshold]


def _check_consistency(values: List[float], metric_type: str) -> Optional[Dict[str, Any]]:
    """Check if values are consistently poor for the metric type."""
    if len(values) < 5:
        return None

    # Define "bad" thresholds per metric type
    bad_thresholds = {
        "ping_rtt": 100,
        "packet_loss": 2.0,
        "jitter": 30,
        "bufferbloat_delta": 50,
    }
    threshold = bad_thresholds.get(metric_type)
    if threshold is None:
        return None

    bad_count = sum(1 for v in values if v > threshold)
    bad_pct = bad_count / len(values) * 100

    if bad_pct >= 80:
        return {
            "type": "CONSISTENT_ISSUE",
            "metric_type": metric_type,
            "description": f"{bad_pct:.0f}% of {metric_type} readings are poor (>{threshold})",
        }
    return None


def compute_correlations(metrics: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Compute correlations between metric types.

    Args:
        metrics: List of metric dicts

    Returns:
        List of correlation findings
    """
    # Get time-aligned values per metric type
    by_type: Dict[str, List[float]] = {}
    for m in metrics:
        mt = m["metric_type"]
        if m.get("value") is None:
            continue
        if mt not in by_type:
            by_type[mt] = []
        by_type[mt].append(m["value"])

    types = list(by_type.keys())
    if len(types) < 2:
        return []

    correlations = []
    for i in range(len(types)):
        for j in range(i + 1, len(types)):
            t1, t2 = types[i], types[j]
            v1, v2 = by_type[t1], by_type[t2]

            # Use the shorter length for comparison
            n = min(len(v1), len(v2))
            if n < 5:
                continue

            v1_slice = v1[:n]
            v2_slice = v2[:n]

            corr = _pearson_correlation(v1_slice, v2_slice)
            if abs(corr) > 0.6:
                strength = "strong" if abs(corr) > 0.8 else "moderate"
                direction = "positive" if corr > 0 else "negative"
                correlations.append({
                    "metric_a": t1,
                    "metric_b": t2,
                    "correlation": round(corr, 3),
                    "strength": strength,
                    "direction": direction,
                    "description": f"{strength} {direction} correlation ({corr:.2f}) between {t1} and {t2}",
                })

    return correlations


def _pearson_correlation(x: List[float], y: List[float]) -> float:
    """Compute Pearson correlation coefficient."""
    n = len(x)
    if n < 2:
        return 0.0

    x_mean = statistics.mean(x)
    y_mean = statistics.mean(y)

    numerator = sum((x[i] - x_mean) * (y[i] - y_mean) for i in range(n))
    x_sq = sum((x[i] - x_mean) ** 2 for i in range(n))
    y_sq = sum((y[i] - y_mean) ** 2 for i in range(n))

    denominator = (x_sq * y_sq) ** 0.5
    if denominator == 0:
        return 0.0

    return numerator / denominator


def detect_anomalies(metrics: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Detect anomalous data points using z-score method.

    Args:
        metrics: List of metric dicts

    Returns:
        List of anomaly findings
    """
    anomalies = []

    by_type: Dict[str, List[Dict]] = {}
    for m in metrics:
        mt = m["metric_type"]
        if mt not in by_type:
            by_type[mt] = []
        by_type[mt].append(m)

    for metric_type, type_metrics in by_type.items():
        values = [m["value"] for m in type_metrics if m.get("value") is not None]
        if len(values) < 5:
            continue

        mean = statistics.mean(values)
        std = statistics.stdev(values) if len(values) > 1 else 0

        if std == 0:
            continue

        for m in type_metrics:
            if m.get("value") is None:
                continue
            z_score = abs(m["value"] - mean) / std
            if z_score > 2.5:
                anomalies.append({
                    "metric_type": metric_type,
                    "value": m["value"],
                    "expected_range": f"{mean - 2*std:.1f} - {mean + 2*std:.1f}",
                    "z_score": round(z_score, 2),
                    "timestamp": m.get("timestamp", ""),
                    "description": f"Anomalous {metric_type}: {m['value']:.1f} (z={z_score:.1f})",
                })

    return anomalies


def compare_sessions(
    metrics_a: List[Dict[str, Any]],
    metrics_b: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Compare metrics between two sessions.

    Args:
        metrics_a: Metrics from session A
        metrics_b: Metrics from session B

    Returns:
        Comparison dict with changes per metric type
    """
    stats_a = get_full_stats(metrics_a)
    stats_b = get_full_stats(metrics_b)

    comparisons = {}
    all_types = set(stats_a.keys()) | set(stats_b.keys())

    for mt in all_types:
        a = stats_a.get(mt, {})
        b = stats_b.get(mt, {})

        a_mean = a.get("mean")
        b_mean = b.get("mean")

        if a_mean is not None and b_mean is not None:
            change_pct = ((b_mean - a_mean) / a_mean * 100) if a_mean != 0 else 0
            # For speed metrics, higher is better so positive change = "better"
            higher_is_better = "speed" in mt or "utilization" in mt
            if change_pct > 0:
                direction = "better" if higher_is_better else "worse"
            elif change_pct < 0:
                direction = "worse" if higher_is_better else "better"
            else:
                direction = "same"
            comparisons[mt] = {
                "session_a_mean": a_mean,
                "session_b_mean": b_mean,
                "change_pct": round(change_pct, 1),
                "direction": direction,
            }
        elif a_mean is not None:
            comparisons[mt] = {"session_a_mean": a_mean, "session_b_mean": None, "change_pct": None, "direction": "no_data_b"}
        else:
            comparisons[mt] = {"session_a_mean": None, "session_b_mean": b_mean, "change_pct": None, "direction": "no_data_a"}

    return comparisons


def generate_forensic_summary(metrics: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Generate a comprehensive forensic analysis summary.

    Args:
        metrics: List of metric dicts from a session

    Returns:
        Complete forensic analysis dict
    """
    return {
        "statistics": get_full_stats(metrics),
        "patterns": detect_patterns(metrics),
        "correlations": compute_correlations(metrics),
        "anomalies": detect_anomalies(metrics),
        "anomaly_count": len(detect_anomalies(metrics)),
        "pattern_count": len(detect_patterns(metrics)),
    }


def detect_peak_hours(metrics: list) -> dict:
    """Identify hours with worst performance.
    
    Groups metrics by hour-of-day, finds hours where
    avg latency is >50% higher than overall average.
    
    Returns:
        {
            "peak_hours": [{"hour": 20, "avg_ping": 67.2, "pct_degradation": 55}],
            "best_hours": [{"hour": 4, "avg_ping": 18.3}],
            "overall_avg": 43.3
        }
    """
    from collections import defaultdict
    hourly = defaultdict(list)
    
    for m in metrics:
        if m.get('metric_type') != 'ping_rtt' or m.get('value') is None:
            continue
        try:
            ts = datetime.fromisoformat(m['timestamp'])
            hourly[ts.hour].append(m['value'])
        except (ValueError, KeyError):
            continue
    
    if not hourly:
        return {"peak_hours": [], "best_hours": [], "overall_avg": None}
    
    hourly_avgs = {h: sum(v)/len(v) for h, v in hourly.items() if v}
    overall_avg = sum(sum(v) for v in hourly.values()) / sum(len(v) for v in hourly.values())
    
    peaks = []
    bests = []
    for h, avg in sorted(hourly_avgs.items()):
        pct = ((avg - overall_avg) / overall_avg * 100) if overall_avg > 0 else 0
        entry = {"hour": h, "avg_ping": round(avg, 1), "pct_degradation": round(pct, 1)}
        if pct > 50:
            peaks.append(entry)
        if pct < -20:
            bests.append(entry)
    
    return {
        "peak_hours": sorted(peaks, key=lambda x: -x["pct_degradation"]),
        "best_hours": sorted(bests, key=lambda x: x["avg_ping"]),
        "overall_avg": round(overall_avg, 1)
    }


def classify_root_cause(incident: dict, metrics_before: list, metrics_after: list) -> dict:
    """Classify likely root cause of an incident.
    
    Checks for patterns like:
    - ALL targets failed simultaneously → local network/router issue
    - Single target failed → remote server issue  
    - Gradual degradation → congestion/throttling
    - Sudden spike → physical disconnect or interference
    - High jitter + normal ping → WiFi interference
    - High ping + high loss → ISP backbone issue
    
    Returns:
        {"root_cause": "...", "confidence": 0.0-1.0, "evidence": [...]}
    """
    evidence = []
    
    # Check how many targets were affected
    affected_targets = set()
    total_targets = set()
    for m in metrics_before[-20:]:
        total_targets.add(m.get('target'))
        if m.get('value') is None or (m.get('metric_type') == 'ping_rtt' and m['value'] > 1000):
            affected_targets.add(m.get('target'))
    
    all_targets_affected = len(affected_targets) == len(total_targets) and len(total_targets) > 1
    
    if all_targets_affected:
        evidence.append("All ping targets failed simultaneously")
        
        # Check WiFi signal during incident
        wifi_metrics = [m for m in metrics_before[-10:] if m.get('metric_type') == 'wifi_rssi']
        if wifi_metrics and any(m['value'] and m['value'] < -75 for m in wifi_metrics):
            return {
                "root_cause": "WiFi Signal Too Weak",
                "confidence": 0.85,
                "evidence": evidence + ["WiFi signal below -75 dBm during incident"],
                "recommendation": "Move closer to router or check for physical obstructions"
            }
        
        return {
            "root_cause": "Local Network / Router Issue",
            "confidence": 0.80,
            "evidence": evidence,
            "recommendation": "Check router status, power cycle if needed"
        }
    
    elif len(affected_targets) == 1:
        target = list(affected_targets)[0]
        return {
            "root_cause": f"Remote Server Issue ({target})",
            "confidence": 0.70,
            "evidence": [f"Only {target} was affected; other targets normal"],
            "recommendation": f"Server {target} may be down or routing to it is disrupted"
        }
    
    # Check for gradual degradation
    if metrics_before and len(metrics_before) >= 10:
        recent = [m['value'] for m in metrics_before[-10:] if m.get('value') is not None and m.get('metric_type') == 'ping_rtt']
        if len(recent) >= 5 and HAS_NUMPY:
            trend = np.polyfit(range(len(recent)), recent, 1)[0]
            if trend > 2:  # Rising >2ms per sample
                return {
                    "root_cause": "Network Congestion / Throttling",
                    "confidence": 0.65,
                    "evidence": [f"Latency rising at {trend:.1f}ms per sample"],
                    "recommendation": "ISP may be throttling. Try at off-peak hours."
                }
    
    return {
        "root_cause": "Unknown — Insufficient Data",
        "confidence": 0.30,
        "evidence": evidence,
        "recommendation": "Continue monitoring to collect more data for analysis"
    }


def predict_next_hour(metrics: list) -> dict:
    """Predict network quality for the next hour.
    
    Uses simple linear regression on recent trends + 
    historical hour-of-day patterns to predict.
    
    Returns:
        {
            "predicted_avg_ping": 34.5,
            "predicted_loss": 0.5,
            "risk_level": "low|medium|high",
            "reason": "Historical pattern shows good performance at 3 AM"
        }
    """
    if not HAS_NUMPY or len(metrics) < 20:
        return {"risk_level": "unknown", "reason": "Not enough data for prediction"}
    
    # Get recent ping values
    pings = [(datetime.fromisoformat(m['timestamp']), m['value'])
             for m in metrics
             if m.get('metric_type') == 'ping_rtt' and m.get('value') is not None]
    
    if len(pings) < 10:
        return {"risk_level": "unknown", "reason": "Not enough ping data"}
    
    # Simple linear regression on recent values
    recent = [v for _, v in pings[-30:]]
    x = np.arange(len(recent))
    slope, intercept = np.polyfit(x, recent, 1)
    predicted_ping = intercept + slope * (len(recent) + 12)  # ~1 hour ahead at 5min intervals
    
    # Factor in historical pattern
    peak_data = detect_peak_hours([{"timestamp": t.isoformat(), "metric_type": "ping_rtt", "value": v}
                                    for t, v in pings])
    current_hour = datetime.now().hour
    next_hour = (current_hour + 1) % 24
    
    # Check if next hour is historically bad
    peak_hours = [p['hour'] for p in peak_data.get('peak_hours', [])]
    
    risk = "low"
    reason = f"Trend suggests ~{predicted_ping:.0f}ms avg latency"
    
    if predicted_ping > 80 or next_hour in peak_hours:
        risk = "high"
        reason = f"Rising trend + historically poor at {next_hour}:00"
    elif predicted_ping > 40 or slope > 1:
        risk = "medium"
        reason = f"Moderate upward trend ({slope:.1f}ms per interval)"
    
    return {
        "predicted_avg_ping": round(max(predicted_ping, 0), 1),
        "risk_level": risk,
        "reason": reason,
        "trend_slope": round(slope, 3),
        "next_hour": next_hour
    }


def build_forensic_timeline(metrics: list, incidents: list) -> list:
    """Build a unified timeline combining metrics and incidents for forensic analysis.
    
    Returns a sorted list of events with type, timestamp, and details.
    Useful for investigating what happened before/during/after an incident.
    """
    timeline = []
    
    # Add incidents
    for inc in incidents:
        timeline.append({
            "timestamp": inc.get("timestamp"),
            "event_type": "incident",
            "severity": inc.get("severity"),
            "title": inc.get("incident_type"),
            "details": inc.get("description"),
        })
    
    # Add significant metric changes (> 2 std dev from mean)
    if HAS_NUMPY:
        by_type = {}
        for m in metrics:
            mt = m.get('metric_type')
            if mt not in by_type:
                by_type[mt] = []
            by_type[mt].append(m)
        
        for mt, ms in by_type.items():
            values = [m['value'] for m in ms if m.get('value') is not None]
            if len(values) < 10:
                continue
            mean = np.mean(values)
            std = np.std(values)
            if std == 0:
                continue
            
            for m in ms:
                if m.get('value') is not None:
                    z_score = abs((m['value'] - mean) / std)
                    if z_score > 2:
                        timeline.append({
                            "timestamp": m.get("timestamp"),
                            "event_type": "anomaly",
                            "severity": "WARNING" if z_score < 3 else "CRITICAL",
                            "title": f"Anomalous {mt}",
                            "details": f"Value {m['value']:.1f} is {z_score:.1f}σ from mean ({mean:.1f})",
                        })
    
    # Sort by timestamp
    timeline.sort(key=lambda x: x.get("timestamp", ""))
    return timeline
