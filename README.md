# WeatherBot – Global Storm Tracker

WeatherBot is a production-ready system for monitoring storm systems across the entire globe. It scans Open-Meteo data, clusters storm cells, persists detections, pushes updates via WebSockets, and surfaces alerts through Discord/Telegram, desktop notifications, and an animated Leaflet UI with a robot announcer.

## Features

- **Global detection** – FastAPI background task scans every 5 minutes (configurable) and clusters cells by wind, pressure, and rainfall.
- **Trajectory tracking** – Each storm carries recent history, movement vectors, and multi-hour predictions.
- **Persistent storage** – SQLite keeps the latest storm snapshot plus a history timeline for each system.
- **Real-time updates** – WebSockets push storm payloads (with history and alert metadata) to the frontend, with HTTP polling as a fallback.
- **Robot announcer + alerts** – Browser TTS, desktop notifications, Discord, and Telegram channels broadcast new storm alerts.
- **Extensible UI** – Leaflet map with pulsing markers, color-coded intensity, history trails, and a sidebar/card view.
- **Config-driven thresholds** – Wind, precipitation, refresh cadence, and alert cooldowns live in environment variables.
- **Deployable on Render** – `render.yaml` + `Procfile` keep the service live with health checks and auto deploys.
- **Test coverage** – `pytest` exercises the detector logic and core API routes.

## Architecture

1. **FastAPI backend (`main.py`)** – Hosts the WebSocket, REST endpoints, and the background scan loop. It coordinates the detector, database, and alert manager while serializing payloads (including history and alerts) for clients.
2. **Storm Detector (`storm_detector.py`)** – Generates a global grid, fetches Open-Meteo data, clusters cells, deduplicates storms between scans, and infers movement/bearing based on prior detections.
3. **Storm Database (`storm_db.py`)** – Persists storm snapshots, detailed history rows (with movement metrics), and alert logs in SQLite.
4. **Alert Manager (`alert_system.py`)** – Centralizes Discord/Telegram notifications and exposes a lightweight config endpoint for toggling channels.
5. **Frontend (`static/`)** – Leaflet map, sidebar, and robot announcer consume `/ws/storms` updates, render history trails, and surface alerts visually.

## Tech Stack

- **Backend**: FastAPI + Uvicorn
- **Data**: Open-Meteo `current` metrics, SQLite for persistence
- **Realtime**: WebSockets + HTTP fallback polling
- **Alerts**: Browser TTS, desktop notifications, Discord webhooks, Telegram bot
- **Frontend**: Vanilla JS + Leaflet.js + custom UI
- **Hosting**: Render (via `render.yaml` and `Procfile`)
- **Tests**: `pytest`, `pytest-asyncio`

## Configuration

Environment variables (with defaults) live in `config.py` and Map to Render env vars:

| Variable | Default | Purpose |
|----------|---------|---------|
| `SCAN_INTERVAL_SECONDS` | `300` | Delay between global scans |
| `STORM_WIND_THRESHOLD` | `50` | Minimum wind speed to flag a cell |
| `STORM_PRECIPITATION_THRESHOLD` | `5` | Minimum rain to flag a cell |
| `STORM_PRESSURE_THRESHOLD` | `1005` | Low pressure threshold |
| `STORM_MATCH_DISTANCE_KM` | `250` | Distance to associate storms between scans |
| `STORM_HISTORY_LIMIT` | `12` | History points returned per storm |
| `ALERT_RESET_MINUTES` | `240` | How long before alerting the same storm again |
| `OPEN_METEO_URL` | `https://api.open-meteo.com/v1/forecast` | Data source |

Additional tuning keys exist for grid size (`STORM_GRID_STEP`) and batch pagination (`STORM_BATCH_SIZE`).

## Local setup

```bash
python -m venv .venv
source .venv/bin/activate  # or `.venv\Scripts\activate` on Windows
pip install -r requirements.txt
```

Create a `.env` (or set environment variables) picking any overrides from the table above. Then:

```bash
uvicorn main:app --host 0.0.0.0 --port 8000
```

Navigate to `http://localhost:8000` to see the live map, robot announcer, and storm sidebar.

## Deployment on Render

1. Push your branch to `github.com/VSTM26/global-weather-bot`.
2. On Render, create a new Web Service and link the repository.
3. Render uses `render.yaml` and `Procfile` to build (`pip install -r requirements.txt`) and run with `uvicorn main:app`.
4. Provide the configuration table variables as Environment Variables on Render (or keep defaults).
5. Confirm health via the `/api/health` endpoint; Render polls it automatically.

## API Reference

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/health` | Status check returning uptime timestamp |
| `GET` | `/api/storms` | Current storms (with history/alert info) |
| `GET` | `/api/storms/{id}` | Storm detail & trimmed history (`limit` query) |
| `GET` | `/api/storms/filter` | Filter by region, wind, category, or type |
| `GET` | `/api/storms/history` | Historical storm rows for the last `hours` |
| `POST` | `/api/alerts/config` | Toggle alert channels and thresholds |
| `WS`  | `/ws/storms` | Real-time storm feed with `[alerts]` metadata |

## Testing

```bash
pytest
```

Tests cover the detector’s clustering/movement logic and the FastAPI endpoints using temporary SQLite storage. They run with `pytest-asyncio`.

## Frontend UX

- Leaflet renders pulsing storm clusters and tracks historical trails with dashed animations.
- Sidebar cards display storm stats, filters, and detail panels.
- The robot announcer animates with TTS + desktop notifications when new storm alerts arrive.
- Desktop + webhook alerts are configured through `/api/alerts/config`.

## Data & History

- Every scan persists JSON snapshots in `storms.db` and the history table, enabling path visualization and auditing.
- Alerts are logged with timestamps for troubleshooting.
