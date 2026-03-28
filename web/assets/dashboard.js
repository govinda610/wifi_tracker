// WiFi Doctor Dashboard - Main JavaScript

let currentSessionId = null;
let metricsByTarget = {};
let websocket = null;
let pingChart = null;

// ==================== Initialization ====================
document.addEventListener('DOMContentLoaded', () => {
    initializeChart();
    setupEventListeners();
    setupTabs();
    setupMobileMenu();
    loadSession();
    connectWebSocket();
});

// ==================== Tab Navigation ====================
function setupTabs() {
    document.querySelectorAll('.nav-item').forEach(item => {
        item.addEventListener('click', (e) => {
            e.preventDefault();
            // Remove active from all nav items
            document.querySelectorAll('.nav-item').forEach(n => n.classList.remove('active'));
            // Remove active from all tab panes
            document.querySelectorAll('.tab-pane').forEach(p => p.classList.remove('active'));
            
            // Activate clicked item
            item.classList.add('active');
            const tabId = 'tab-' + item.dataset.tab;
            document.getElementById(tabId).classList.add('active');
            
            // Update breadcrumb
            const breadcrumb = document.getElementById('breadcrumbPage');
            if (breadcrumb) breadcrumb.textContent = item.querySelector('.nav-text').textContent;
            
            // Close mobile sidebar
            document.getElementById('sidebar').classList.remove('open');
            document.getElementById('sidebarOverlay').classList.remove('active');
            
            // Trigger tab-specific loads
            onTabSwitch(item.dataset.tab);
        });
    });
}

function setupMobileMenu() {
    const menuToggle = document.getElementById('menuToggle');
    const sidebar = document.getElementById('sidebar');
    const overlay = document.getElementById('sidebarOverlay');

    if (menuToggle && sidebar && overlay) {
        menuToggle.addEventListener('click', () => {
            sidebar.classList.toggle('open');
            overlay.classList.toggle('active');
        });

        overlay.addEventListener('click', () => {
            sidebar.classList.remove('open');
            overlay.classList.remove('active');
        });
    }
}

function onTabSwitch(tabName) {
    if (!currentSessionId && tabName !== 'history') return;
    
    if (tabName === 'quality') loadQualityScores();
    if (tabName === 'incidents') loadIncidents();
    if (tabName === 'analytics') loadAnalytics();
    if (tabName === 'history') loadHistory();
}

// ==================== Chart.js ====================
function initializeChart() {
    const ctx = document.getElementById('pingChart').getContext('2d');
    pingChart = new Chart(ctx, {
        type: 'line',
        data: { labels: [], datasets: [] },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            animation: { duration: 0 },
            scales: {
                x: {
                    display: true,
                    ticks: { color: '#888', maxTicksLimit: 10 },
                    grid: { color: '#2a2a4a' }
                },
                y: {
                    display: true,
                    title: { display: true, text: 'ms', color: '#888' },
                    ticks: { color: '#888' },
                    grid: { color: '#2a2a4a' }
                }
            },
            plugins: {
                legend: { labels: { color: '#e8e8e8' } }
            }
        }
    });
}

function updateChart() {
    const targets = Object.keys(metricsByTarget);
    if (targets.length === 0) {
        pingChart.data.labels = [];
        pingChart.data.datasets = [];
        pingChart.update();
        return;
    }

    const firstTarget = targets[0];
    const timestamps = metricsByTarget[firstTarget].map(m => {
        const d = new Date(m.timestamp);
        return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
    });

    const colors = ['#4fc3f7', '#81c784', '#ffb74d', '#e57373', '#ba68c8'];
    const datasets = targets.map((target, index) => {
        const values = metricsByTarget[target]
            .filter(m => m.metric_type === 'ping_rtt')
            .map(m => m.value);
        return {
            label: target,
            data: values,
            borderColor: colors[index % colors.length],
            backgroundColor: colors[index % colors.length] + '20',
            borderWidth: 1.5,
            tension: 0.3,
            pointRadius: 1,
            fill: true,
        };
    });

    pingChart.data.labels = timestamps;
    pingChart.data.datasets = datasets;
    pingChart.update();
}

