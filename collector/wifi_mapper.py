"""WiFi signal mapping for floor plan heatmaps.

Stores RSSI readings at user-defined (x, y) coordinates on a floor plan.
The frontend handles the floor plan image display and click-to-sample UX.
"""

import asyncio
import json
import logging
import subprocess
import sys
from datetime import datetime, timezone

logger = logging.getLogger(__name__)


def get_current_rssi() -> float:
    """Read current WiFi RSSI from the system.
    
    Returns signal strength in dBm, or None if unavailable.
    """
    try:
        if sys.platform == "darwin":
            # macOS: use airport utility
            result = subprocess.run(
                ["/System/Library/PrivateFrameworks/Apple80211.framework/Versions/Current/Resources/airport", "-I"],
                capture_output=True, text=True, timeout=5
            )
            for line in result.stdout.split("\n"):
                if "agrCtlRSSI" in line:
                    return float(line.split(":")[1].strip())
        
        elif sys.platform == "linux":
            result = subprocess.run(
                ["iwconfig"], capture_output=True, text=True, timeout=5
            )
            import re
            match = re.search(r'Signal level=(-?\d+)', result.stdout)
            if match:
                return float(match.group(1))
        
        return None
    except Exception as e:
        logger.debug(f"Could not read RSSI: {e}")
        return None


class WiFiMapper:
    """Manages floor plan signal samples."""
    
    def __init__(self):
        self.floor_plan_path = None
        self.samples = []  # [{"x": float, "y": float, "rssi": float, "timestamp": str}]
    
    def set_floor_plan(self, file_path: str):
        """Set the floor plan image path."""
        self.floor_plan_path = file_path
    
    async def sample_at_location(self, x: float, y: float) -> dict:
        """Take an RSSI reading at the given (x, y) coordinate.
        
        x, y are normalized 0.0-1.0 coordinates on the floor plan image.
        """
        rssi = await asyncio.to_thread(get_current_rssi)
        
        sample = {
            "x": x,
            "y": y,
            "rssi": rssi,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        self.samples.append(sample)
        return sample
    
    def get_samples(self) -> list:
        return self.samples
    
    def clear_samples(self):
        self.samples = []
    
    def export_json(self) -> str:
        return json.dumps({
            "floor_plan": self.floor_plan_path,
            "samples": self.samples,
        })
