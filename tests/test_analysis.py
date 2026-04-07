"""Tests for analysis (incident detection, quality scoring) and alerts."""

import pytest
import os
import time

from analysis.incident_detector import detect_incidents, build_incident_rules

INCIDENT_RULES = build_incident_rules()
from analysis.scorer import calculate_grade, calculate_all_grades, SCORE_CATEGORIES


# ==================== Incident Detection ====================
class TestIncidentDetection:
    def test_detect_outage(self):
        """Test outage detection when all targets fail."""
        metrics = [
            {"metric_type": "ping_rtt", "target": "8.8.8.8", "value": None},
            {"metric_type": "ping_rtt", "target": "8.8.8.8", "value": None},
            {"metric_type": "ping_rtt", "target": "8.8.8.8", "value": None},
            {"metric_type": "ping_rtt", "target": "1.1.1.1", "value": None},
            {"metric_type": "ping_rtt", "target": "1.1.1.1", "value": None},
            {"metric_type": "ping_rtt", "target": "1.1.1.1", "value": None},
        ]
        incidents = detect_incidents(metrics)
        assert any(i["type"] == "OUTAGE" for i in incidents)
        assert any(i["target"] == "All Targets" for i in incidents)

    def test_detect_packet_loss_warning(self):
        """Test packet loss warning at 2-10%."""
        metrics = [
            {"metric_type": "packet_loss", "target": "8.8.8.8", "value": 5.0},
        ]
        incidents = detect_incidents(metrics)
        assert any(i["type"] == "PACKET_LOSS_SPIKE" for i in incidents)
        assert any(i.get("target") == "8.8.8.8" for i in incidents)

    def test_detect_high_latency(self):
        """Test high latency detection (requires 2 consecutive)."""
        metrics = [
            {"metric_type": "ping_rtt", "target": "8.8.8.8", "value": 200.0},
            {"metric_type": "ping_rtt", "target": "8.8.8.8", "value": 200.0},
        ]
        incidents = detect_incidents(metrics)
        assert any(i["type"] == "HIGH_LATENCY" for i in incidents)
        assert any(i.get("target") == "8.8.8.8" for i in incidents)

    def test_detect_bufferbloat(self):
        """Test bufferbloat detection."""
        metrics = [
            {"metric_type": "bufferbloat_delta", "target": "Bufferbloat", "value": 50.0},
        ]
        incidents = detect_incidents(metrics)
        assert any(i["type"] == "BUFFERBLOAT" for i in incidents)

    def test_no_incidents_when_ok(self):
        """Test no incidents when metrics are normal."""
        metrics = [
            {"metric_type": "ping_rtt", "target": "8.8.8.8", "value": 20.0},
            {"metric_type": "packet_loss", "target": "8.8.8.8", "value": 0.0},
            {"metric_type": "jitter", "target": "8.8.8.8", "value": 2.0},
        ]
        incidents = detect_incidents(metrics)
        assert len(incidents) == 0

    def test_high_latency_requires_consecutive(self):
        """Single high-latency reading should NOT trigger."""
        metrics = [
            {"metric_type": "ping_rtt", "target": "8.8.8.8", "value": 200.0},
        ]
        incidents = detect_incidents(metrics)
        assert not any(i["type"] == "HIGH_LATENCY" for i in incidents)

    def test_speed_drop_requires_consecutive(self):
        """Single low-speed reading should NOT trigger SPEED_DROP."""
        metrics = [
            {"metric_type": "download_speed_cdn", "target": "CDN", "value": 10.0},
        ]
        incidents = detect_incidents(metrics, plan_mbps=100.0)
        assert not any(i["type"] == "SPEED_DROP" for i in incidents)

    def test_configurable_thresholds(self):
        """Custom thresholds override defaults."""
        metrics = [
            {"metric_type": "ping_rtt", "target": "8.8.8.8", "value": 120.0},
            {"metric_type": "ping_rtt", "target": "8.8.8.8", "value": 120.0},
        ]
        incidents_default = detect_incidents(metrics)
        assert not any(i["type"] == "HIGH_LATENCY" for i in incidents_default)

        incidents_custom = detect_incidents(metrics, thresholds={"ping_ms": 100.0})
        assert any(i["type"] == "HIGH_LATENCY" for i in incidents_custom)