// ==================== Status Cards ====================
function updateStatusCards() {
    const container = document.getElementById('statusCards');
    const targets = Object.keys(metricsByTarget);

    if (targets.length === 0) {
        container.innerHTML = `
            <div class="status-card skeleton-card">
                <div class="skeleton" style="width:60%;height:12px;margin-bottom:12px"></div>
                <div class="skeleton" style="width:40%;height:28px;margin-bottom:8px"></div>
                <div class="skeleton" style="width:80%;height:10px"></div>
            </div>`.repeat(4);
        return;
    }

    let cards = '';
    targets.forEach(target => {
        const pings = metricsByTarget[target].filter(m => m.metric_type === 'ping_rtt');
        const loss = metricsByTarget[target].filter(m => m.metric_type === 'packet_loss');
        const jitter = metricsByTarget[target].filter(m => m.metric_type === 'jitter');

        const latestPing = pings.length > 0 ? pings[pings.length - 1].value : null;
        const latestLoss = loss.length > 0 ? loss[loss.length - 1].value : null;
        const latestJitter = jitter.length > 0 ? jitter[jitter.length - 1].value : null;

        const pingClass = latestPing === null ? '' : latestPing < 30 ? 'status-value-good' : latestPing < 100 ? 'status-value-warn' : 'status-value-bad';

        cards += `
            <div class="status-card">
                <div class="status-label">${target}</div>
                <div class="status-value ${pingClass}">${latestPing !== null ? latestPing.toFixed(1) : '--'} <span style="font-size:12px;font-weight:400;color:var(--text-muted)">ms</span></div>
                <div class="status-card-footer">
                    Loss: ${latestLoss !== null ? latestLoss.toFixed(1) : '--'}% | Jitter: ${latestJitter !== null ? latestJitter.toFixed(1) : '--'}ms
                </div>
            </div>`;
    });

    // Add speed card if we have speed data
    const allMetrics = Object.values(metricsByTarget).flat();
    const speedMetrics = allMetrics.filter(m => m.metric_type === 'download_speed_cdn');
    if (speedMetrics.length > 0) {
        const latestSpeed = speedMetrics[speedMetrics.length - 1].value;
        cards += `
            <div class="status-card" style="border-left-color: var(--accent-secondary)">
                <div class="status-label">Download Speed</div>
                <div class="status-value status-value-good">${latestSpeed.toFixed(1)} <span style="font-size:12px;font-weight:400;color:var(--text-muted)">Mbps</span></div>
                <div class="status-card-footer">CDN micro-test</div>
            </div>`;
    }

    // Add WiFi info card
    const wifiMetrics = allMetrics.filter(m => m.metric_type === 'wifi_rssi');
    if (wifiMetrics.length > 0) {
        const rssi = wifiMetrics[wifiMetrics.length - 1].value;
        const quality = rssi > -50 ? 'Excellent' : rssi > -60 ? 'Good' : rssi > -70 ? 'Fair' : 'Poor';
        const qualityClass = rssi > -60 ? 'status-value-good' : rssi > -70 ? 'status-value-warn' : 'status-value-bad';
        
        cards += `
            <div class="status-card" style="border-left-color: var(--accent-tertiary)">
                <div class="status-label">WiFi Signal</div>
                <div class="status-value ${qualityClass}">${rssi} <span style="font-size:12px;font-weight:400;color:var(--text-muted)">dBm</span></div>
                <div class="status-card-footer">${quality}</div>
            </div>`;
    }

    container.innerHTML = cards;
}

// ==================== Stats Row ====================
function updateStats() {
    const allPings = [], allLoss = [], allJitter = [], allSpeed = [];
    Object.values(metricsByTarget).forEach(metrics => {
        metrics.forEach(m => {
            if (m.metric_type === 'ping_rtt' && m.value !== null) allPings.push(m.value);
            if (m.metric_type === 'packet_loss' && m.value !== null) allLoss.push(m.value);
            if (m.metric_type === 'jitter' && m.value !== null) allJitter.push(m.value);
            if (m.metric_type === 'download_speed_cdn' && m.value !== null) allSpeed.push(m.value);
        });
    });

    const setVal = (id, val, unit) => {
        const el = document.getElementById(id);
        if (el) el.textContent = val !== null ? val + ' ' + unit : '--';
    };

    if (allPings.length > 0) {
        setVal('minLatency', Math.min(...allPings).toFixed(1), 'ms');
        setVal('maxLatency', Math.max(...allPings).toFixed(1), 'ms');
        setVal('avgLatency', (allPings.reduce((a, b) => a + b, 0) / allPings.length).toFixed(1), 'ms');
    }
    if (allLoss.length > 0) {
        setVal('packetLoss', (allLoss.reduce((a, b) => a + b, 0) / allLoss.length).toFixed(2), '%');
    }
    if (allJitter.length > 0) {
        setVal('avgJitter', (allJitter.reduce((a, b) => a + b, 0) / allJitter.length).toFixed(1), 'ms');
    }
    if (allSpeed.length > 0) {
        setVal('avgSpeed', (allSpeed.reduce((a, b) => a + b, 0) / allSpeed.length).toFixed(1), 'Mbps');
    }
}

