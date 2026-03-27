"""Analytics engine - statistical analysis, pattern detection, and forensics."""

from typing import Dict, Any, List, Optional, Tuple
from datetime import datetime, timedelta
import statistics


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

    return {
        "count": n,
        "mean": round(statistics.mean(values), 2),
        "median": round(statistics.median(values), 2),
        "std": round(statistics.stdev(values), 2) if n > 1 else 0.0,
        "min": round(min(values), 2),
        "max": round(max(values), 2),
        "p95": round(sorted_vals[int(n * 0.95)], 2) if n >= 2 else round(sorted_vals[0], 2),
        "p99": round(sorted_vals[min(int(n * 0.99), n - 1)], 2),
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
            comparisons[mt] = {
                "session_a_mean": a_mean,
                "session_b_mean": b_mean,
                "change_pct": round(change_pct, 1),
                "direction": "worse" if change_pct > 0 else "better" if change_pct < 0 else "same",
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
