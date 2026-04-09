// WiFi Doctor Dashboard - Main JavaScript

// HTML escape helper — prevents XSS when inserting dynamic data
function esc(s) {
    if (s == null) return '';
    const d = document.createElement('div');
    d.textContent = String(s);
    return d.innerHTML;
}

let currentSessionId = null;
let metricsByTarget = {};
let allMetricsByTarget = {};  // Full un-truncated data
let websocket = null;
let charts = {};
let sparklineCharts = {};
let wsReconnectAttempts = 0;
let planConfig = { download_mbps: 100, upload_mbps: 100 };
let maxPoints = 500;  // Default: show 500 points (~4 hours of ping at 30s intervals)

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
        dualLine: true,
        colors: ['#34D399', '#38BDF8'],
        labels: ['LibreSpeed', 'Ookla'],
        yAxisLabel: 'Mbps',
        beginAtZero: true,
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
        metricTypes: ['upload_speed_cdn', 'upload_speed_ookla'],
        multiTarget: false,
        dualLine: true,
        colors: ['#F472B6', '#FBBF24'],
        labels: ['LibreSpeed', 'Ookla'],
        yAxisLabel: 'Mbps',
        beginAtZero: true,
    },
    bufferbloat: {
        canvasId: 'bufferbloatChart',
        metricTypes: ['bufferbloat_idle_ping', 'bufferbloat_loaded_ping'],
        multiTarget: false,
        yAxisLabel: 'ms',
        dualLine: true,
        colors: ['#34D399', '#38BDF8'],
        labels: ['Idle Ping', 'Loaded Ping'],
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
};

// ==================== Initialization ====================
document.addEventListener('DOMContentLoaded', () => {
    initializeAllCharts();
    setupEventListeners();
    setupTabs();
    setupMobileMenu();
    setupWifiMap();
    setupChartExpand();
    loadPlanConfig();
    loadSession();
    connectWebSocket();
});

async function loadPlanConfig() {
    try {
        const resp = await fetch('/api/config/plan');
        if (resp.ok) planConfig = await resp.json();
    } catch (e) { /* use defaults */ }
}

// ==================== Chart Expand/Collapse ====================
function setupChartExpand() {
    document.querySelectorAll('.chart-card').forEach(card => {
        const headerControls = card.querySelector('.header-controls');
        if (!headerControls || card.querySelector('.btn-expand')) return;

        const btn = document.createElement('button');
        btn.className = 'btn-expand';
        btn.title = 'Expand chart';
        btn.innerHTML = `
            <svg class="icon-maximize" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <polyline points="15 3 21 3 21 9"></polyline>
                <polyline points="9 21 3 21 3 15"></polyline>
                <line x1="21" y1="3" x2="14" y2="10"></line>
                <line x1="3" y1="21" x2="10" y2="14"></line>
            </svg>
            <svg class="icon-minimize" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <polyline points="4 14 10 14 10 20"></polyline>
                <polyline points="20 10 14 10 14 4"></polyline>
                <line x1="14" y1="10" x2="21" y2="3"></line>
                <line x1="3" y1="21" x2="10" y2="14"></line>
            </svg>
        `;
        btn.onclick = () => toggleChartExpand(card);
        headerControls.insertBefore(btn, headerControls.firstChild);
    });
}