// ==================== Session Management ====================
async function loadSession() {
    try {
        const resp = await fetch('/api/sessions');
        const sessions = await resp.json();

        if (sessions.length > 0) {
            const latest = sessions[0];
            if (latest.status === 'RUNNING') {
                currentSessionId = latest.id;
                document.getElementById('sessionName').textContent = latest.name;
                document.getElementById('sessionBadge').textContent = 'RUNNING';
                document.getElementById('sessionBadge').classList.add('running');
                document.getElementById('startBtn').disabled = true;
                document.getElementById('stopBtn').disabled = false;
                await loadMetrics();
                return;
            }
        }
        document.getElementById('sessionBadge').textContent = 'STOPPED';
        document.getElementById('sessionBadge').classList.remove('running');
        loadHistory();
    } catch (e) {
        console.error('Error loading session:', e);
    }
}

async function startNewSession() {
    try {
        const resp = await fetch('/api/sessions', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({})
        });
        const session = await resp.json();
        currentSessionId = session.id;
        document.getElementById('sessionName').textContent = session.name;
        document.getElementById('sessionBadge').textContent = 'RUNNING';
        document.getElementById('sessionBadge').classList.add('running');
        document.getElementById('startBtn').disabled = true;
        document.getElementById('stopBtn').disabled = false;
        metricsByTarget = {};
        await loadMetrics();
    } catch (e) {
        console.error('Error starting session:', e);
    }
}

async function stopSession() {
    if (!currentSessionId) return;
    try {
        await fetch(`/api/sessions/${currentSessionId}/stop`, { method: 'POST' });
        document.getElementById('startBtn').disabled = false;
        document.getElementById('stopBtn').disabled = true;
        document.getElementById('sessionBadge').textContent = 'STOPPED';
        document.getElementById('sessionBadge').classList.remove('running');
    } catch (e) {
        console.error('Error stopping session:', e);
    }
}

async function loadMetrics() {
    if (!currentSessionId) return;
    try {
        const resp = await fetch(`/api/sessions/${currentSessionId}/metrics`);
        const metrics = await resp.json();
        metricsByTarget = {};
        metrics.forEach(m => {
            const key = m.target;
            if (!metricsByTarget[key]) metricsByTarget[key] = [];
            metricsByTarget[key].push(m);
        });
        // Keep last 100 per target
        Object.keys(metricsByTarget).forEach(k => {
            if (metricsByTarget[k].length > 100) metricsByTarget[k] = metricsByTarget[k].slice(-100);
        });
        updateChart();
        updateStatusCards();
        updateStats();
    } catch (e) {
        console.error('Error loading metrics:', e);
    }
}

// ==================== Event Listeners ====================
function setupEventListeners() {
    document.getElementById('startBtn').addEventListener('click', async () => {
        await startNewSession();
    });
    document.getElementById('stopBtn').addEventListener('click', async () => {
        await stopSession();
    });
    document.getElementById('reportBtn').addEventListener('click', () => {
        if (currentSessionId) {
            window.open(`/api/sessions/${currentSessionId}/report`, '_blank');
        }
    });
}

// ==================== WebSocket ====================
function connectWebSocket() {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${protocol}//${window.location.host}/ws/live`;
    websocket = new WebSocket(wsUrl);

    websocket.onmessage = (event) => {
        const data = JSON.parse(event.data);

        if (data.type === 'metrics_update' && data.session_id === currentSessionId) {
            data.metrics.forEach(metric => {
                const key = metric.target;
                if (!metricsByTarget[key]) metricsByTarget[key] = [];
                metricsByTarget[key].push(metric);
            });
            Object.keys(metricsByTarget).forEach(k => {
                if (metricsByTarget[k].length > 100) metricsByTarget[k] = metricsByTarget[k].slice(-100);
            });
            updateChart();
            updateStatusCards();
            updateStats();
        }

        if (data.type === 'incident') {
            showIncidentBanner(data.incident);
        }
    };

    websocket.onclose = () => {
        setTimeout(connectWebSocket, 5000);
    };
}

