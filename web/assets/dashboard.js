// WiFi Doctor Dashboard JavaScript

// State
let currentSessionId = null;
let websocket = null;
let pingChart = null;
let metricsByTarget = {};

// Initialize
document.addEventListener('DOMContentLoaded', async () => {
    initializeChart();
    await loadSession();
    setupEventListeners();
    connectWebSocket();
});

// Initialize Chart.js
function initializeChart() {
    const ctx = document.getElementById('pingChart').getContext('2d');
    pingChart = new Chart(ctx, {
        type: 'line',
        data: {
            labels: [],
            datasets: []
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            animation: {
                duration: 0
            },
            scales: {
                x: {
                    display: true,
                    title: {
                        display: true,
                        text: 'Time',
                        color: '#a0a0a0'
                    },
                    ticks: {
                        color: '#a0a0a0'
                    },
                    grid: {
                        color: '#2a2a4a'
                    }
                },
                y: {
                    display: true,
                    title: {
                        display: true,
                        text: 'Latency (ms)',
                        color: '#a0a0a0'
                    },
                    ticks: {
                        color: '#a0a0a0'
                    },
                    grid: {
                        color: '#2a2a4a'
                    }
                }
            },
            plugins: {
                legend: {
                    labels: {
                        color: '#eaeaea'
                    }
                }
            }
        }
    });
}

// Load or create session
async function loadSession() {
    try {
        // Get most recent session
        const response = await fetch('/api/sessions');
        const sessions = await response.json();

        if (sessions.length > 0) {
            const latestSession = sessions[0];
            if (latestSession.status === 'RUNNING') {
                currentSessionId = latestSession.id;
                document.getElementById('sessionName').textContent = latestSession.name;
                document.getElementById('startBtn').disabled = true;
                document.getElementById('stopBtn').disabled = false;
            } else {
                // Create new session
                await startNewSession();
            }
        } else {
            await startNewSession();
        }

        // Load initial metrics
        if (currentSessionId) {
            await loadMetrics();
        }
    } catch (error) {
        console.error('Error loading session:', error);
    }
}

// Start new session
async function startNewSession() {
    try {
        const response = await fetch('/api/sessions', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({})
        });
        const session = await response.json();
        currentSessionId = session.id;
        document.getElementById('sessionName').textContent = session.name;
        document.getElementById('startBtn').disabled = true;
        document.getElementById('stopBtn').disabled = false;
    } catch (error) {
        console.error('Error starting session:', error);
    }
}

// Load metrics for current session
async function loadMetrics() {
    try {
        const response = await fetch(`/api/sessions/${currentSessionId}/metrics`);
        const metrics = await response.json();

        // Clear and rebuild metrics
        metricsByTarget = {};
        metrics.forEach(metric => {
            const key = `${metric.target}`;
            if (!metricsByTarget[key]) {
                metricsByTarget[key] = [];
            }
            metricsByTarget[key].push(metric);
        });

        updateChart();
        updateStatusCards();
        updateStats();
    } catch (error) {
        console.error('Error loading metrics:', error);
    }
}

// Update chart with current data
function updateChart() {
    const targets = Object.keys(metricsByTarget);

    if (targets.length === 0) {
        pingChart.data.labels = [];
        pingChart.data.datasets = [];
        pingChart.update();
        return;
    }

    // Use timestamps from first target
    const firstTarget = targets[0];
    const timestamps = metricsByTarget[firstTarget].map(m => {
        const date = new Date(m.timestamp);
        return date.toLocaleTimeString();
    });

    // Create datasets
    const colors = ['#e94560', '#4caf50', '#ff9800', '#2196f3', '#9c27b0'];
    const datasets = targets.map((target, index) => {
        const values = metricsByTarget[target]
            .filter(m => m.metric_type === 'ping_rtt')
            .map(m => m.value);

        return {
            label: target,
            data: values,
            borderColor: colors[index % colors.length],
            backgroundColor: colors[index % colors.length] + '20',
            borderWidth: 2,
            tension: 0.3,
            pointRadius: 2
        };
    });

    pingChart.data.labels = timestamps;
    pingChart.data.datasets = datasets;
    pingChart.update();
}

