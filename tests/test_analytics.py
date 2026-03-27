"""Tests for analytics engine - statistics, patterns, correlations, anomalies."""

import pytest
from analysis.analytics import (
    compute_statistics,
    get_metric_stats,
    get_full_stats,
    detect_patterns,
    compute_correlations,
    detect_anomalies,
    compare_sessions,
    generate_forensic_summary,
    _pearson_correlation,
)


class TestStatistics:
    def test_basic_statistics(self):
        """Test compute_statistics with simple values."""
        result = compute_statistics([10, 20, 30, 40, 50])
        assert result["count"] == 5
        assert result["mean"] == 30.0
        assert result["median"] == 30.0
        assert result["min"] == 10.0
        assert result["max"] == 50.0

    def test_empty_values(self):
        """Test compute_statistics with empty list."""
        result = compute_statistics([])
        assert result["count"] == 0
        assert result["mean"] is None

    def test_single_value(self):
        """Test compute_statistics with one value."""
        result = compute_statistics([42.0])
        assert result["count"] == 1
        assert result["mean"] == 42.0
        assert result["std"] == 0.0

    def test_percentiles(self):
        """Test p95 and p99 calculation."""
        values = list(range(1, 101))  # 1..100
        result = compute_statistics(values)
        assert result["p95"] >= 90
        assert result["p99"] >= 95

    def test_get_metric_stats(self):
        """Test get_metric_stats filters correctly."""
        metrics = [
            {"metric_type": "ping_rtt", "target": "8.8.8.8", "value": 20.0},
            {"metric_type": "ping_rtt", "target": "1.1.1.1", "value": 25.0},
            {"metric_type": "packet_loss", "target": "8.8.8.8", "value": 0.5},
        ]
        stats = get_metric_stats(metrics, "ping_rtt")
        assert stats["count"] == 2
        assert stats["mean"] == 22.5

    def test_get_full_stats(self):
        """Test get_full_stats covers all types."""
        metrics = [
            {"metric_type": "ping_rtt", "target": "8.8.8.8", "value": 20.0},
            {"metric_type": "packet_loss", "target": "8.8.8.8", "value": 0.5},
        ]
        stats = get_full_stats(metrics)
        assert "ping_rtt" in stats
        assert "packet_loss" in stats


class TestPatternDetection:
    def test_detect_increasing_trend(self):
        """Test detection of worsening trend."""
        metrics = [
            {"metric_type": "ping_rtt", "target": "8.8.8.8", "value": float(10 + i * 5)}
            for i in range(20)
        ]
        patterns = detect_patterns(metrics)
        trend_patterns = [p for p in patterns if p["type"] == "TREND"]
        assert len(trend_patterns) > 0
        assert trend_patterns[0]["direction"] == "increasing"

    def test_no_trend_with_stable_data(self):
        """Test no trend detected with stable data."""
        metrics = [
            {"metric_type": "ping_rtt", "target": "8.8.8.8", "value": 20.0 + (i % 3)}
            for i in range(20)
        ]
        patterns = detect_patterns(metrics)
        trend_patterns = [p for p in patterns if p["type"] == "TREND"]
        assert len(trend_patterns) == 0

    def test_detect_spikes(self):
        """Test spike detection."""
        # Normal values with occasional spikes
        values = [20.0] * 10 + [100.0] + [20.0] * 10
        metrics = [
            {"metric_type": "ping_rtt", "target": "8.8.8.8", "value": v}
            for v in values
        ]
        patterns = detect_patterns(metrics)
        spike_patterns = [p for p in patterns if p["type"] == "SPIKES"]
        assert len(spike_patterns) > 0

    def test_insufficient_data(self):
        """Test no patterns with too few data points."""
        metrics = [
            {"metric_type": "ping_rtt", "target": "8.8.8.8", "value": 20.0},
            {"metric_type": "ping_rtt", "target": "8.8.8.8", "value": 25.0},
        ]
        patterns = detect_patterns(metrics)
        assert len(patterns) == 0


class TestCorrelations:
    def test_positive_correlation(self):
        """Test detection of positive correlation."""
        # Create correlated metrics: latency and packet loss increase together
        metrics = []
        for i in range(20):
            val = float(i * 5)
            metrics.append({"metric_type": "ping_rtt", "target": "8.8.8.8", "value": val})
            metrics.append({"metric_type": "packet_loss", "target": "8.8.8.8", "value": val * 0.1})

        corrs = compute_correlations(metrics)
        # Should find correlation between ping_rtt and packet_loss
        assert len(corrs) > 0
        assert corrs[0]["direction"] == "positive"

    def test_no_correlation_with_few_points(self):
        """Test no correlation with insufficient data."""
        metrics = [
            {"metric_type": "ping_rtt", "target": "8.8.8.8", "value": 20.0},
            {"metric_type": "packet_loss", "target": "8.8.8.8", "value": 0.5},
        ]
        corrs = compute_correlations(metrics)
        assert len(corrs) == 0

    def test_pearson_calculation(self):
        """Test Pearson correlation coefficient directly."""
        # Perfect positive correlation
        assert _pearson_correlation([1, 2, 3, 4, 5], [2, 4, 6, 8, 10]) > 0.99
        # Perfect negative correlation
        assert _pearson_correlation([1, 2, 3, 4, 5], [10, 8, 6, 4, 2]) < -0.99


