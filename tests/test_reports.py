"""Tests for report generation."""

import pytest
import os

from storage.models import create_session, insert_metric, get_session_metrics
from reports.generator import generate_report, save_report, _generate_grade_badge, _generate_incident_row


class TestReportGenerator:
    def test_generate_report_returns_html(self, db_conn):
        """Test that generate_report returns valid HTML."""
        session_id = create_session(db_conn, "Test Report Session")
        insert_metric(db_conn, session_id, "ping_rtt", "8.8.8.8", 20.0, "ms")
        insert_metric(db_conn, session_id, "packet_loss", "8.8.8.8", 0.5, "%")

        html = generate_report(db_conn, session_id)

        assert "<!DOCTYPE html>" in html
        assert "WiFi Doctor Report" in html
        assert "Test Report Session" in html
        assert "<html" in html
        assert "</html>" in html

    def test_report_contains_grades(self, db_conn):
        """Test that report contains quality grades."""
        session_id = create_session(db_conn, "Grade Report")
        insert_metric(db_conn, session_id, "ping_rtt", "8.8.8.8", 20.0, "ms")
        insert_metric(db_conn, session_id, "jitter", "8.8.8.8", 3.0, "ms")
        insert_metric(db_conn, session_id, "packet_loss", "8.8.8.8", 0.0, "%")

        html = generate_report(db_conn, session_id)

        assert "Quality Grades" in html
        assert "Online Gaming" in html

    def test_report_contains_charts(self, db_conn):
        """Test that report contains base64 chart images."""
        session_id = create_session(db_conn, "Chart Report")
        # Need multiple data points for charts
        for i in range(5):
            insert_metric(db_conn, session_id, "ping_rtt", "8.8.8.8", 20.0 + i, "ms")
            insert_metric(db_conn, session_id, "packet_loss", "8.8.8.8", 0.1 * i, "%")

        html = generate_report(db_conn, session_id)

        assert "data:image/png;base64," in html

    def test_report_with_no_metrics(self, db_conn):
        """Test report generation with empty session."""
        session_id = create_session(db_conn, "Empty Report")

        html = generate_report(db_conn, session_id)

        assert "<!DOCTYPE html>" in html
        assert "WiFi Doctor Report" in html

    def test_report_with_incidents(self, db_conn):
        """Test that report shows detected incidents."""
        session_id = create_session(db_conn, "Incident Report")
        insert_metric(db_conn, session_id, "ping_rtt", "8.8.8.8", 200.0, "ms")
        insert_metric(db_conn, session_id, "packet_loss", "8.8.8.8", 5.0, "%")

        html = generate_report(db_conn, session_id)

        assert "Incidents" in html

    def test_save_report_creates_file(self, db_conn, tmp_path):
        """Test save_report creates an HTML file."""
        session_id = create_session(db_conn, "File Report")
        insert_metric(db_conn, session_id, "ping_rtt", "8.8.8.8", 20.0, "ms")

        filepath = save_report(db_conn, session_id, output_dir=str(tmp_path))

        assert os.path.exists(filepath)
        assert filepath.endswith(".html")
        with open(filepath) as f:
            content = f.read()
        assert "<!DOCTYPE html>" in content

    def test_generate_report_invalid_session(self, db_conn):
        """Test report generation for non-existent session."""
        with pytest.raises(ValueError, match="not found"):
            generate_report(db_conn, 99999)

    def test_report_session_not_found_via_api(self, db_conn):
        """Test report API returns 404 for invalid session."""
        from fastapi.testclient import TestClient
        from api.routes import app

        client = TestClient(app)
        response = client.get("/api/sessions/99999/report")
        assert response.status_code == 404


class TestReportHelpers:
    def test_grade_badge_colors(self):
        """Test grade badge generation for all grades."""
        for grade in ["A", "B", "C", "D", "F"]:
            badge = _generate_grade_badge(grade)
            assert grade in badge
            assert "background:" in badge

    def test_incident_row_html(self):
        """Test incident row HTML generation."""
        incident = {
            "severity": "CRITICAL",
            "type": "OUTAGE",
            "description": "No internet",
            "timestamp": "2026-01-01T00:00:00",
        }
        html = _generate_incident_row(incident)
        assert "CRITICAL" in html
        assert "OUTAGE" in html
        assert "No internet" in html
        assert "<tr>" in html
