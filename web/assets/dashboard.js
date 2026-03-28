// WiFi Doctor Dashboard - Main JavaScript

let currentSessionId = null;
let metricsByTarget = {};
let websocket = null;
let charts = {};

// Chart color palette (matches CSS variables)
const SERIES_COLORS = ['#38BDF8', '#34D399', '#FBBF24', '#F87171', '#A78BFA', '#FB923C'];

// Chart definitions — each key = one chart instance
const CHART_DEFS = {
    ping: {
        canvasId: 'pingChart',
        metricTypes: ['ping_rtt'],
        multiTarget: true,    // one line per ping target
        yAxisLabel: 'ms',
        color: '#38BDF8',
        gradient: true,
        beginAtZero: false
    },
    downloadSpeed: {
        canvasId: 'downloadSpeedChart',
        metricTypes: ['download_speed_cdn', 'download_speed_ookla'],
        multiTarget: false,
        yAxisLabel: 'Mbps',
        color: '#34D399',
        gradient: true,
        beginAtZero: true,
        planLine: true,
        planKey: 'download_mbps'
    },
    packetLoss: {
        canvasId: 'packetLossChart',
        metricTypes: ['packet_loss'],
        multiTarget: true,
        yAxisLabel: '%',
        color: '#38BDF8',
        gradient: true,
        beginAtZero: true,
        thresholds: [
            { value: 1, color: '#FBBF24', label: 'Warning (1%)' },
            { value: 5, color: '#F87171', label: 'Critical (5%)' }
        ]
    },
    jitter: {
        canvasId: 'jitterChart',
        metricTypes: ['jitter'],
        multiTarget: true,
        yAxisLabel: 'ms',
        color: '#A78BFA',
        gradient: true,
        beginAtZero: true,
        thresholds: [
            { value: 10, color: '#FBBF24', label: 'Warning (10ms)' },
            { value: 40, color: '#F87171', label: 'Critical (40ms)' }
        ]
    },
    uploadSpeed: {
        canvasId: 'uploadSpeedChart',
        metricTypes: ['upload_speed_ookla'],
        multiTarget: false,
        yAxisLabel: 'Mbps',
        color: '#F472B6',
        gradient: true,
        beginAtZero: true,
        planLine: true,
        planKey: 'upload_mbps'
    },
    bufferbloat: {
        canvasId: 'bufferbloatChart',
        metricTypes: ['bufferbloat_idle_ping', 'bufferbloat_loaded_ping'],
        multiTarget: false,
        yAxisLabel: 'ms',
        dualLine: true,
        colors: ['#34D399', '#38BDF8'],
        labels: ['Idle Ping', 'Loaded Ping'],
        fillBetween: true,
        fillColor: 'rgba(248, 113, 113, 0.15)',
        beginAtZero: true
    },
    dns: {
        canvasId: 'dnsChart',
        metricTypes: ['dns_resolution_time'],
        multiTarget: true,
        yAxisLabel: 'ms',
        color: '#FBBF24',
        gradient: true,
        beginAtZero: true
    },
    wifiSignal: {
        canvasId: 'wifiSignalChart',
        metricTypes: ['wifi_rssi'],
        multiTarget: false,
        yAxisLabel: 'dBm',
        color: '#A78BFA',
        gradient: true,
        invertedAxis: true,
        yMin: -100,
        yMax: -20
    },
    bandwidth: {
        canvasId: 'bandwidthChart',
        metricTypes: ['bandwidth_up_mbps', 'bandwidth_down_mbps'],
        multiTarget: false,
        yAxisLabel: 'Mbps',
        dualLine: true,
        colors: ['#F472B6', '#34D399'],
        labels: ['Upload (Mbps)', 'Download (Mbps)'],
        beginAtZero: true
    }
};

// ==================== Initialization ====================
document.addEventListener('DOMContentLoaded', () => {
    initializeAllCharts();
    setupEventListeners();
    setupTabs();
    setupMobileMenu();
    loadSession();
    connectWebSocket();
});

