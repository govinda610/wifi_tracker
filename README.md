# WiFi Doctor

> "The internet works perfectly when the technician visits. But the moment they leave..."

Every single time. WiFi Doctor exists because your ISP doesn't believe you when you say the connection drops every evening at 8 PM, or that speeds crawl to 10% of what you're paying for during peak hours. This tool collects the evidence they can't argue with.

## What It Does

WiFi Doctor runs on your machine (Mac, Windows, or Linux) and continuously monitors your internet connection. It measures everything your ISP doesn't want you to measure — and generates reports they can't ignore.

**Continuous Monitoring:**
- Ping latency and jitter to multiple targets (Google DNS, Cloudflare, your router)
- Download and upload speeds via Ookla (the same engine as speedtest.net) + LibreSpeed
- DNS resolution time and failure rates across multiple resolvers
- Packet loss percentage
- Bufferbloat (latency under load)
- WiFi signal strength (RSSI, channel, band)
- Network device discovery (who's on your network)
- Bandwidth usage per interface

**Automatic Incident Detection:**
- Complete internet outages
- Packet loss spikes (>2% WARNING, >10% CRITICAL)
- Speed drops below 30% of your plan
- High latency (>150ms sustained)
- Jitter spikes (>40ms)
- DNS failures
- Bufferbloat

**Connection Quality Grading (A–F):**
- Online Gaming — weighted for low ping and jitter
- Video Calls — weighted for stable upload and low jitter
- Streaming — weighted for consistent download speed
- General Browsing — weighted for DNS and HTTP latency

**HTML Reports:**
- Self-contained single-file reports with embedded charts
- Shareable proof of connection problems
- Timestamped evidence of exactly when things went wrong

## Screenshots

<table>
  <tr>
    <td><strong>Metrics Dashboard</strong></td>
  </tr>
  <tr>
    <td>
      <img src="docs/screenshot1.png" alt="WiFi Doctor Dashboard" width="100%">
    </td>
  </tr>
  <tr>
    <td>
      <img src="docs/screenshot2.png" alt="WiFi Doctor Dashboard" width="100%">
    </td>
  </tr>
  <tr>
    <td>
      <img src="docs/screenshot3.png" alt="WiFi Doctor Dashboard" width="100%">
    </td>
  </tr>
</table>

<details>
<summary>View full-size screenshots</summary>

![Dashboard Screenshot 1](docs/screenshot1.png)
![Dashboard Screenshot 2](docs/screenshot2.png)
![Dashboard Screenshot 3](docs/screenshot3.png)

</details>

## Dashboard

8 interactive charts with real-time WebSocket updates:
- Ping latency (multi-target)
- Download speed (CDN + Ookla overlay)
- Upload speed
- Packet loss
- DNS resolution time
- Jitter
- WiFi signal strength
- Bufferbloat delta

Plus health gauges, incident timeline, device list, analytics (peak hours, anomaly detection, predictions), and a WiFi signal mapper.

## Quick Start

```bash
# Clone
git clone https://github.com/govinda610/wifi_tracker.git
cd wifi_tracker

# Setup
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Install Ookla speedtest CLI (recommended)
brew tap teamookla/speedtest && brew install speedtest

# Configure
cp config.example.yaml config.yaml
# Edit config.yaml with your plan speeds and preferences

# Run
python main.py
```

Opens a dashboard at `http://127.0.0.1:8080`.

## Architecture

```
[Scheduler] → [Collectors] → [SQLite DB]
                             ↓
                       [Incident Detector]
                             ↓
                      [FastAPI WebSocket] → [Browser Dashboard]
                             ↓
                      [Report Generator] → [HTML Reports]
```

- **Backend**: Python 3.11+ (async), FastAPI, SQLite (WAL mode)
- **Frontend**: Vanilla JavaScript + Chart.js (zero build step)
- **Speed Tests**: Ookla CLI (ground truth) + LibreSpeed (high-frequency trends)
- **Database**: Local SQLite — all data stays on your machine

## Tech Stack

| Component | Technology |
|-----------|------------|
| Backend | Python 3.11+, FastAPI, Uvicorn |
| Database | SQLite with WAL mode |
| Charts | Chart.js with real-time WebSocket updates |
| Speed Tests | Ookla CLI, LibreSpeed (self-hosted) |
| Ping | icmplib (raw ICMP) |
| HTTP | httpx (async) |
| Scheduling | APScheduler (AsyncIOScheduler) |
| Reports | Matplotlib + Jinja2 |

## Project Structure

```
wifi_tracker/
├── main.py                    # Entry point
├── config.example.yaml        # Configuration template
├── requirements.txt
├── collector/                 # Network monitoring modules
│   ├── ping_monitor.py       # Multi-target ICMP ping
│   ├── speed_tester.py       # Ookla CLI speed test
│   ├── librespeed_tester.py  # LibreSpeed download/upload
│   ├── dns_monitor.py        # DNS resolution monitoring
│   ├── bufferbloat.py        # Latency under load
│   ├── traceroute.py         # Path analysis
│   ├── wifi_info.py          # WiFi signal info
│   ├── device_scanner.py     # ARP device discovery
│   ├── traffic_monitor.py    # Bandwidth monitoring
│   └── wifi_mapper.py        # Floor plan signal mapping
├── storage/                   # Database layer
│   └── models.py             # SQLite schema and queries
├── analysis/                  # Business logic
│   ├── scorer.py             # A–F quality grading
│   ├── incident_detector.py  # Threshold-based incident detection
│   ├── analytics.py          # Stats, patterns, correlations
│   └── modeler.py            # Health score, predictions, trends
├── api/                       # FastAPI routes
│   └── routes.py             # REST + WebSocket endpoints
├── alerts/                    # Notification system
│   └── notifier.py           # Email + Telegram alerts
├── reports/                   # Report generation
│   └── generator.py          # Self-contained HTML reports
└── web/                       # Frontend
    ├── index.html
    └── assets/
        ├── dashboard.js
        └── style.css
```

## Configuration

Copy `config.example.yaml` to `config.yaml` and customize:

- **Monitoring intervals**: How often each collector runs
- **Plan speeds**: Your advertised download/upload speeds (for grading)
- **Ping/DNS targets**: Which servers to monitor
- **Alert thresholds**: When to trigger incidents
- **Alert channels**: Email and/or Telegram (optional)
- **Server**: Host, port, auto-open browser

## Why This Exists

India's broadband market has a problem. ISPs advertise "100 Mbps unlimited" but deliver wildly inconsistent speeds. Customer care asks you to restart your router. The technician visits during peak hours when (coincidentally) the connection works fine. You're stuck in a loop.

WiFi Doctor breaks that loop by:
1. **Continuously recording** your connection quality 24/7
2. **Automatically detecting** outages, speed drops, and packet loss
3. **Generating reports** with timestamps, charts, and evidence
4. **Grading your connection** against what you're paying for

When you call your ISP, you don't say "the internet is slow." You say "on April 8th between 7:30 PM and 11:45 PM, my download speed was 8.3 Mbps — 91.7% below my 100 Mbps plan. Packet loss was 4.2%. This pattern has occurred 14 times in the last 30 days."

That's a very different conversation.

## Running Tests

```bash
pytest tests/ -v
```

## Roadmap

See [ROADMAP.md](ROADMAP.md) for the full issue tracker and planned features, including:
- Autonomous ISP contact agent that contacts customer care for you
- Network security and threat detection
- Rogue AP detection, ARP spoofing detection
- Knowledge base for long-term network learning

## License

MIT
