# WiFi Doctor — Roadmap & Issue Tracker

> Last updated: April 2026

## Overview

WiFi Doctor is a local network monitoring tool that runs on your machine, continuously collects metrics (ping, speed, DNS, WiFi signal, packet loss, jitter, bufferbloat), detects incidents, and grades your connection quality with A–F scores. All data stays on your machine in a local SQLite database.

---

## Current Status: v0.7 — Feature-Complete, Pre-Hardening

All core monitoring, analysis, and dashboard features are implemented and functional. The application collects data from 8+ collectors, renders 8+ interactive charts, detects 7 types of incidents, and generates self-contained HTML reports.

---

## Phase 1: Critical Fixes (Pre-GitHub)

### Security (fix before any public push)

| ID | Issue | File(s) | Status |
|----|-------|---------|--------|
| S1 | VPS credentials in git history (`config.yaml`) | git history `69446ac`+ | Pending |
| S2 | XSS via innerHTML — 12+ locations inject raw API data | `dashboard.js` | Pending |
| S3 | XSS in report generator (f-string HTML, no auto-escape) | `reports/generator.py:87-108` | Pending |
| S4 | TLS verification disabled on LibreSpeed connections | `librespeed_tester.py:51,156` | Pending |
| S5 | SQL injection pattern (f-string in WHERE clause) | `routes.py:291-292` | Pending |
| S6 | Upload endpoint: no file type validation, leaks server path | `routes.py:440-456` | Pending |

### Bugs Breaking Core Functionality

| ID | Issue | File(s) | Status |
|----|-------|---------|--------|
| B1 | No logging configured — errors silently swallowed | `main.py` | Pending |
| B2 | No error handling in scheduled functions — job dies silently | `main.py:133-264` | Pending |
| B3 | Duplicate job firing on startup (APScheduler + staggered tasks) | `main.py` + `scheduler.py` | Pending |
| B4 | `numpy` missing from `requirements.txt` — analytics silently degrade | `requirements.txt` | Pending |
| B5 | `get_connection()` runs `create_schema()` on every call | `storage/models.py:161` | Pending |
| B6 | Report chart time labels are garbage (wrong substring) | `reports/generator.py:55-58` | Pending |
| B7 | `fill_between` misaligned with plot x-axis | `reports/generator.py:60` | Pending |
| B8 | Session comparison direction inverted for speed metrics | `analytics/analytics.py:360-366` | Pending |
| B9 | Outage detection misses 100% packet loss (only checks `None`) | `incident_detector.py:42-63` | Pending |
| B10 | `modeler.py` hardcodes `plan_speed = 100` | `modeler.py:46` | Pending |

---

## Phase 2: High-Priority Fixes

### API & Data Quality

| ID | Issue | File(s) | Status |
|----|-------|---------|--------|
| H1 | No CORS configuration | `routes.py` | Pending |
| H2 | No authentication on any endpoint | `routes.py` | Pending |
| H3 | WebSocket has no origin validation | `routes.py:234-245` | Pending |
| H4 | Unbounded memory growth in `allMetricsByTarget` | `dashboard.js:843-844` | Pending |
| H5 | Unbounded WebSocket reconnect (no max retry) | `dashboard.js:859-862` | Pending |
| H6 | Chart.js instance leak in `updateStatusCards` | `dashboard.js:553-599` | Pending |
| H7 | `session_id: str` should be `int` | `traffic_monitor.py:94`, `device_scanner.py:667` | Pending |
| H8 | Per-row commits on device/traffic inserts (slow) | `storage/models.py:383,413,435` | Pending |
| H9 | Report `detect_incidents()` has no `plan_mbps` | `reports/generator.py:285` | Pending |
| H10 | Streaming quality score ignores Ookla data | `scorer.py:49` | Pending |

---

## Phase 3: Medium-Priority Code Quality

