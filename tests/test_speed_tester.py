"""Tests for speed tester collector — Official Ookla CLI."""

import json
import pytest
from unittest.mock import patch, MagicMock
from collector.speed_tester import ookla_speed_test, _find_speedtest_binary


@pytest.mark.asyncio
async def test_ookla_speed_test_structure():
    """Test Ookla speed test returns proper structure from CLI JSON output."""
    mock_output = json.dumps({
        "type": "result",
        "ping": {"jitter": 1.5, "latency": 25.3},
        "download": {"bandwidth": 11_500_000},  # 92 Mbps
        "upload": {"bandwidth": 6_250_000},      # 50 Mbps
        "packetLoss": 0,
        "server": {"name": "Test ISP", "id": 1234, "location": "TestCity"},
        "result": {"url": "https://www.speedtest.net/result/c/test123"},
    })

    mock_proc = MagicMock()
    mock_proc.returncode = 0
    mock_proc.stdout = mock_output
    mock_proc.stderr = ""

    with patch("collector.speed_tester._find_speedtest_binary", return_value="/usr/local/bin/speedtest"), \
         patch("subprocess.run", return_value=mock_proc):
        result = await ookla_speed_test()

    assert result["download_speed_mbps"] == pytest.approx(92.0, abs=0.1)
    assert result["upload_speed_mbps"] == pytest.approx(50.0, abs=0.1)
    assert result["ping_ms"] == 25.3
    assert result["jitter_ms"] == 1.5
    assert result["packet_loss"] == 0
    assert result["server"] == "Test ISP"
    assert result["server_id"] == 1234
    assert result["result_url"] == "https://www.speedtest.net/result/c/test123"


@pytest.mark.asyncio
async def test_ookla_speed_test_error_handling():
    """Test Ookla speed test returns error dict on failure."""
    mock_proc = MagicMock()
    mock_proc.returncode = 1
    mock_proc.stdout = ""
    mock_proc.stderr = "ConfigurationError: Unable to connect"

    with patch("collector.speed_tester._find_speedtest_binary", return_value="/usr/local/bin/speedtest"), \
         patch("subprocess.run", return_value=mock_proc):
        result = await ookla_speed_test()

    assert result["download_speed_mbps"] is None
    assert result["upload_speed_mbps"] is None
    assert result["ping_ms"] is None
    assert "error" in result


@pytest.mark.asyncio
async def test_ookla_binary_not_found():
    """Test graceful handling when speedtest binary is not installed."""
    with patch("collector.speed_tester._find_speedtest_binary", return_value=None):
        result = await ookla_speed_test()

    assert result["download_speed_mbps"] is None
    assert "not found" in result["error"]