// ==================== Incident Banner ====================
function showIncidentBanner(incident) {
    const banner = document.getElementById('incidentBanner');
    const icon = document.getElementById('incidentIcon');
    const msg = document.getElementById('incidentMessage');

    const icons = { CRITICAL: '🔴', WARNING: '🟡', INFO: 'ℹ️' };
    icon.textContent = icons[incident.severity] || '⚠️';
    msg.textContent = `${incident.type}: ${incident.description}`;

    banner.classList.add('card-incident');
    banner.style.display = 'block';
    setTimeout(() => { 
        banner.style.display = 'none'; 
        banner.classList.remove('card-incident');
    }, 30000);
}

// ==================== Quality Scores ====================
async function loadQualityScores() {
    if (!currentSessionId) return;
    try {
        const resp = await fetch(`/api/sessions/${currentSessionId}/scores`);
        const data = await resp.json();
        const scores = data.scores;
        const grid = document.getElementById('gradesGrid');

        grid.innerHTML = Object.entries(scores).map(([key, result]) => {
            const grade = result.grade || 'N/A';
            return `
                <div class="grade-card" onclick="showScoreDetails('${key}')">
                    <div class="grade-label">${result.category || key}</div>
                    <div class="grade-badge grade-${grade}">${grade}</div>
                    <div class="grade-explanation">${result.explanation || ''}</div>
                </div>`;
        }).join('');
    } catch (e) {
        console.error('Error loading scores:', e);
    }
}

async function showScoreDetails(category) {
    if (!currentSessionId) return;
    try {
        const resp = await fetch(`/api/sessions/${currentSessionId}/grade/${category}`);
        const data = await resp.json();
        const result = data.result;
        const container = document.getElementById('scoreDetails');

        if (result.scores) {
            let html = '';
            Object.entries(result.scores).forEach(([metric, grade]) => {
                const explanation = result.explanations ? result.explanations[metric] : '';
                html += `
                    <div class="score-metric">
                        <span class="score-metric-label">${metric}</span>
                        <span class="score-metric-value" style="color:${gradeColor(grade)}">${grade || 'N/A'} ${explanation}</span>
                    </div>`;
            });
            container.innerHTML = html;
        } else {
            container.innerHTML = '<p class="placeholder-text">No data available</p>';
        }
    } catch (e) {
        console.error('Error loading grade details:', e);
    }
}

function gradeColor(grade) {
    const colors = { A: '#4caf50', B: '#8bc34a', C: '#ff9800', D: '#ff5722', F: '#f44336' };
    return colors[grade] || '#888';
}

// ==================== Incidents ====================
async function loadIncidents() {
    if (!currentSessionId) return;
    try {
        const resp = await fetch(`/api/sessions/${currentSessionId}/incidents`);
        const data = await resp.json();
        const incidents = data.incidents;
        const list = document.getElementById('incidentsList');
        const count = document.getElementById('incidentCount');

        count.textContent = incidents.length;

        if (incidents.length === 0) {
            list.innerHTML = '<p class="placeholder-text">No incidents detected</p>';
            return;
        }

        const severityColors = { CRITICAL: '#f44336', WARNING: '#ff9800', INFO: '#2196f3' };
        list.innerHTML = incidents.map(inc => `
            <div class="incident-item">
                <div>
                    <span style="color:${severityColors[inc.severity] || '#888'};font-weight:600">${inc.severity}</span>
                    <strong>${inc.type}</strong>
                </div>
                <div style="color:#888;font-size:13px">${inc.description}</div>
                <div style="color:#555;font-size:11px">${inc.timestamp || ''}</div>
            </div>`).join('');
    } catch (e) {
        console.error('Error loading incidents:', e);
    }
}

// ==================== Analytics ====================
async function loadAnalytics() {
    if (!currentSessionId) return;
    try {
        const [statsResp, patternsResp, anomaliesResp, corrsResp] = await Promise.all([
            fetch(`/api/sessions/${currentSessionId}/analytics/stats`),
            fetch(`/api/sessions/${currentSessionId}/analytics/patterns`),
            fetch(`/api/sessions/${currentSessionId}/analytics/anomalies`),
            fetch(`/api/sessions/${currentSessionId}/analytics/correlations`),
        ]);

        const statsData = await statsResp.json();
        const patternsData = await patternsResp.json();
        const anomaliesData = await anomaliesResp.json();
        const corrsData = await corrsResp.json();

        renderStatsTable(statsData.statistics);
        renderPatterns(patternsData.patterns);
        renderAnomalies(anomaliesData.anomalies);
        renderCorrelations(corrsData.correlations);
    } catch (e) {
        console.error('Error loading analytics:', e);
    }
}

