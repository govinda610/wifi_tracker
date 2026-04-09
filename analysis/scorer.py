"""Quality scoring system - A-F grades per use case."""

from typing import Dict, Any, List, Optional
from storage.models import get_session_metrics


# Quality score categories with weighted metrics and thresholds
SCORE_CATEGORIES = {
    "online_gaming": {
        "label": "Online Gaming",
        "metrics": ["ping_rtt", "jitter", "packet_loss"],
        "weights": [0.4, 0.4, 0.2],
        "thresholds": {
            "A": {"ping": 30, "jitter": 5, "loss": 0.1},
            "B": {"ping": 60, "jitter": 15, "loss": 0.5},
            "C": {"ping": 100, "jitter": 30, "loss": 1.0},
            "D": {"ping": 150, "jitter": 50, "loss": 3.0},
            "F": {},
        },
        "grade_explanation": {
            "A": "Excellent for gaming. Low ping and stable connection.",
            "B": "Good for most games. Minor lag may occur rarely.",
            "C": "Playable but expect occasional rubber-banding.",
            "D": "Frequent lag spikes. Competitive gaming not recommended.",
            "F": "Gaming not viable on this connection right now.",
        },
    },
    "video_calls": {
        "label": "Video Calls (Teams/Zoom)",
        "metrics": ["jitter", "packet_loss", "upload_speed_cdn"],
        "weights": [0.45, 0.35, 0.20],
        "thresholds": {
            "A": {"jitter": 10, "loss": 0.1, "upload": 5},
            "B": {"jitter": 20, "loss": 0.5, "upload": 3},
            "C": {"jitter": 40, "loss": 1.5, "upload": 1.5},
            "D": {"jitter": 80, "loss": 3.0, "upload": 0.5},
            "F": {},
        },
        "grade_explanation": {
            "A": "Excellent for HD video calls. Stable and clear.",
            "B": "Good for most calls. Rare minor glitches possible.",
            "C": "Calls work but expect occasional freezing or audio drops.",
            "D": "Frequent video lag. Audio-only calls recommended.",
            "F": "Video calls not viable. Connection too unstable.",
        },
    },
    "streaming": {
        "label": "Streaming (Netflix/YouTube)",
        "metrics": ["download_speed_cdn", "bufferbloat_delta", "packet_loss"],
        "weights": [0.5, 0.3, 0.2],
        "thresholds": {
            "A": {"download": 25, "bloat": 5, "loss": 0.1},
            "B": {"download": 15, "bloat": 20, "loss": 0.5},
            "C": {"download": 8, "bloat": 40, "loss": 1.0},
            "D": {"download": 4, "bloat": 80, "loss": 2.0},
            "F": {},
        },
        "grade_explanation": {
            "A": "Smooth 4K streaming with no buffering.",
            "B": "1080p streaming comfortable. 4K may occasionally buffer.",
            "C": "720p reliable. Higher quality may stutter.",
            "D": "Frequent buffering. Standard definition only.",
            "F": "Streaming not viable on this connection right now.",
        },
    },
    "general_browsing": {
        "label": "General Browsing",
        "metrics": ["dns_resolution_time", "ping_rtt", "packet_loss"],
        "weights": [0.4, 0.4, 0.2],
        "thresholds": {
            "A": {"dns": 20, "ping": 50, "loss": 0.1},
            "B": {"dns": 50, "ping": 100, "loss": 0.5},
            "C": {"dns": 100, "ping": 200, "loss": 1.0},
            "D": {"dns": 200, "ping": 300, "loss": 3.0},
            "F": {},
        },
        "grade_explanation": {
            "A": "Snappy browsing. DNS and pages load instantly.",
            "B": "Good browsing experience. Occasional slowdowns.",
            "C": "Noticeable delays. Pages take longer to load.",
            "D": "Frequent timeouts. Browsing is frustrating.",
            "F": "Browsing barely works. DNS failures common.",
        },
    },
}


