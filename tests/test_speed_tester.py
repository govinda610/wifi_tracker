"""Tests for speed tester collector."""

import pytest
from unittest.mock import patch, MagicMock
from collector.speed_tester import ookla_speed_test


@pytest.mark.asyncio
async def test_ookla_speed_test_structure():
    """Test Ookla speed test returns proper structure."""
    mock_speedtest = MagicMock()

    # Configure the Speedtest instance
    mock_instance = mock_speedtest.Speedtest.return_value

    # get_best_server returns the chosen server
    mock_instance.get_best_server.return_value = None

    # download/upload return raw bytes-per-second values
    mock_instance.download.return_value = 100_500_000  # ~100.5 Mbps
    mock_instance.upload.return_value = 50_200_000  # ~50.2 Mbps

    # results attributes
    mock_instance.results.ping = 15.5
    mock_instance.results.server = {"sponsor": "Test ISP", "id": 1234}

    with patch.dict("sys.modules", {"speedtest": mock_speedtest}):
        result = await ookla_speed_test(rotate_servers=False)

    assert "download_speed_mbps" in result
    assert "upload_speed_mbps" in result
    assert "ping_ms" in result
    assert result["download_speed_mbps"] == pytest.approx(100.5, abs=0.01)
    assert result["upload_speed_mbps"] == pytest.approx(50.2, abs=0.01)
    assert result["ping_ms"] == 15.5
    assert result["server"] == "Test ISP"
    assert result["server_id"] == 1234
    assert result["jitter_ms"] is None


@pytest.mark.asyncio
async def test_ookla_speed_test_error_handling():
    """Test Ookla speed test returns error dict on failure."""
    mock_speedtest = MagicMock()
    mock_speedtest.Speedtest.side_effect = Exception("Network unavailable")

    with patch.dict("sys.modules", {"speedtest": mock_speedtest}):
        result = await ookla_speed_test(rotate_servers=False)

    assert result["download_speed_mbps"] is None
    assert result["upload_speed_mbps"] is None
    assert result["ping_ms"] is None
    assert result["server"] is None
    assert "error" in result
    assert "Network unavailable" in result["error"]