// ==================== Chart.js Plugins ====================
const crosshairPlugin = {
    id: 'crosshair',
    afterDraw(chart, args, options) {
        if (chart.tooltip && chart.tooltip._active && chart.tooltip._active.length) {
            const activePoint = chart.tooltip._active[0];
            const ctx = chart.ctx;
            const x = activePoint.element.x;
            const topY = chart.chartArea.top;
            const bottomY = chart.chartArea.bottom;

            ctx.save();
            ctx.beginPath();
            ctx.moveTo(x, topY);
            ctx.lineTo(x, bottomY);
            ctx.lineWidth = 1;
            ctx.strokeStyle = 'rgba(148, 163, 184, 0.3)';
            ctx.setLineDash([4, 4]);
            ctx.stroke();
            ctx.restore();
        }
    }
};
Chart.register(crosshairPlugin);

// ==================== Chart Factory ====================
function createGradient(ctx, chartArea, color) {
    if (!chartArea) return color;
    const gradient = ctx.createLinearGradient(0, chartArea.top, 0, chartArea.bottom);
    gradient.addColorStop(0, color + '40');  // 25% opacity at top
    gradient.addColorStop(1, color + '00');  // 0% at bottom
    return gradient;
}

function buildChartConfig(def) {
    const config = {
        type: 'line',
        data: { labels: [], datasets: [] },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            animation: { duration: 300, easing: 'easeOutQuart' },
            interaction: { mode: 'index', intersect: false },
            scales: {
                x: {
                    ticks: { color: '#64748B', maxTicksLimit: 8, font: { size: 11 } },
                    grid: { color: 'rgba(148, 163, 184, 0.06)', drawBorder: false }
                },
                y: {
                    beginAtZero: def.beginAtZero || false,
                    ticks: { color: '#64748B', font: { size: 11 } },
                    grid: { color: 'rgba(148, 163, 184, 0.06)', drawBorder: false },
                    title: { display: true, text: def.yAxisLabel, color: '#64748B', font: { size: 11 } }
                }
            },
            plugins: {
                legend: {
                    position: 'bottom',
                    labels: {
                        color: '#94A3B8', usePointStyle: true, pointStyle: 'circle',
                        padding: 20, font: { size: 12 }
                    },
                    onHover: function(event, legendItem, legend) {
                        const chart = legend.chart;
                        chart.data.datasets.forEach((ds, i) => {
                            ds.borderColor = i === legendItem.datasetIndex
                                ? ds._originalColor
                                : ds._originalColor + '40';
                        });
                        chart.update('none');
                    },
                    onLeave: function(event, legendItem, legend) {
                        const chart = legend.chart;
                        chart.data.datasets.forEach(ds => {
                            ds.borderColor = ds._originalColor;
                        });
                        chart.update('none');
                    }
                },
                tooltip: {
                    backgroundColor: '#1E293B',
                    titleColor: '#F1F5F9',
                    bodyColor: '#94A3B8',
                    borderColor: 'rgba(148, 163, 184, 0.15)',
                    borderWidth: 1, cornerRadius: 8, padding: 12,
                    displayColors: true, boxPadding: 4,
                    callbacks: {
                        label: function(context) {
                            return ` ${context.dataset.label}: ${context.parsed.y} ${def.yAxisLabel}`;
                        }
                    }
                }
            }
        }
    };

    if (def.invertedAxis) {
        config.options.scales.y.min = def.yMin;
        config.options.scales.y.max = def.yMax;
    }

    if (def.thresholds) {
        config.options.plugins.annotation = { annotations: {} };
        def.thresholds.forEach((t, i) => {
            config.options.plugins.annotation.annotations[`threshold${i}`] = {
                type: 'line', yMin: t.value, yMax: t.value,
                borderColor: t.color, borderWidth: 1.5, borderDash: [6, 4],
                label: { display: true, content: t.label, position: 'start',
                         backgroundColor: t.color + '30', color: t.color, font: { size: 10 } }
            };
        });
    }

    return config;
}

function initializeAllCharts() {
    Object.entries(CHART_DEFS).forEach(([key, def]) => {
        const canvas = document.getElementById(def.canvasId);
        if (!canvas) return;
        charts[key] = new Chart(canvas.getContext('2d'), buildChartConfig(def));
    });
}