// Update status cards
function updateStatusCards() {
    const container = document.getElementById('statusCards');
    const targets = Object.keys(metricsByTarget);

    if (targets.length === 0) {
        container.innerHTML = '<p style="color: var(--text-secondary);">Waiting for data...</p>';
        return;
    }

    container.innerHTML = targets.map(target => {
        const pingMetrics = metricsByTarget[target].filter(m => m.metric_type === 'ping_rtt');
        const lossMetrics = metricsByTarget[target].filter(m => m.metric_type === 'packet_loss');

        const latestPing = pingMetrics.length > 0 ? pingMetrics[pingMetrics.length - 1].value : null;
        const latestLoss = lossMetrics.length > 0 ? lossMetrics[lossMetrics.length - 1].value : null;

        return `
            <div class="status-card">
                <h3>${target}</h3>
                <p class="status-value">${latestPing ? latestPing.toFixed(1) : '--'} ms</p>
                <p class="status-subtitle">Loss: ${latestLoss ? latestLoss.toFixed(1) : '--'}%</p>
            </div>
        `;
    }).join('');
}

// Update statistics
function updateStats() {
    const allPingMetrics = [];
    const allLossMetrics = [];

    Object.values(metricsByTarget).forEach(metrics => {
        metrics.forEach(m => {
            if (m.metric_type === 'ping_rtt') {
                allPingMetrics.push(m.value);
            } else if (m.metric_type === 'packet_loss') {
                allLossMetrics.push(m.value);
            }
        });
    });

    if (allPingMetrics.length > 0) {
        const min = Math.min(...allPingMetrics);
        const max = Math.max(...allPingMetrics);
        const avg = allPingMetrics.reduce((a, b) => a + b, 0) / allPingMetrics.length;

        document.getElementById('minLatency').textContent = min.toFixed(1) + ' ms';
        document.getElementById('maxLatency').textContent = max.toFixed(1) + ' ms';
        document.getElementById('avgLatency').textContent = avg.toFixed(1) + ' ms';
    }

    if (allLossMetrics.length > 0) {
        const avgLoss = allLossMetrics.reduce((a, b) => a + b, 0) / allLossMetrics.length;
        document.getElementById('packetLoss').textContent = avgLoss.toFixed(2) + '%';
    }
}

// Setup event listeners
function setupEventListeners() {
    document.getElementById('startBtn').addEventListener('click', async () => {
        await startNewSession();
        metricsByTarget = {};
        await loadMetrics();
    });

    document.getElementById('stopBtn').addEventListener('click', async () => {
        if (currentSessionId) {
            try {
                await fetch(`/api/sessions/${currentSessionId}/stop`, {method: 'POST'});
                document.getElementById('startBtn').disabled = false;
                document.getElementById('stopBtn').disabled = true;
            } catch (error) {
                console.error('Error stopping session:', error);
            }
        }
    });
}

// Connect WebSocket for live updates
function connectWebSocket() {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${protocol}//${window.location.host}/ws/live`;

    websocket = new WebSocket(wsUrl);

    websocket.onopen = () => {
        console.log('WebSocket connected');
    };

    websocket.onmessage = (event) => {
        const data = JSON.parse(event.data);

        if (data.type === 'metrics_update' && data.session_id === currentSessionId) {
            // Add new metrics to our data
            data.metrics.forEach(metric => {
                const key = metric.target;
                if (!metricsByTarget[key]) {
                    metricsByTarget[key] = [];
                }
                metricsByTarget[key].push(metric);
            });

            // Keep only last 100 data points per target
            Object.keys(metricsByTarget).forEach(key => {
                if (metricsByTarget[key].length > 100) {
                    metricsByTarget[key] = metricsByTarget[key].slice(-100);
                }
            });

            updateChart();
            updateStatusCards();
            updateStats();
        }
    };

    websocket.onclose = () => {
        console.log('WebSocket disconnected, reconnecting in 5s...');
        setTimeout(connectWebSocket, 5000);
    };

    websocket.onerror = (error) => {
        console.error('WebSocket error:', error);
    };
}
