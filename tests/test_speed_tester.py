"""Tests for speed tester collector."""

import pytest
from collector.speed_tester import cdn_speed_test, ookla_speed_test


@pytest.mark.asyncio
async def test_cdn_speed_test_structure():
    """Test CDN speed test returns proper structure."""
    # Use a CDN endpoint that should work
    result = await cdn_speed_test("speed.cloudflare.com", duration_seconds=2.0)

    assert "download_speed_mbps" in result
    assert "bytes_downloaded" in result
    assert "elapsed_seconds" in result
    # Speed should be a positive number or None
    if result["download_speed_mbps"] is not None:
        assert result["download_speed_mbps"] >= 0