// ==================== Update Logic ====================
function updateAllCharts() {
    const targets = Object.keys(metricsByTarget);
    if (targets.length === 0) return;

    Object.entries(CHART_DEFS).forEach(([key, def]) => {
        const chart = charts[key];
        if (!chart) return;

        let datasets = [];
        let labels = [];

        if (def.multiTarget) {
            datasets = targets.map((target, idx) => {
                const metrics = metricsByTarget[target].filter(m => def.metricTypes.includes(m.metric_type));
                if (idx === 0) labels = metrics.map(m => new Date(m.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }));
                
                const color = SERIES_COLORS[idx % SERIES_COLORS.length];
                return {
                    label: target,
                    data: metrics.map(m => m.value),
                    borderColor: color,
                    _originalColor: color,
                    backgroundColor: def.gradient ? createGradient(chart.ctx, chart.chartArea, color) : color + '20',
                    borderWidth: 2,
                    tension: 0.3,
                    pointRadius: 0,
                    pointHoverRadius: 6,
                    fill: !!def.gradient
                };
            });
        } else if (def.dualLine) {
            const allMetrics = Object.values(metricsByTarget).flat();
            labels = [...new Set(allMetrics.map(m => new Date(m.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })))].slice(-100);
            
            datasets = def.metricTypes.map((type, idx) => {
                const metrics = allMetrics.filter(m => m.metric_type === type).slice(-100);
                const color = def.colors[idx];
                return {
                    label: def.labels[idx],
                    data: metrics.map(m => m.value),
                    borderColor: color,
                    _originalColor: color,
                    borderWidth: 2,
                    tension: 0.3,
                    pointRadius: 0,
                    pointHoverRadius: 6,
                    fill: false
                };
            });
        } else {
            const allMetrics = Object.values(metricsByTarget).flat()
                .filter(m => def.metricTypes.includes(m.metric_type))
                .sort((a, b) => new Date(a.timestamp) - new Date(b.timestamp))
                .slice(-100);
            
            labels = allMetrics.map(m => new Date(m.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }));
            const color = def.color;
            datasets = [{
                label: def.yAxisLabel,
                data: allMetrics.map(m => m.value),
                borderColor: color,
                _originalColor: color,
                backgroundColor: def.gradient ? createGradient(chart.ctx, chart.chartArea, color) : color + '20',
                borderWidth: 2,
                tension: 0.3,
                pointRadius: 0,
                pointHoverRadius: 6,
                fill: !!def.gradient
            }];
        }

        chart.data.labels = labels;
        chart.data.datasets = datasets;
        chart.update('none');
    });
}

function updateHealthGauges() {
    const container = document.getElementById('healthGauges');
    if (!container) return;
    const allMetrics = Object.values(metricsByTarget).flat();

    const gauges = [
        { label: 'Avg Latency', unit: 'ms', type: 'ping_rtt', good: 30, warn: 80, invert: true },
        { label: 'Download Speed', unit: 'Mbps', type: 'download_speed_cdn', good: 80, warn: 50, invert: false },
        { label: 'Packet Loss', unit: '%', type: 'packet_loss', good: 1, warn: 5, invert: true },
        { label: 'Jitter', unit: 'ms', type: 'jitter', good: 10, warn: 30, invert: true },
    ];

    container.innerHTML = gauges.map(g => {
        const values = allMetrics.filter(m => m.metric_type === g.type).map(m => m.value).filter(v => v !== null);
        const avg = values.length > 0 ? values.reduce((a, b) => a + b, 0) / values.length : null;
        const displayVal = avg !== null ? avg.toFixed(1) : '--';

        let color = '#34D399';  // green
        if (avg !== null) {
            if (g.invert) {
                if (avg >= g.warn) color = '#F87171';
                else if (avg >= g.good) color = '#FBBF24';
            } else {
                if (avg < g.warn) color = '#F87171';
                else if (avg < g.good) color = '#FBBF24';
            }
        }

        const maxVal = g.invert ? g.warn * 2 : 200;
        const pct = avg !== null ? Math.min(avg / maxVal, 1) : 0;
        const offset = 251 - (pct * 251);

        return `
        <div class="health-gauge">
            <svg viewBox="0 0 100 100" class="gauge-ring">
                <circle cx="50" cy="50" r="40" fill="none" stroke="var(--bg-card-elevated)" stroke-width="8"/>
                <circle cx="50" cy="50" r="40" fill="none" stroke="${color}" stroke-width="8"
                    stroke-dasharray="251" stroke-dashoffset="${offset}"
                    transform="rotate(-90 50 50)" stroke-linecap="round"
                    class="gauge-ring-value"/>
            </svg>
            <div class="gauge-text">
                <span class="gauge-number" style="color:${color}">${displayVal}</span>
                <span class="gauge-unit">${g.unit}</span>
            </div>
            <div class="gauge-label">${g.label}</div>
        </div>`;
    }).join('');
}