| ID | Issue | File(s) | Status |
|----|-------|---------|--------|
| M1 | `app.state.db_conn` is dead state (never read) | `main.py:410` | Pending |
| M2 | LibreSpeed upload not parallelized | `librespeed_tester.py:133-193` | Pending |
| M3 | `detect_incidents` no within-call deduplication | `incident_detector.py:157-195` | Pending |
| M4 | `scheduler.shutdown(wait=False)` can lose in-progress writes | `scheduler.py:26` | Pending |
| M5 | WiFi mapper in-memory only (lost on restart) | `wifi_mapper.py:48-79` | Pending |
| M6 | `setTimeRange` ignores chart key (applies globally) | `dashboard.js:809-815` | Pending |
| M7 | `document.write` CDN fallbacks in index.html | `index.html:576-578` | Pending |
| M8 | Windows gateway parsing may match header line | `ping_monitor.py:109-113` | Pending |
| M9 | `p95` percentile calculation off by one | `analytics/analytics.py:39` | Pending |
| M10 | `INCIDENT_RULES` module-level constant is dead code | `incident_detector.py:154` | Pending |

---

## Phase 4: Missing Features (CLAUDE.md Spec)

| ID | Feature | Description | Status |
|----|---------|-------------|--------|
| F1 | Session rename | Inline editable session names anywhere in UI | Not implemented |
| F2 | Session resume | Resume INCOMPLETE sessions after crash | Not implemented |
| F3 | Session compare UI | Visual side-by-side comparison of two sessions | Not implemented |
| F4 | Auto-report on stop | Generate HTML report when session is stopped | Not implemented |
| F5 | Light/dark theme toggle | CSS custom properties for theme switching | Not implemented |
| F6 | `sessions.js` | Dedicated session management frontend module | Not created |
| F7 | CDN offline fallback files | Local Chart.js vendor copies don't exist | Not created |

---

## Phase 5: Test Coverage Gaps

These modules have no dedicated tests:

| Module | What's untested |
|--------|-----------------|
| `collector/device_scanner.py` | ARP scanning, OUI lookup, hostname resolution |
| `collector/traffic_monitor.py` | Bandwidth sampling, top connections |
| `collector/wifi_mapper.py` | Floor plan signal mapping |
| `analysis/modeler.py` | Health score computation, trend analysis |
| `alerts/notifier.py` | Actual email/Telegram dispatch |
| `reports/generator.py` | Chart rendering correctness |
| `storage/models.py` | `store_incident`, `store_device`, `store_traffic_sample` |
| `api/routes.py` | `/api/devices`, traffic, WiFi map, session compare endpoints |

---

## Phase 6: Autonomous ISP Contact Agent

### Vision

An always-on background agent that monitors your network health and automatically contacts your ISP's customer care when problems are detected. No more "the internet works when the technician visits but breaks when they leave."

### How It Works

```
[WiFi Doctor Collectors]
        ↓
[Incident Detector] → [Agent Diagnoses Root Cause]
        ↓                       ↓
[Agent Decides Action]    [Builds Evidence Package]
        ↓                       ↓
[Contacts ISP via Email/Chat]
        ↓
[Monitors Conversation] → [Takes Follow-up Steps]
        ↓
[Knowledge Base] ← Learns from every interaction
```

### Capabilities

1. **Autonomous Diagnosis**
   - Correlates incidents across metrics (ping spikes + packet loss + speed drop = likely ISP congestion)
   - Builds evidence packages with charts, timestamps, and duration data
   - Classifies issues: ISP-side, local network, WiFi, or device-specific

2. **ISP Communication**
   - Given email access, can monitor and respond to ISP customer care conversations
   - Pre-configured templates for common Indian ISPs:
     - **Jio** — `care@jio.com`, 1800-889-9999
     - **BSNL** — `complaints@bsnl.co.in`, 1800-180-1503
     - **Airtel** — `121@airtel.com`, 121
     - **ACT Fibernet** — `help@actcorp.in`, 9121212121
     - **Tata Play Fiber** — `fibercare@tataplay.com`, 1800-121-4111
     - **Hathway** — `customercare@hathway.net`, 9845123456
   - Sends structured complaint emails with evidence attachments
   - Monitors replies and sends follow-ups if issue persists

3. **Knowledge Base**
   - Builds a local database of network behavior patterns over time
   - Learns which issues recur, at what times, with which ISP responses
   - Uses past resolutions to speed up future complaints
   - Tracks ISP response times and resolution patterns