# ==================== Quality Scoring ====================
class TestQualityScoring:
    def test_gaming_grade_a(self):
        """Test gaming gets A with good metrics."""
        metrics = [
            {"metric_type": "ping_rtt", "target": "8.8.8.8", "value": 20.0},
            {"metric_type": "jitter", "target": "8.8.8.8", "value": 3.0},
            {"metric_type": "packet_loss", "target": "8.8.8.8", "value": 0.0},
        ]
        result = calculate_grade("online_gaming", metrics)
        assert result["grade"] == "A"

    def test_gaming_grade_f(self):
        """Test gaming gets F with bad metrics."""
        metrics = [
            {"metric_type": "ping_rtt", "target": "8.8.8.8", "value": 300.0},
            {"metric_type": "jitter", "target": "8.8.8.8", "value": 100.0},
            {"metric_type": "packet_loss", "target": "8.8.8.8", "value": 10.0},
        ]
        result = calculate_grade("online_gaming", metrics)
        assert result["grade"] == "F"

    def test_gaming_grade_no_data(self):
        """Test grade with no metrics returns N/A."""
        result = calculate_grade("online_gaming", [])
        assert result["grade"] == "N/A"

    def test_all_categories(self):
        """Test all four categories are scored."""
        metrics = [
            {"metric_type": "ping_rtt", "target": "8.8.8.8", "value": 25.0},
            {"metric_type": "jitter", "target": "8.8.8.8", "value": 5.0},
            {"metric_type": "packet_loss", "target": "8.8.8.8", "value": 0.5},
        ]
        results = calculate_all_grades(metrics)
        assert len(results) == 4
        assert all(isinstance(v, dict) for v in results.values())

    def test_streaming_grade(self):
        """Test streaming grade with download speed data."""
        metrics = [
            {"metric_type": "download_speed_cdn", "target": "CDN", "value": 50.0},
            {"metric_type": "bufferbloat_delta", "target": "Bufferbloat", "value": 3.0},
            {"metric_type": "packet_loss", "target": "CDN", "value": 0.0},
        ]
        result = calculate_grade("streaming", metrics)
        assert result["grade"] == "A"

    def test_session_scores_from_db(self, db_conn):
        """Test getting scores from database."""
        from storage.models import create_session, insert_metric
        session_id = create_session(db_conn, "Score Test")
        insert_metric(db_conn, session_id, "ping_rtt", "8.8.8.8", 20.0, "ms")
        insert_metric(db_conn, session_id, "jitter", "8.8.8.8", 3.0, "ms")
        insert_metric(db_conn, session_id, "packet_loss", "8.8.8.8", 0.0, "%")
        from analysis.scorer import get_session_scores
        scores = get_session_scores(db_conn, session_id)
        assert "online_gaming" in scores
        assert scores["online_gaming"]["grade"] == "A"


# ==================== Alert Manager ====================
class TestAlertManager:
    @pytest.mark.asyncio
    async def test_alert_disabled(self):
        """Test alerts don't fire when disabled."""
        from alerts.notifier import AlertManager
        config = {"enabled": False}
        manager = AlertManager(config)
        incident = {"type": "OUTAGE", "severity": "CRITICAL", "description": "test"}
        result = await manager.send_alert(incident)
        assert result is False  # Should not send

    def test_cooldown_prevents_spam(self):
        """Test cooldown prevents duplicate alerts."""
        from alerts.notifier import AlertManager
        config = {"enabled": True}
        manager = AlertManager(config)
        incident = {"type": "OUTAGE", "severity": "CRITICAL", "description": "test"}
        # First alert should be allowed
        assert manager.should_send_alert("OUTAGE")
        # Simulate sending
        manager.last_alert_times["OUTAGE"] = time.time()
        # Second alert should be blocked
        assert not manager.should_send_alert("OUTAGE")
        # After cooldown passes, it should be allowed again
        manager.last_alert_times["OUTAGE"] = time.time() - 400
        assert manager.should_send_alert("OUTAGE")

    def test_incident_rules_structure(self):
        """Test that all incident rules have required fields."""
        for rule in INCIDENT_RULES:
            assert "type" in rule
            assert "severity" in rule
            assert "description" in rule