function updateUtilizationGauge() {
    const allMetrics = Object.values(metricsByTarget).flat();
    const speeds = allMetrics.filter(m => m.metric_type === 'download_speed_cdn').map(m => m.value).filter(v => v != null);
    const avgSpeed = speeds.length > 0 ? speeds.reduce((a, b) => a + b, 0) / speeds.length : 0;
    const planSpeed = 100; // Hardcoded for now
    const pct = planSpeed > 0 ? (avgSpeed / planSpeed) * 100 : 0;
    const arcLength = 251;
    const offset = arcLength - (Math.min(pct, 100) / 100 * arcLength);

    const arc = document.getElementById('utilizationArc');
    const value = document.getElementById('utilizationValue');
    const label = document.getElementById('utilizationLabel');
    if (arc) arc.setAttribute('stroke-dashoffset', offset);
    if (value) value.textContent = pct > 0 ? pct.toFixed(1) + '%' : '--';
    if (label) label.textContent = `${avgSpeed.toFixed(0)} of ${planSpeed} Mbps`;
}

function renderSparkline(containerId, data, color) {
    const container = document.getElementById(containerId);
    if (!container) return;
    
    const canvas = document.createElement('canvas');
    canvas.width = 80; canvas.height = 24;
    canvas.className = 'sparkline-canvas';
    container.innerHTML = '';
    container.appendChild(canvas);

    new Chart(canvas.getContext('2d'), {
        type: 'line',
        data: { labels: data.map((_, i) => i), datasets: [{
            data: data, borderColor: color, borderWidth: 1.5,
            pointRadius: 0, tension: 0.4, fill: false
        }]},
        options: {
            responsive: false, animation: false,
            scales: { x: { display: false }, y: { display: false } },
            plugins: { legend: { display: false }, tooltip: { enabled: false } }
        }
    });
}