function renderStatsTable(statistics) {
    const container = document.getElementById('statsTable');
    if (!statistics || Object.keys(statistics).length === 0) {
        container.innerHTML = '<p class="placeholder-text">Not enough data</p>';
        return;
    }

    let html = '<table style="width:100%;border-collapse:collapse;font-size:13px">';
    html += '<tr style="border-bottom:1px solid #2a2a4a"><th style="text-align:left;padding:8px;color:#888">Metric</th><th style="text-align:right;padding:8px;color:#888">Mean</th><th style="text-align:right;padding:8px;color:#888">Median</th><th style="text-align:right;padding:8px;color:#888">Std</th><th style="text-align:right;padding:8px;color:#888">Min</th><th style="text-align:right;padding:8px;color:#888">Max</th><th style="text-align:right;padding:8px;color:#888">P95</th></tr>';

    Object.entries(statistics).forEach(([type, stats]) => {
        if (!stats.mean) return;
        html += `<tr style="border-bottom:1px solid #1a1a3a">
            <td style="padding:8px">${type}</td>
            <td style="text-align:right;padding:8px">${stats.mean}</td>
            <td style="text-align:right;padding:8px">${stats.median}</td>
            <td style="text-align:right;padding:8px">${stats.std}</td>
            <td style="text-align:right;padding:8px">${stats.min}</td>
            <td style="text-align:right;padding:8px">${stats.max}</td>
            <td style="text-align:right;padding:8px">${stats.p95}</td>
        </tr>`;
    });

    html += '</table>';
    container.innerHTML = html;
}

function renderPatterns(patterns) {
    const container = document.getElementById('patternsList');
    if (!patterns || patterns.length === 0) {
        container.innerHTML = '<p class="placeholder-text">No patterns detected</p>';
        return;
    }
    container.innerHTML = patterns.map(p => `
        <div class="finding-item pattern">
            <div class="finding-title">${p.type} in ${p.metric_type}</div>
            <div class="finding-desc">${p.description}</div>
        </div>`).join('');
}

function renderAnomalies(anomalies) {
    const container = document.getElementById('anomaliesList');
    if (!anomalies || anomalies.length === 0) {
        container.innerHTML = '<p class="placeholder-text">No anomalies detected</p>';
        return;
    }
    container.innerHTML = anomalies.map(a => `
        <div class="finding-item anomaly">
            <div class="finding-title">${a.metric_type}: ${a.value} (z=${a.z_score})</div>
            <div class="finding-desc">Expected range: ${a.expected_range} | ${a.timestamp}</div>
        </div>`).join('');
}

function renderCorrelations(correlations) {
    const container = document.getElementById('correlationsList');
    if (!correlations || correlations.length === 0) {
        container.innerHTML = '<p class="placeholder-text">No significant correlations found</p>';
        return;
    }
    container.innerHTML = correlations.map(c => `
        <div class="finding-item correlation">
            <div class="finding-title">${c.metric_a} <-> ${c.metric_b} (${c.correlation})</div>
            <div class="finding-desc">${c.description}</div>
        </div>`).join('');
}

// ==================== History ====================
async function loadHistory() {
    try {
        const resp = await fetch('/api/sessions');
        const sessions = await resp.json();
        const container = document.getElementById('sessionsList');

        if (sessions.length === 0) {
            container.innerHTML = '<p class="placeholder-text">No sessions yet</p>';
            return;
        }

        container.innerHTML = sessions.map(s => `
            <div class="session-item" onclick="viewSession(${s.id})">
                <div>
                    <div class="session-item-name">${s.name}</div>
                    <div class="session-item-time">${s.started_at}${s.ended_at ? ' -> ' + s.ended_at : ''}</div>
                </div>
                <span class="session-item-status ${s.status}">${s.status}</span>
            </div>`).join('');
    } catch (e) {
        console.error('Error loading history:', e);
    }
}

async function viewSession(sessionId) {
    currentSessionId = sessionId;
    metricsByTarget = {};
    await loadMetrics();
    onTabSwitch('overview');

    // Switch to overview tab in UI
    document.querySelectorAll('.nav-item').forEach(t => t.classList.remove('active'));
    document.querySelectorAll('.tab-pane').forEach(p => p.classList.remove('active'));
    const overviewNav = document.querySelector('[data-tab="overview"]');
    overviewNav.classList.add('active');
    document.getElementById('tab-overview').classList.add('active');
    
    // Update breadcrumb
    const breadcrumb = document.getElementById('breadcrumbPage');
    if (breadcrumb) breadcrumb.textContent = 'Overview';
}

// ==================== Tab Content Loading ====================
// Tab content is now loaded via onTabSwitch called from setupTabs