function toggleChartExpand(card) {
    const isExpanded = card.classList.contains('expanded');

    if (isExpanded) {
        // Collapse
        card.classList.remove('expanded');
        const overlay = document.querySelector('.chart-overlay');
        if (overlay) overlay.remove();
        document.body.style.overflow = '';
        document.body.style.zoom = '';
        document.body.style.transform = '';
    } else {
        // Collapse any already-expanded chart
        const prev = document.querySelector('.chart-card.expanded');
        if (prev) toggleChartExpand(prev);

        // Create overlay backdrop
        const overlay = document.createElement('div');
        overlay.className = 'chart-overlay active';
        overlay.onclick = () => toggleChartExpand(card);
        document.body.appendChild(overlay);

        // Expand this chart
        card.classList.add('expanded');
        document.body.style.overflow = 'hidden';
        document.body.style.zoom = '1';
    }

    // Let Chart.js resize after layout change
    const canvas = card.querySelector('canvas');
    if (canvas && canvas.__chart) {
        setTimeout(() => canvas.__chart.resize(), 50);
    }
}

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
        const chartInstance = new Chart(canvas.getContext('2d'), buildChartConfig(def));
        charts[key] = chartInstance;
        canvas.__chart = chartInstance;  // Store reference for expand/collapse resize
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
            // Build a shared sorted label set from ALL targets' timestamps
            const allTimestamps = new Set();
            targets.forEach(target => {
                metricsByTarget[target]
                    .filter(m => def.metricTypes.includes(m.metric_type))
                    .forEach(m => allTimestamps.add(new Date(m.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })));
            });
            // Sort by original timestamp order
            const tsToTime = new Map();
            targets.forEach(target => {
                metricsByTarget[target]
                    .filter(m => def.metricTypes.includes(m.metric_type))
                    .forEach(m => {
                        const ts = m.timestamp;
                        const time = new Date(m.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
                        if (!tsToTime.has(time)) tsToTime.set(time, ts);
                    });
            });
            labels = [...allTimestamps].sort((a, b) => {
                const ta = tsToTime.get(a) || '';
                const tb = tsToTime.get(b) || '';
                return ta.localeCompare(tb);
            });

            datasets = targets.map((target, idx) => {
                const metrics = metricsByTarget[target].filter(m => def.metricTypes.includes(m.metric_type));
                // Map each target's data to shared labels
                const valueMap = new Map(metrics.map(m => [
                    new Date(m.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }),
                    m.value
                ]));
                const color = SERIES_COLORS[idx % SERIES_COLORS.length];
                return {
                    label: target,
                    data: labels.map(l => valueMap.has(l) ? valueMap.get(l) : null),
                    borderColor: color,
                    _originalColor: color,
                    backgroundColor: def.gradient ? createGradient(chart.ctx, chart.chartArea, color) : color + '20',
                    borderWidth: 2,
                    tension: 0.3,
                    pointRadius: 0,
                    pointHoverRadius: 6,
                    fill: !!def.gradient,
                    spanGaps: true
                };
            });
        } else if (def.dualLine) {
            const relevantMetrics = Object.values(metricsByTarget).flat()
                .filter(m => def.metricTypes.includes(m.metric_type))
                .sort((a, b) => new Date(a.timestamp) - new Date(b.timestamp));
            labels = [...new Set(relevantMetrics.map(m => new Date(m.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })))].slice(-100);

            datasets = def.metricTypes.map((type, idx) => {
                const metrics = relevantMetrics.filter(m => m.metric_type === type);
                const valueMap = new Map(metrics.map(m => [
                    new Date(m.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }),
                    m.value
                ]));
                const color = def.colors[idx];
                return {
                    label: def.labels[idx],
                    data: labels.map(l => valueMap.has(l) ? valueMap.get(l) : null),
                    borderColor: color,
                    _originalColor: color,
                    borderWidth: 2,
                    tension: 0.3,
                    pointRadius: 2,
                    pointHoverRadius: 6,
                    fill: false,
                    spanGaps: true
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
        { type: 'ping_rtt', label: 'Latency', unit: 'ms', invert: true, warn: 100, good: 30 },
        { type: 'packet_loss', label: 'Packet Loss', unit: '%', invert: true, warn: 2, good: 0.5 },
        { type: 'jitter', label: 'Jitter', unit: 'ms', invert: true, warn: 30, good: 10 },
        { type: 'download_speed_cdn', label: 'Download', unit: 'Mbps', invert: false, warn: 25, good: 50 },
        { types: ['upload_speed_cdn', 'upload_speed_ookla'], label: 'Upload', unit: 'Mbps', invert: false, warn: 5, good: 20 },
        { type: 'dns_resolution_time', label: 'DNS', unit: 'ms', invert: true, warn: 50, good: 20 },
    ];

    container.innerHTML = gauges.map(g => {
        let values;
        if (g.types) {
            values = allMetrics.filter(m => g.types.includes(m.metric_type)).map(m => m.value).filter(v => v !== null && v !== 0);
        } else if (g.type === 'ping_rtt') {
            values = allMetrics.filter(m => isIcmpPing(m)).map(m => m.value).filter(v => v !== null && v !== 0);
        } else {
            values = allMetrics.filter(m => m.metric_type === g.type).map(m => m.value).filter(v => v !== null && v !== 0);
        }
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
    const speeds = allMetrics.filter(m => m.metric_type === 'download_speed_cdn').map(m => m.value).filter(v => v != null && v > 0);
    const avgSpeed = speeds.length > 0 ? speeds.reduce((a, b) => a + b, 0) / speeds.length : 0;
    const planSpeed = planConfig.download_mbps || 100;
    const pct = planSpeed > 0 ? (avgSpeed / planSpeed) * 100 : 0;
    const arcLength = 251;
    const offset = arcLength - (Math.min(pct, 100) / 100 * arcLength);

    const arc = document.getElementById('utilizationArc');
    const value = document.getElementById('utilizationValue');
    const label = document.getElementById('utilizationLabel');
    if (arc) arc.setAttribute('stroke-dashoffset', offset);
    if (value) value.textContent = pct > 0 ? pct.toFixed(1) + '%' : '--';
    if (label) label.textContent = avgSpeed > 0 ? `${avgSpeed.toFixed(0)} of ${planSpeed} Mbps` : '--';
}

function renderSparkline(containerId, data, color) {
    const container = document.getElementById(containerId);
    if (!container) return;

    if (sparklineCharts[containerId]) {
        sparklineCharts[containerId].destroy();
        delete sparklineCharts[containerId];
    }

    const canvas = document.createElement('canvas');
    canvas.width = 80; canvas.height = 24;
    canvas.className = 'sparkline-canvas';
    container.innerHTML = '';
    container.appendChild(canvas);

    sparklineCharts[containerId] = new Chart(canvas.getContext('2d'), {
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
function isIcmpPing(m) {
    return m.metric_type === 'ping_rtt' && m.target !== 'Ookla Server';
}

function updateStatusCards() {
    const container = document.getElementById('statusCards');
    // Only show status cards for targets that have ICMP ping data (skip Ookla Server, traceroute hops, etc.)
    const targets = Object.keys(metricsByTarget).filter(t =>
        metricsByTarget[t].some(m => isIcmpPing(m))
    );

    if (targets.length === 0) {
        container.innerHTML = `<div class="status-card skeleton-card">...</div>`.repeat(4);
        return;
    }

    let cards = '';
    targets.forEach(target => {
        const pings = metricsByTarget[target].filter(m => isIcmpPing(m));
        const latestPing = pings.length > 0 ? pings[pings.length - 1].value : null;
        const pingClass = latestPing === null ? '' : latestPing < 30 ? 'status-value-good' : latestPing < 100 ? 'status-value-warn' : 'status-value-bad';

        cards += `
            <div class="status-card">
                <div class="status-label">${esc(target)}</div>
                <div class="status-value ${pingClass}">${latestPing !== null ? latestPing.toFixed(1) : '--'} <span style="font-size:12px;font-weight:400;color:var(--text-muted)">ms</span></div>
                <div id="sparkline-${target.replace(/\./g, '-')}" class="sparkline-container"></div>
            </div>`;
    });

    const allMetrics = Object.values(metricsByTarget).flat();
    const speedMetrics = allMetrics.filter(m => m.metric_type === 'download_speed_cdn');
    if (speedMetrics.length > 0) {
        const latestSpeed = speedMetrics[speedMetrics.length - 1].value;
        const planSpeed = planConfig.download_mbps || 100;
        const speedClass = latestSpeed >= planSpeed * 0.5 ? 'status-value-good' : latestSpeed >= planSpeed * 0.25 ? 'status-value-warn' : 'status-value-bad';
        cards += `
            <div class="status-card" style="border-left-color: var(--accent-secondary)">
                <div class="status-label">Download Speed</div>
                <div class="status-value ${speedClass}">${latestSpeed.toFixed(1)} <span style="font-size:12px;font-weight:400;color:var(--text-muted)">Mbps</span></div>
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
        const pings = metricsByTarget[target].filter(m => isIcmpPing(m)).map(m => m.value).slice(-20);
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
            if (isIcmpPing(m) && m.value !== null) allPings.push(m.value);
            if (m.metric_type === 'packet_loss' && m.value !== null) allLoss.push(m.value);
            if (m.metric_type === 'jitter' && m.value !== null) allJitter.push(m.value);
            if (m.metric_type === 'download_speed_cdn' && m.value !== null && m.value > 0) allSpeed.push(m.value);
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
            const sidebar = document.getElementById('sidebar');
            const overlay = document.getElementById('sidebarOverlay');
            if (sidebar) sidebar.classList.remove('open');
            if (overlay) overlay.classList.remove('active');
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
                    <td>${esc(d.ip_address) || '--'}</td>
                    <td><code>${esc(d.mac_address)}</code></td>
                    <td>${esc(d.hostname) || '--'}</td>
                    <td>${esc(d.vendor) || 'Unknown'}</td>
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

        let chart = charts.bandwidth;
        if (!chart) {
            const canvas = document.getElementById('bandwidthChart');
            if (!canvas) return;
            chart = new Chart(canvas.getContext('2d'), buildChartConfig({
                yAxisLabel: 'Mbps',
                beginAtZero: true
            }));
            charts.bandwidth = chart;
        }
        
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
        allMetricsByTarget = {};
        metrics.forEach(m => {
            if (!allMetricsByTarget[m.target]) allMetricsByTarget[m.target] = [];
            allMetricsByTarget[m.target].push(m);
        });
        applyTimeRange();
        updateDashboard();
    } catch (e) { console.error(e); }
}

function applyTimeRange() {
    metricsByTarget = {};
    Object.keys(allMetricsByTarget).forEach(k => {
        const data = allMetricsByTarget[k];
        metricsByTarget[k] = data.length > maxPoints ? data.slice(-maxPoints) : data;
    });
}

function setTimeRange(_chartKey, range) {
    if (range === 'live') maxPoints = 500;
    else if (range === '1h') maxPoints = 120;   // ~1 hour at 30s intervals
    else if (range === 'all') maxPoints = 99999;
    applyTimeRange();
    updateDashboard();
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
        let data;
        try { data = JSON.parse(event.data); } catch (e) { console.error('WS parse error:', e); return; }
        if (data.type === 'metrics_update' && data.session_id === currentSessionId) {
            data.metrics.forEach(m => {
                if (!allMetricsByTarget[m.target]) allMetricsByTarget[m.target] = [];
                allMetricsByTarget[m.target].push(m);
                // Trim to prevent unbounded memory growth
                if (allMetricsByTarget[m.target].length > 10000) {
                    allMetricsByTarget[m.target] = allMetricsByTarget[m.target].slice(-5000);
                }
            });
            applyTimeRange();
            updateDashboard();
        } else if (data.type === 'incident') {
            showIncidentBanner(data.incident);
        }
    };
    websocket.onopen = () => {
        wsReconnectAttempts = 0;
        document.querySelectorAll('#connectionDot, #connectionDotDesktop').forEach(d => d.classList.add('connected'));
    };
    websocket.onerror = () => { websocket.close(); };
    websocket.onclose = () => {
        document.querySelectorAll('#connectionDot, #connectionDotDesktop').forEach(d => d.classList.remove('connected'));
        if (wsReconnectAttempts >= 20) return;  // Stop reconnecting after 20 attempts
        const delay = Math.min(5000 * Math.pow(2, wsReconnectAttempts), 60000);
        wsReconnectAttempts++;
        setTimeout(connectWebSocket, delay);
    };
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
            return `<div class="grade-card" onclick="showScoreDetails('${esc(key)}')">
                <div class="grade-label">${esc(result.category) || esc(key)}</div>
                <div class="grade-badge grade-${grade}">${esc(grade)}</div>
                <div class="grade-explanation">${esc(result.explanation) || ''}</div>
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
                    <span class="score-metric-label">${esc(metric)}</span>
                    <span class="score-metric-value" style="color:${gradeColor(grade)}">${esc(grade) || 'N/A'} ${esc(explanation)}</span>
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
            <div><span style="color:${severityColors[inc.severity] || '#888'};font-weight:600">${esc(inc.severity)}</span> <strong>${esc(inc.incident_type)}</strong></div>
            <div style="color:#888;font-size:13px">${esc(inc.description)}</div>
            <div style="color:#555;font-size:11px">${esc(inc.timestamp) || ''}</div>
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
    let html = '<table class="analytics-table"><thead><tr><th class="analytics-th">Metric</th><th class="analytics-th analytics-th-num">Mean</th><th class="analytics-th analytics-th-num">Median</th><th class="analytics-th analytics-th-num">Std</th><th class="analytics-th analytics-th-num">Min</th><th class="analytics-th analytics-th-num">Max</th><th class="analytics-th analytics-th-num">P95</th></tr></thead><tbody>';
    Object.entries(statistics).forEach(([type, stats]) => {
        if (!stats.mean) return;
        html += `<tr class="analytics-tr"><td class="analytics-td">${esc(type)}</td><td class="analytics-td analytics-td-num">${stats.mean}</td><td class="analytics-td analytics-td-num">${stats.median}</td><td class="analytics-td analytics-td-num">${stats.std}</td><td class="analytics-td analytics-td-num">${stats.min}</td><td class="analytics-td analytics-td-num">${stats.max}</td><td class="analytics-td analytics-td-num">${stats.p95}</td></tr>`;
    });
    container.innerHTML = html + '</tbody></table>';
}

function renderPatterns(patterns) {
    const container = document.getElementById('patternsList');
    if (!patterns || patterns.length === 0) { container.innerHTML = '<p class="placeholder-text">No patterns detected</p>'; return; }
    container.innerHTML = patterns.map(p => `<div class="finding-item pattern"><div class="finding-title">${esc(p.type)} in ${esc(p.metric_type)}</div><div class="finding-desc">${esc(p.description)}</div></div>`).join('');
}

function renderAnomalies(anomalies) {
    const container = document.getElementById('anomaliesList');
    if (!anomalies || anomalies.length === 0) { container.innerHTML = '<p class="placeholder-text">No anomalies detected</p>'; return; }
    container.innerHTML = anomalies.map(a => `<div class="finding-item anomaly"><div class="finding-title">${esc(a.metric_type)}: ${a.value} (z=${a.z_score})</div><div class="finding-desc">Expected range: ${esc(a.expected_range)} | ${esc(a.timestamp)}</div></div>`).join('');
}

function renderCorrelations(correlations) {
    const container = document.getElementById('correlationsList');
    if (!correlations || correlations.length === 0) { container.innerHTML = '<p class="placeholder-text">No significant correlations found</p>'; return; }
    container.innerHTML = correlations.map(c => `<div class="finding-item correlation"><div class="finding-title">${esc(c.metric_a)} <-> ${esc(c.metric_b)} (${c.correlation})</div><div class="finding-desc">${esc(c.description)}</div></div>`).join('');
}

// ==================== History ====================
async function loadHistory() {
    try {
        const resp = await fetch('/api/sessions');
        const sessions = await resp.json();
        const container = document.getElementById('sessionsList');
        if (sessions.length === 0) { container.innerHTML = '<p class="placeholder-text">No sessions yet</p>'; return; }
        container.innerHTML = sessions.map(s => `<div class="session-item" onclick="viewSession(${s.id})"><div><div class="session-item-name">${esc(s.name)}</div><div class="session-item-time">${esc(s.started_at)}${s.ended_at ? ' -> ' + esc(s.ended_at) : ''}</div></div><span class="session-item-status ${esc(s.status)}">${esc(s.status)}</span></div>`).join('');
    } catch (e) { console.error(e); }
}

async function viewSession(sessionId) {
    currentSessionId = sessionId;
    metricsByTarget = {};
    try {
        const resp = await fetch(`/api/sessions`);
        const sessions = await resp.json();
        const session = sessions.find(s => s.id === sessionId);
        if (session) {
            document.getElementById('sessionName').textContent = session.name;
            const badge = document.getElementById('sessionBadge');
            badge.textContent = session.status;
            badge.classList.toggle('running', session.status === 'RUNNING');
            document.getElementById('startBtn').disabled = session.status === 'RUNNING';
            document.getElementById('stopBtn').disabled = session.status !== 'RUNNING';
        }
    } catch (e) { console.error(e); }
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

// ==================== WiFi Map ====================

function setupWifiMap() {
    const uploadInput = document.getElementById('floorPlanUpload');
    if (!uploadInput) return;

    uploadInput.addEventListener('change', async (e) => {
        const file = e.target.files[0];
        if (!file) return;
        
        const formData = new FormData();
        formData.append('file', file);
        
        await fetch('/api/wifi-map/upload-floor-plan', { method: 'POST', body: formData });
        
        // Display the image
        const container = document.getElementById('wifiMapContainer');
        const img = document.createElement('img');
        img.src = URL.createObjectURL(file);
        img.className = 'floor-plan-img';
        img.id = 'floorPlanImg';
        
        container.innerHTML = '';
        container.appendChild(img);
        
        // Add canvas overlay for heatmap dots
        const canvas = document.createElement('canvas');
        canvas.className = 'wifi-heatmap-overlay';
        canvas.id = 'wifiHeatmapCanvas';
        container.appendChild(canvas);

        // Handle clicks on the image (remove previous listener to avoid accumulation)
        if (container._wifiMapClickHandler) {
            container.removeEventListener('click', container._wifiMapClickHandler);
        }
        container._wifiMapClickHandler = async (evt) => {
            const rect = img.getBoundingClientRect();
            const x = (evt.clientX - rect.left) / rect.width;
            const y = (evt.clientY - rect.top) / rect.height;

            const sample = await (await fetch(`/api/wifi-map/sample?x=${x}&y=${y}`, {method:'POST'})).json();

            // Draw sample dot on canvas
            drawSampleDot(canvas, x, y, sample.rssi);
            updateWifiSamplesList();
        };
        container.addEventListener('click', container._wifiMapClickHandler);
    });

    // Check for existing floor plan
    fetch('/api/wifi-map/samples').then(r => r.json()).then(data => {
        if (data.floor_plan) {
            // In a real app we'd load the image from the server path
            // For now, if we refresh, the local URL.createObjectURL is lost.
            // But we can still update the list.
            updateWifiSamplesList();
        }
    });
}

function drawSampleDot(canvas, x, y, rssi) {
    // Resize canvas to match image
    const img = document.getElementById('floorPlanImg');
    if (!img) return;
    canvas.width = img.naturalWidth;
    canvas.height = img.naturalHeight;
    
    const ctx = canvas.getContext('2d');
    const px = x * canvas.width;
    const py = y * canvas.height;
    
    // Color based on RSSI
    let color = '#34D399';  // Good (> -50)
    if (rssi === null) color = '#64748B';
    else if (rssi < -70) color = '#F87171';  // Poor
    else if (rssi < -60) color = '#FBBF24';  // Fair
    else if (rssi < -50) color = '#6EE7B7';  // Good
    
    // Draw radial gradient dot
    const gradient = ctx.createRadialGradient(px, py, 0, px, py, 30);
    gradient.addColorStop(0, color + 'AA');
    gradient.addColorStop(1, color + '00');
    ctx.fillStyle = gradient;
    ctx.beginPath();
    ctx.arc(px, py, 30, 0, Math.PI * 2);
    ctx.fill();
    
    // Center dot
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.arc(px, py, 5, 0, Math.PI * 2);
    ctx.fill();
    
    // Label
    ctx.fillStyle = '#F1F5F9';
    ctx.font = '24px Inter, sans-serif'; // Larger font for natural width canvas
    ctx.textAlign = 'center';
    ctx.fillText(rssi ? `${rssi} dBm` : 'N/A', px, py - 20);
}

async function clearWifiSamples() {
    await fetch('/api/wifi-map/samples', { method: 'DELETE' });
    const canvas = document.getElementById('wifiHeatmapCanvas');
    if (canvas) {
        const ctx = canvas.getContext('2d');
        ctx.clearRect(0, 0, canvas.width, canvas.height);
    }
    updateWifiSamplesList();
}

async function updateWifiSamplesList() {
    const resp = await fetch('/api/wifi-map/samples');
    const data = await resp.json();
    const container = document.getElementById('wifiSamplesList');
    if (!data.samples || data.samples.length === 0) {
        container.innerHTML = '<p class="placeholder-text">No samples taken yet</p>';
        return;
    }
    
    container.innerHTML = `
        <table class="stats-table">
            <thead><tr><th>Time</th><th>X</th><th>Y</th><th>RSSI</th></tr></thead>
            <tbody>${data.samples.map(s => {
                const rssi = s.rssi;
                const colorClass = rssi === null ? 'status-value-muted' : rssi > -60 ? 'status-value-good' : rssi > -70 ? 'status-value-warn' : 'status-value-bad';
                return `
                <tr>
                    <td>${new Date(s.timestamp).toLocaleTimeString()}</td>
                    <td>${(s.x * 100).toFixed(1)}%</td>
                    <td>${(s.y * 100).toFixed(1)}%</td>
                    <td><span class="${colorClass}">${rssi !== null ? rssi + ' dBm' : 'N/A'}</span></td>
                </tr>`;
            }).join('')}</tbody>
        </table>`;
}