// ==================== UI Updates ====================
function updateStatusCards() {
    const container = document.getElementById('statusCards');
    const targets = Object.keys(metricsByTarget);

    if (targets.length === 0) {
        container.innerHTML = `<div class="status-card skeleton-card">...</div>`.repeat(4);
        return;
    }

    let cards = '';
    targets.forEach(target => {
        const pings = metricsByTarget[target].filter(m => m.metric_type === 'ping_rtt');
        const latestPing = pings.length > 0 ? pings[pings.length - 1].value : null;
        const pingClass = latestPing === null ? '' : latestPing < 30 ? 'status-value-good' : latestPing < 100 ? 'status-value-warn' : 'status-value-bad';

        cards += `
            <div class="status-card">
                <div class="status-label">${target}</div>
                <div class="status-value ${pingClass}">${latestPing !== null ? latestPing.toFixed(1) : '--'} <span style="font-size:12px;font-weight:400;color:var(--text-muted)">ms</span></div>
                <div id="sparkline-${target.replace(/\./g, '-')}" class="sparkline-container"></div>
            </div>`;
    });

    const allMetrics = Object.values(metricsByTarget).flat();
    const speedMetrics = allMetrics.filter(m => m.metric_type === 'download_speed_cdn');
    if (speedMetrics.length > 0) {
        const latestSpeed = speedMetrics[speedMetrics.length - 1].value;
        cards += `
            <div class="status-card" style="border-left-color: var(--accent-secondary)">
                <div class="status-label">Download Speed</div>
                <div class="status-value status-value-good">${latestSpeed.toFixed(1)} <span style="font-size:12px;font-weight:400;color:var(--text-muted)">Mbps</span></div>
                <div id="sparkline-speed" class="sparkline-container"></div>
            </div>`;
    }

    const wifiMetrics = allMetrics.filter(m => m.metric_type === 'wifi_rssi');
    if (wifiMetrics.length > 0) {
        const rssi = wifiMetrics[wifiMetrics.length - 1].value;
        const qualityClass = rssi > -60 ? 'status-value-good' : rssi > -70 ? 'status-value-warn' : 'status-value-bad';
        cards += `
            <div class="status-card" style="border-left-color: var(--accent-tertiary)">
                <div class="status-label">WiFi Signal</div>
                <div class="status-value ${qualityClass}">${rssi} <span style="font-size:12px;font-weight:400;color:var(--text-muted)">dBm</span></div>
                <div id="sparkline-wifi" class="sparkline-container"></div>
            </div>`;
    }

    container.innerHTML = cards;

    targets.forEach(target => {
        const pings = metricsByTarget[target].filter(m => m.metric_type === 'ping_rtt').map(m => m.value).slice(-20);
        renderSparkline(`sparkline-${target.replace(/\./g, '-')}`, pings, '#38BDF8');
    });
    if (speedMetrics.length > 0) {
        renderSparkline('sparkline-speed', speedMetrics.map(m => m.value).slice(-20), '#34D399');
    }
    if (wifiMetrics.length > 0) {
        renderSparkline('sparkline-wifi', wifiMetrics.map(m => m.value).slice(-20), '#A78BFA');
    }
}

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
        setVal('avgLatency', (allPings.reduce((a, b) => a + b, 0) / allPings.length).toFixed(1), 'ms');
        setVal('maxLatency', Math.max(...allPings).toFixed(1), 'ms');
    }
    if (allLoss.length > 0) setVal('packetLoss', (allLoss.reduce((a, b) => a + b, 0) / allLoss.length).toFixed(2), '%');
    if (allJitter.length > 0) setVal('avgJitter', (allJitter.reduce((a, b) => a + b, 0) / allJitter.length).toFixed(1), 'ms');
    if (allSpeed.length > 0) setVal('avgSpeed', (allSpeed.reduce((a, b) => a + b, 0) / allSpeed.length).toFixed(1), 'Mbps');
}

// ==================== Navigation & Sessions ====================
function setupTabs() {
    document.querySelectorAll('.nav-item').forEach(item => {
        item.addEventListener('click', (e) => {
            e.preventDefault();
            document.querySelectorAll('.nav-item').forEach(n => n.classList.remove('active'));
            document.querySelectorAll('.tab-pane').forEach(p => p.classList.remove('active'));
            item.classList.add('active');
            document.getElementById('tab-' + item.dataset.tab).classList.add('active');
            const breadcrumb = document.getElementById('breadcrumbPage');
            if (breadcrumb) breadcrumb.textContent = item.querySelector('.nav-text').textContent;
            onTabSwitch(item.dataset.tab);
        });
    });
}

function setupMobileMenu() {
    const toggle = document.getElementById('menuToggle');
    const sidebar = document.getElementById('sidebar');
    const overlay = document.getElementById('sidebarOverlay');
    if (toggle) toggle.onclick = () => { sidebar.classList.toggle('open'); overlay.classList.toggle('active'); };
    if (overlay) overlay.onclick = () => { sidebar.classList.remove('open'); overlay.classList.remove('active'); };
}

function onTabSwitch(tabName) {
    if (!currentSessionId && tabName !== 'history') return;
    if (tabName === 'quality') loadQualityScores();
    if (tabName === 'incidents') loadIncidents();
    if (tabName === 'analytics') loadAnalytics();
    if (tabName === 'devices') {
        loadDevices();
        updateBandwidthChart();
    }
    if (tabName === 'history') loadHistory();
}

async function loadDevices() {
    try {
        const resp = await fetch('/api/devices');
        const data = await resp.json();
        renderDeviceList(data.devices);
    } catch(e) {
        document.getElementById('devicesList').innerHTML =
            '<p class="placeholder-text">Device scanning not available (requires scapy + root)</p>';
    }
}