class TestAnomalies:
    def test_detect_anomaly(self):
        """Test detection of anomalous values."""
        # Normal values around 20, with one spike at 200
        values = [20.0] * 20 + [200.0] + [20.0] * 10
        metrics = [
            {"metric_type": "ping_rtt", "target": "8.8.8.8", "value": v, "timestamp": f"2026-01-01T{i:02d}:00:00"}
            for i, v in enumerate(values)
        ]
        anomalies = detect_anomalies(metrics)
        assert len(anomalies) > 0
        assert any(a["value"] == 200.0 for a in anomalies)

    def test_no_anomalies_stable(self):
        """Test no anomalies with stable data."""
        metrics = [
            {"metric_type": "ping_rtt", "target": "8.8.8.8", "value": 20.0 + (i % 2), "timestamp": "2026-01-01"}
            for i in range(20)
        ]
        anomalies = detect_anomalies(metrics)
        assert len(anomalies) == 0

    def test_anomaly_z_score(self):
        """Test that anomalies have z_score > 2.5."""
        values = [20.0] * 20 + [500.0]
        metrics = [
            {"metric_type": "ping_rtt", "target": "8.8.8.8", "value": v, "timestamp": "2026-01-01"}
            for v in values
        ]
        anomalies = detect_anomalies(metrics)
        for a in anomalies:
            assert a["z_score"] > 2.5


class TestSessionComparison:
    def test_compare_sessions_basic(self):
        """Test basic session comparison."""
        metrics_a = [
            {"metric_type": "ping_rtt", "target": "8.8.8.8", "value": 20.0},
        ]
        metrics_b = [
            {"metric_type": "ping_rtt", "target": "8.8.8.8", "value": 40.0},
        ]
        result = compare_sessions(metrics_a, metrics_b)
        assert "ping_rtt" in result
        assert result["ping_rtt"]["change_pct"] == 100.0  # Doubled
        assert result["ping_rtt"]["direction"] == "worse"

    def test_compare_sessions_improvement(self):
        """Test session improvement detection."""
        metrics_a = [
            {"metric_type": "packet_loss", "target": "8.8.8.8", "value": 5.0},
        ]
        metrics_b = [
            {"metric_type": "packet_loss", "target": "8.8.8.8", "value": 1.0},
        ]
        result = compare_sessions(metrics_a, metrics_b)
        assert result["packet_loss"]["direction"] == "better"

    def test_compare_sessions_no_overlap(self):
        """Test comparison with no overlapping metric types."""
        metrics_a = [
            {"metric_type": "ping_rtt", "target": "8.8.8.8", "value": 20.0},
        ]
        metrics_b = [
            {"metric_type": "packet_loss", "target": "8.8.8.8", "value": 1.0},
        ]
        result = compare_sessions(metrics_a, metrics_b)
        assert "ping_rtt" in result
        assert result["ping_rtt"]["direction"] == "no_data_b"


class TestForensicSummary:
    def test_forensic_summary_structure(self):
        """Test forensic summary has all expected keys."""
        metrics = [
            {"metric_type": "ping_rtt", "target": "8.8.8.8", "value": 20.0 + i, "timestamp": "2026-01-01"}
            for i in range(10)
        ]
        summary = generate_forensic_summary(metrics)
        assert "statistics" in summary
        assert "patterns" in summary
        assert "correlations" in summary
        assert "anomalies" in summary
        assert "anomaly_count" in summary
        assert "pattern_count" in summary

    def test_forensic_summary_from_db(self, db_conn):
        """Test forensic summary using database data."""
        from storage.models import create_session, insert_metric
        session_id = create_session(db_conn, "Forensic Test")
        for i in range(15):
            insert_metric(db_conn, session_id, "ping_rtt", "8.8.8.8", 20.0 + i, "ms")
            insert_metric(db_conn, session_id, "packet_loss", "8.8.8.8", 0.1 * i, "%")

        from storage.models import get_session_metrics
        metrics = get_session_metrics(db_conn, session_id)
        summary = generate_forensic_summary(metrics)
        assert "ping_rtt" in summary["statistics"]
        assert "packet_loss" in summary["statistics"]