4. **Escalation Strategy**
   - Level 1: Automated email to customer care with evidence
   - Level 2: Follow-up with additional data if no response in 24h
   - Level 3: Draft consumer forum complaint (India: NCH portal, TRAI grievance)
   - Level 4: Generate formal report for legal/regulatory escalation

### Implementation Plan

| Step | Description | Prerequisites |
|------|-------------|---------------|
| 1 | Agent framework with background loop | Phases 1–3 complete |
| 2 | Email integration (IMAP read + SMTP send) | App password setup |
| 3 | ISP template system with provider configs | ISP contact database |
| 4 | Evidence package generator (charts + data) | Report generator working |
| 5 | Conversation monitor and responder | Email integration |
| 6 | Knowledge base (SQLite tables) | DB schema migration |
| 7 | Agent dashboard tab in UI | Frontend work |

---

## Phase 7: Advanced Network Monitoring & Security

### Network Monitoring Enhancements

| Feature | Description |
|---------|-------------|
| **Bandwidth per device** | Track which devices consume the most bandwidth |
| **DNS query logging** | Log all DNS queries for debugging and security |
| **mDNS/Bonjour discovery** | Find services on local network (printers, AirPlay, etc.) |
| **UPnP/NAT-PMP mapping** | Show which devices have open ports |
| **Network topology map** | Auto-discover and visualize network layout |
| **SSL/TLS certificate monitoring** | Warn about expired or misconfigured certs |
| **Latency heatmap** | Visual heatmap of latency by time-of-day and day-of-week |
| **Connection quality timeline** | Historical timeline of connection quality changes |

### Security & Threat Detection

| Feature | Description |
|---------|-------------|
| **Rogue AP detection** | Warn if unknown access points appear on your network |
| **ARP spoofing detection** | Detect man-in-the-middle attacks on local network |
| **DNS hijacking detection** | Verify DNS responses match expected resolvers |
| **Port scan detection** | Alert on unusual port scanning activity |
| **IoT device profiling** | Identify and categorize IoT devices, flag suspicious ones |
| **Network anomaly ML** | Use statistical models to detect unusual traffic patterns |
| **WiFi deauth detection** | Detect deauthentication attacks on your network |
| **VPN leak testing** | Verify VPN is not leaking DNS or IP information |

### Agent Enhancements

These features give the autonomous agent more data to work with:

| Enhancement | Benefit to Agent |
|-------------|------------------|
| Bandwidth per device | Can tell ISP "device X gets only Y Mbps while plan is Z" |
| DNS query logging | Can detect and report DNS hijacking to ISP |
| Rogue AP detection | Can rule out local interference as cause |
| ARP spoofing detection | Can diagnose "intermittent" issues as security attacks |
| Network topology | Can explain exact network path to ISP support |
| SSL cert monitoring | Can detect MITM by ISP (yes, some ISPs do this) |

---

## Git History Cleanup Checklist

- [ ] Install `git-filter-repo` (`brew install git-filter-repo`)
- [ ] Replace VPS credentials in all history
- [ ] `git rm --cached config.yaml` (untrack despite .gitignore)
- [ ] Add missing `.gitignore` entries (`*.base64`, `Screenshot*`, `.claude/`, `docs/`)
- [ ] Rotate nginx Basic Auth password on VPS (`43.205.76.228`)
- [ ] Force push clean history to GitHub
- [ ] Verify no secrets remain: `git log --all -p -S "90a274dd"`

---

## Architecture (Current)

```
[Scheduler] → [Collectors] → [SQLite DB]
                             ↓
                       [Incident Detector]
                             ↓
                      [FastAPI WebSocket] → [Browser Dashboard]
                             ↓
                      [Report Generator] → [HTML Reports]
```

## Architecture (Planned — with Agent)

```
[Scheduler] → [Collectors] → [SQLite DB] → [Knowledge Base]
                             ↓                      ↓
                       [Incident Detector]    [Pattern Learning]
                             ↓                      ↓
                       [Autonomous Agent] ← [Evidence Builder]
                             ↓
                    [ISP Communication Layer]
                    ↙                    ↘
              [Email]              [Chat/Portal]
                ↓                       ↓
          [Conversation Monitor & Responder]
```