function renderDeviceList(devices) {
    const container = document.getElementById('devicesList');
    if (!devices || !devices.length) {
        container.innerHTML = '<p class="placeholder-text">No devices found. Scanning requires scapy and root privileges.</p>';
        return;
    }
    container.innerHTML = `
        <table class="stats-table">
            <thead><tr>
                <th>IP Address</th><th>MAC Address</th><th>Hostname</th>
                <th>Vendor</th><th>Last Seen</th><th>Status</th>
            </tr></thead>
            <tbody>${devices.map(d => `
                <tr>
                    <td>${d.ip_address || '--'}</td>
                    <td><code>${d.mac_address}</code></td>
                    <td>${d.hostname || '--'}</td>
                    <td>${d.vendor || 'Unknown'}</td>
                    <td>${new Date(d.last_seen).toLocaleTimeString()}</td>
                    <td><span class="session-badge${d.is_active ? '' : ' stopped'}">${d.is_active ? 'Active' : 'Offline'}</span></td>
                </tr>
            `).join('')}</tbody>
        </table>`;
}

async function updateBandwidthChart() {
    if (!currentSessionId) return;
    try {
        const resp = await fetch(`/api/sessions/${currentSessionId}/traffic`);
        const data = await resp.json();
        const samples = data.traffic_samples || [];
        
        const chart = charts.bandwidth;
        if (!chart) return;
        
        const labels = samples.map(s => new Date(s.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })).reverse();
        
        chart.data.labels = labels;
        chart.data.datasets = [
            {
                label: 'Upload (Mbps)',
                data: samples.map(s => s.bandwidth_up_mbps).reverse(),
                borderColor: '#F472B6',
                borderWidth: 2,
                tension: 0.3,
                pointRadius: 0
            },
            {
                label: 'Download (Mbps)',
                data: samples.map(s => s.bandwidth_down_mbps).reverse(),
                borderColor: '#34D399',
                borderWidth: 2,
                tension: 0.3,
                pointRadius: 0
            }
        ];
        chart.update('none');
    } catch (e) { console.error(e); }
}

async function loadSession() {
    try {
        const resp = await fetch('/api/sessions');
        const sessions = await resp.json();
        if (sessions.length > 0 && sessions[0].status === 'RUNNING') {
            currentSessionId = sessions[0].id;
            document.getElementById('sessionName').textContent = sessions[0].name;
            document.getElementById('sessionBadge').textContent = 'RUNNING';
            document.getElementById('sessionBadge').classList.add('running');
            document.getElementById('startBtn').disabled = true;
            document.getElementById('stopBtn').disabled = false;
            await loadMetrics();
        } else {
            loadHistory();
        }
    } catch (e) { console.error(e); }
}

async function startNewSession() {
    try {
        const resp = await fetch('/api/sessions', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({}) });
        const session = await resp.json();
        currentSessionId = session.id;
        location.reload(); // Refresh to clean state
    } catch (e) { console.error(e); }
}

async function stopSession() {
    if (!currentSessionId) return;
    try {
        await fetch(`/api/sessions/${currentSessionId}/stop`, { method: 'POST' });
        document.getElementById('startBtn').disabled = false;
        document.getElementById('stopBtn').disabled = true;
        document.getElementById('sessionBadge').textContent = 'STOPPED';
        document.getElementById('sessionBadge').classList.remove('running');
    } catch (e) { console.error(e); }
}

async function loadMetrics() {
    if (!currentSessionId) return;
    try {
        const resp = await fetch(`/api/sessions/${currentSessionId}/metrics`);
        const metrics = await resp.json();
        metricsByTarget = {};
        metrics.forEach(m => {
            if (!metricsByTarget[m.target]) metricsByTarget[m.target] = [];
            metricsByTarget[m.target].push(m);
        });
        Object.keys(metricsByTarget).forEach(k => {
            if (metricsByTarget[k].length > 100) metricsByTarget[k] = metricsByTarget[k].slice(-100);
        });
        updateDashboard();
    } catch (e) { console.error(e); }
}

function setTimeRange(chartKey, range) {
    console.log(`Setting time range for ${chartKey} to ${range}`);
    // In a real implementation, this would trigger an API call or filter the local buffer
    // For now, we'll just log it. Live updates already show the last 100 points.
    // Full implementation of 'Last Hour' and 'All Data' would require Phase 4/5 API support.
}