# Map metric_type from our collectors to threshold key names used in configs
METRIC_TO_THRESHOLD_KEY = {
    "ping_rtt": "ping",
    "jitter": "jitter",
    "packet_loss": "loss",
    "download_speed_cdn": "download",
    "download_speed_ookla": "download",
    "upload_speed_ookla": "upload",
    "upload_speed_cdn": "upload",
    "bufferbloat_delta": "bloat",
    "dns_resolution_time": "dns",
}


def _get_metric_average(metrics: List[Dict[str, Any]], metric_type: str) -> Optional[float]:
    """Get average value for a metric type from a list of metrics."""
    values = [m["value"] for m in metrics if m["metric_type"] == metric_type and m.get("value") is not None]
    if not values:
        return None
    return sum(values) / len(values)


# Metrics where higher values are better (speeds, utilization)
HIGHER_IS_BETTER = {"download", "upload"}


def _score_single_metric(avg_value: float, threshold_key: str, thresholds: Dict) -> str:
    """Score a single metric against thresholds, returning a grade A-F.

    For "lower is better" metrics (ping, jitter, loss, dns, bloat):
      grade A if avg_value <= threshold
    For "higher is better" metrics (download, upload):
      grade A if avg_value >= threshold
    """
    higher = threshold_key in HIGHER_IS_BETTER
    for grade in ["A", "B", "C", "D"]:
        grade_thresholds = thresholds.get(grade, {})
        if not grade_thresholds:
            continue
        threshold_val = grade_thresholds.get(threshold_key)
        if threshold_val is None:
            continue
        if higher:
            if avg_value >= threshold_val:
                return grade
        else:
            if avg_value <= threshold_val:
                return grade
    return "F"


def calculate_grade(
    category: str,
    metrics: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Calculate A-F quality grade for a use case.

    Args:
        category: One of 'online_gaming', 'video_calls', 'streaming', 'general_browsing'
        metrics: List of metric dicts from the session

    Returns:
        Dict with grade (A-F), label, explanation, and scores per metric
    """
    config = SCORE_CATEGORIES.get(category)
    if not config:
        return {"grade": "N/A", "label": category, "explanation": "Category not configured"}

    thresholds = config["thresholds"]
    category_metric_types = config["metrics"]

    scores = {}
    explanations = {}

    for metric_type in category_metric_types:
        avg_value = _get_metric_average(metrics, metric_type)
        threshold_key = METRIC_TO_THRESHOLD_KEY.get(metric_type, metric_type)

        if avg_value is None:
            scores[metric_type] = None
            explanations[metric_type] = "No data available"
            continue

        grade = _score_single_metric(avg_value, threshold_key, thresholds)
        scores[metric_type] = grade
        explanations[metric_type] = f"{avg_value:.1f} {metric_type}"

    # If all scores are None (no data at all), return N/A
    if all(v is None for v in scores.values()):
        return {
            "category": config["label"],
            "grade": "N/A",
            "explanation": "No data available for this category",
            "scores": scores,
            "explanations": explanations,
        }

    # Calculate overall grade (worst individual grade determines overall)
    grade_rank = {"A": 0, "B": 1, "C": 2, "D": 3, "F": 4}
    valid_grades = [g for g in scores.values() if g is not None]
    overall_grade = max(valid_grades, key=lambda g: grade_rank.get(g, 4)) if valid_grades else "F"

    explanation = config["grade_explanation"].get(overall_grade, "No data available")

    return {
        "category": config["label"],
        "grade": overall_grade,
        "explanation": explanation,
        "scores": scores,
        "explanations": explanations,
    }


def calculate_all_grades(metrics: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Calculate grades for all categories.

    Args:
        metrics: List of metric dicts from the session

    Returns:
        Dict mapping category name to grade result
    """
    return {
        category: calculate_grade(category, metrics)
        for category in SCORE_CATEGORIES
    }


def get_session_scores(conn, session_id: int) -> Dict[str, Dict[str, Any]]:
    """Get quality scores for a session from database.

    Args:
        conn: SQLite connection object
        session_id: Session ID

    Returns:
        Dict mapping category name to grade result
    """
    metrics = get_session_metrics(conn, session_id)
    return calculate_all_grades(metrics)
