# WiFi Doctor

Continuous network monitoring application for tracking internet quality and proving connectivity issues to ISPs.

## Features

- **Real-time Monitoring**: Continuous ping tracking to multiple targets
- **Live Dashboard**: Browser-based visualization with WebSocket updates
- **Data Persistence**: SQLite database stores all monitoring sessions
- **Session Management**: Start, stop, and compare monitoring sessions
- **Cross-Platform**: Works on Windows, macOS, and Linux

## Quick Start

### Prerequisites

- Python 3.11 or higher
- pip (Python package manager)

### Installation

```bash
# Clone the repository
cd wifi_tracker

# Create virtual environment
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt
```

### Running

```bash
python main.py
```

The dashboard will open automatically in your browser at `http://127.0.0.1:8080`

## Configuration

Edit `config.yaml` to customize:

```yaml
monitoring:
  ping_interval_seconds: 30  # How often to ping targets

targets:
  ping:
    - name: "Google DNS"
      host: "8.8.8.8"
    - name: "Cloudflare"
      host: "1.1.1.1"
    - name: "Home Router"
      host: "auto"  # Auto-detect gateway

server:
  host: "127.0.0.1"  # Use "0.0.0.0" to access from other devices
  port: 8080
  auto_open_browser: true
```

## API Documentation

Once running, visit `http://127.0.0.1:8080/docs` for interactive API documentation.

## Development

### Running Tests

```bash
pytest tests/ -v
```

### Project Structure

```
wifi_tracker/
├── main.py                 # Entry point
├── config.yaml             # Configuration
├── storage/                # Database layer
├── collector/              # Data collectors
├── api/                    # FastAPI routes
├── web/                    # Web dashboard
├── tests/                  # Test suite
└── data/                   # Runtime data (gitignored)
```

## License

MIT

## Contributing

Contributions welcome! Please read the design documentation in `docs/` before submitting PRs.