function updateDashboard() {
    updateAllCharts();
    updateStatusCards();
    updateHealthGauges();
    updateUtilizationGauge();
    updateStats();
    
    // Update bandwidth chart if on devices tab
    if (document.getElementById('tab-devices').classList.contains('active')) {
        updateBandwidthChart();
    }
}

function setupEventListeners() {
    document.getElementById('startBtn').onclick = startNewSession;
    document.getElementById('stopBtn').onclick = stopSession;
    document.getElementById('reportBtn').onclick = () => { if (currentSessionId) window.open(`/api/sessions/${currentSessionId}/report`, '_blank'); };
}

function connectWebSocket() {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    websocket = new WebSocket(`${protocol}//${window.location.host}/ws/live`);
    websocket.onmessage = (event) => {
        const data = JSON.parse(event.data);
        if (data.type === 'metrics_update' && data.session_id === currentSessionId) {
            data.metrics.forEach(m => {
                if (!metricsByTarget[m.target]) metricsByTarget[m.target] = [];
                metricsByTarget[m.target].push(m);
                if (metricsByTarget[m.target].length > 100) metricsByTarget[m.target].shift();
            });
            updateDashboard();
        } else if (data.type === 'incident') {
            showIncidentBanner(data.incident);
        }
    };
    websocket.onclose = () => setTimeout(connectWebSocket, 5000);
}

// ==================== Quality Scores ====================
async function loadQualityScores() {
    if (!currentSessionId) return;
    try {
        const resp = await fetch(`/api/sessions/${currentSessionId}/scores`);
        const data = await resp.json();
        const grid = document.getElementById('gradesGrid');
        grid.innerHTML = Object.entries(data.scores).map(([key, result]) => {
            const grade = result.grade || 'N/A';
            return `<div class="grade-card" onclick="showScoreDetails('${key}')">
                <div class="grade-label">${result.category || key}</div>
                <div class="grade-badge grade-${grade}">${grade}</div>
                <div class="grade-explanation">${result.explanation || ''}</div>
            </div>`;
        }).join('');
    } catch (e) { console.error(e); }
}

async function showScoreDetails(category) {
    if (!currentSessionId) return;
    try {
        const resp = await fetch(`/api/sessions/${currentSessionId}/grade/${category}`);
        const data = await resp.json();
        const container = document.getElementById('scoreDetails');
        if (data.result.scores) {
            let html = '';
            Object.entries(data.result.scores).forEach(([metric, grade]) => {
                const explanation = data.result.explanations ? data.result.explanations[metric] : '';
                html += `<div class="score-metric">
                    <span class="score-metric-label">${metric}</span>
                    <span class="score-metric-value" style="color:${gradeColor(grade)}">${grade || 'N/A'} ${explanation}</span>
                </div>`;
            });
            container.innerHTML = html;
        } else { container.innerHTML = '<p class="placeholder-text">No data available</p>'; }
    } catch (e) { console.error(e); }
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
        const list = document.getElementById('incidentsList');
        document.getElementById('incidentCount').textContent = data.incidents.length;
        if (data.incidents.length === 0) { list.innerHTML = '<p class="placeholder-text">No incidents detected</p>'; return; }
        const severityColors = { CRITICAL: '#f44336', WARNING: '#ff9800', INFO: '#2196f3' };
        list.innerHTML = data.incidents.map(inc => `<div class="incident-item">
            <div><span style="color:${severityColors[inc.severity] || '#888'};font-weight:600">${inc.severity}</span> <strong>${inc.type}</strong></div>
            <div style="color:#888;font-size:13px">${inc.description}</div>
            <div style="color:#555;font-size:11px">${inc.timestamp || ''}</div>
        </div>`).join('');
    } catch (e) { console.error(e); }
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
    } catch (e) { console.error(e); }
}

