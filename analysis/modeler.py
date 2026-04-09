"""Advanced statistical modeling for WiFi Doctor."""

try:
    import numpy as np
    HAS_NUMPY = True
except ImportError:
    HAS_NUMPY = False

from datetime import datetime, timedelta
from collections import defaultdict


class NetworkHealthModeler:
    """Produces health scores, trend analysis, and predictions."""
    
    def compute_health_score(self, metrics: list, plan_speed: float = 100.0) -> dict:
        """Compute overall network health as 0-100 score.

        Weighted components:
        - Latency (30%): Score based on avg ping vs thresholds
        - Stability (25%): Score based on jitter + loss
        - Speed (25%): Score based on plan utilization
        - Reliability (20%): Score based on uptime / no outages
        """
        if not metrics:
            return {"score": None, "components": {}, "grade": "N/A"}
        
        # Extract values by type
        pings = [m['value'] for m in metrics if m.get('metric_type') == 'ping_rtt' and m.get('value') is not None]
        losses = [m['value'] for m in metrics if m.get('metric_type') == 'packet_loss' and m.get('value') is not None]
        jitters = [m['value'] for m in metrics if m.get('metric_type') == 'jitter' and m.get('value') is not None]
        speeds = [m['value'] for m in metrics if m.get('metric_type') in ('download_speed_cdn', 'download_speed_ookla') and m.get('value') is not None]
        
        # Latency score (0-100): <20ms=100, 20-50=80, 50-100=60, 100-200=40, >200=20
        avg_ping = sum(pings) / len(pings) if pings else 50
        latency_score = max(0, 100 - (avg_ping - 10) * 1.2) if avg_ping <= 200 else 10
        
        # Stability score: based on jitter and loss
        avg_jitter = sum(jitters) / len(jitters) if jitters else 5
        avg_loss = sum(losses) / len(losses) if losses else 0
        stability_score = max(0, 100 - avg_jitter * 3 - avg_loss * 10)
        
        # Speed score: based on plan utilization
        avg_speed = sum(speeds) / len(speeds) if speeds else 0
        plan_speed = plan_speed if plan_speed else 100.0
        speed_score = min(100, (avg_speed / plan_speed * 100)) if plan_speed > 0 else 50
        
        # Reliability score: % of samples with no loss and valid ping
        total_samples = len(pings)
        good_samples = sum(1 for p in pings if p < 200) + sum(1 for l in losses if l < 1)
        reliability_score = (good_samples / (total_samples + len(losses)) * 100) if (total_samples + len(losses)) > 0 else 50
        
        # Weighted total
        score = (latency_score * 0.30 + stability_score * 0.25 + speed_score * 0.25 + reliability_score * 0.20)
        
        # Grade
        if score >= 90: grade = "A"
        elif score >= 75: grade = "B"
        elif score >= 60: grade = "C"
        elif score >= 40: grade = "D"
        else: grade = "F"
        
        return {
            "score": round(score, 1),
            "grade": grade,
            "components": {
                "latency": round(latency_score, 1),
                "stability": round(stability_score, 1),
                "speed": round(speed_score, 1),
                "reliability": round(reliability_score, 1),
            }
        }
    
    def trend_analysis(self, metrics: list, window_minutes: int = 30) -> dict:
        """Analyze recent trends — is the network getting better or worse?"""
        if not HAS_NUMPY or not metrics:
            return {"trend": "stable", "details": "Insufficient data"}
        
        pings = [(datetime.fromisoformat(m['timestamp']), m['value'])
                 for m in metrics
                 if m.get('metric_type') == 'ping_rtt' and m.get('value') is not None]
        
        if len(pings) < 5:
            return {"trend": "stable", "details": "Not enough data points"}
        
        # Use last N minutes
        cutoff = datetime.now() - timedelta(minutes=window_minutes)
        recent = [(t, v) for t, v in pings if t >= cutoff] or pings[-20:]
        
        values = [v for _, v in recent]
        x = np.arange(len(values))
        slope, _ = np.polyfit(x, values, 1)
        
        if slope > 2:
            trend = "degrading"
        elif slope < -2:
            trend = "improving"
        else:
            trend = "stable"
        
        return {
            "trend": trend,
            "slope_ms_per_sample": round(slope, 2),
            "recent_avg": round(np.mean(values), 1),
            "recent_std": round(np.std(values), 1),
            "sample_count": len(values),
        }