function renderStatsTable(statistics) {
    const container = document.getElementById('statsTable');
    if (!statistics || Object.keys(statistics).length === 0) { container.innerHTML = '<p class="placeholder-text">Not enough data</p>'; return; }
    let html = '<table style="width:100%;border-collapse:collapse;font-size:13px"><tr style="border-bottom:1px solid #2a2a4a"><th style="text-align:left;padding:8px;color:#888">Metric</th><th style="text-align:right;padding:8px;color:#888">Mean</th><th style="text-align:right;padding:8px;color:#888">Median</th><th style="text-align:right;padding:8px;color:#888">Std</th><th style="text-align:right;padding:8px;color:#888">Min</th><th style="text-align:right;padding:8px;color:#888">Max</th><th style="text-align:right;padding:8px;color:#888">P95</th></tr>';
    Object.entries(statistics).forEach(([type, stats]) => {
        if (!stats.mean) return;
        html += `<tr style="border-bottom:1px solid #1a1a3a"><td style="padding:8px">${type}</td><td style="text-align:right;padding:8px">${stats.mean}</td><td style="text-align:right;padding:8px">${stats.median}</td><td style="text-align:right;padding:8px">${stats.std}</td><td style="text-align:right;padding:8px">${stats.min}</td><td style="text-align:right;padding:8px">${stats.max}</td><td style="text-align:right;padding:8px">${stats.p95}</td></tr>`;
    });
    container.innerHTML = html + '</table>';
}

function renderPatterns(patterns) {
    const container = document.getElementById('patternsList');
    if (!patterns || patterns.length === 0) { container.innerHTML = '<p class="placeholder-text">No patterns detected</p>'; return; }
    container.innerHTML = patterns.map(p => `<div class="finding-item pattern"><div class="finding-title">${p.type} in ${p.metric_type}</div><div class="finding-desc">${p.description}</div></div>`).join('');
}

function renderAnomalies(anomalies) {
    const container = document.getElementById('anomaliesList');
    if (!anomalies || anomalies.length === 0) { container.innerHTML = '<p class="placeholder-text">No anomalies detected</p>'; return; }
    container.innerHTML = anomalies.map(a => `<div class="finding-item anomaly"><div class="finding-title">${a.metric_type}: ${a.value} (z=${a.z_score})</div><div class="finding-desc">Expected range: ${a.expected_range} | ${a.timestamp}</div></div>`).join('');
}

function renderCorrelations(correlations) {
    const container = document.getElementById('correlationsList');
    if (!correlations || correlations.length === 0) { container.innerHTML = '<p class="placeholder-text">No significant correlations found</p>'; return; }
    container.innerHTML = correlations.map(c => `<div class="finding-item correlation"><div class="finding-title">${c.metric_a} <-> ${c.metric_b} (${c.correlation})</div><div class="finding-desc">${c.description}</div></div>`).join('');
}

// ==================== History ====================
async function loadHistory() {
    try {
        const resp = await fetch('/api/sessions');
        const sessions = await resp.json();
        const container = document.getElementById('sessionsList');
        if (sessions.length === 0) { container.innerHTML = '<p class="placeholder-text">No sessions yet</p>'; return; }
        container.innerHTML = sessions.map(s => `<div class="session-item" onclick="viewSession(${s.id})"><div><div class="session-item-name">${s.name}</div><div class="session-item-time">${s.started_at}${s.ended_at ? ' -> ' + s.ended_at : ''}</div></div><span class="session-item-status ${s.status}">${s.status}</span></div>`).join('');
    } catch (e) { console.error(e); }
}

async function viewSession(sessionId) {
    currentSessionId = sessionId;
    metricsByTarget = {};
    await loadMetrics();
    onTabSwitch('overview');
    document.querySelectorAll('.nav-item').forEach(t => t.classList.remove('active'));
    document.querySelectorAll('.tab-pane').forEach(p => p.classList.remove('active'));
    document.querySelector('[data-tab="overview"]').classList.add('active');
    document.getElementById('tab-overview').classList.add('active');
    const breadcrumb = document.getElementById('breadcrumbPage');
    if (breadcrumb) breadcrumb.textContent = 'Overview';
}

function showIncidentBanner(incident) {
    const banner = document.getElementById('incidentBanner');
    const icons = { CRITICAL: '🔴', WARNING: '🟡', INFO: 'ℹ️' };
    document.getElementById('incidentIcon').textContent = icons[incident.severity] || '⚠️';
    document.getElementById('incidentMessage').textContent = `${incident.type}: ${incident.description}`;
    banner.classList.add('card-incident');
    banner.style.display = 'block';
    setTimeout(() => { banner.style.display = 'none'; banner.classList.remove('card-incident'); }, 30000);
}
