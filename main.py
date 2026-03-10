"""
WeatherBot – Global Storm Tracker
FastAPI application that orchestrates the detector, storage, alerts, and UI.
"""

import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from alert_system import AlertManager
from config import settings
from storm_db import StormDatabase
from storm_detector import StormDetector

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("weatherbot")

# ---------------------------------------------------------------------------
# App init
# ---------------------------------------------------------------------------
app = FastAPI(
    title="WeatherBot – Global Storm Tracker",
    description="Real-time storm monitoring, global map, and alert system",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory="static"), name="static")

# ---------------------------------------------------------------------------
# Global state
# ---------------------------------------------------------------------------
detector = StormDetector()
db = StormDatabase()
alert_manager = AlertManager()
connected_clients: list[WebSocket] = []
current_storms: list[dict] = []
alerted_storms: dict[str, datetime] = {}


def _cleanup_alerted_cache():
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=settings.alert_reset_minutes)
    for storm_id, seen_at in list(alerted_storms.items()):
        if seen_at < cutoff:
            del alerted_storms[storm_id]


def _can_alert(storm_id: str) -> bool:
    last_alert = alerted_storms.get(storm_id)
    if not last_alert:
        return True
    return (datetime.now(timezone.utc) - last_alert) >= timedelta(minutes=settings.alert_reset_minutes)


# ---------------------------------------------------------------------------
# Background task
# ---------------------------------------------------------------------------
async def storm_scan_loop():
    """Continuously scan for storms and push updates via WebSocket."""
    global current_storms
    while True:
        try:
            _cleanup_alerted_cache()
            logger.info("🌍 Starting global storm scan...")
            storms = await detector.scan_global()
            current_storms = storms

            for storm in storms:
                db.upsert_storm(storm)
                history = db.get_storm_history(storm["id"], limit=settings.history_limit)
                storm["history"] = history

            alerts_payload = []
            new_candidates = [
                s for s in storms
                if s.get("is_new") and _can_alert(s["id"])
            ]
            if new_candidates:
                alerts_payload = await alert_manager.send_alerts(new_candidates)
                for alert in alerts_payload:
                    alerted_storms[alert["storm_id"]] = datetime.now(timezone.utc)
                    db.log_alert(alert["storm_id"], "storm", alert["message"])

            payload = json.dumps({
                "type": "storm_update",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "storms": storms,
                "count": len(storms),
                "alerts": alerts_payload,
            })
            disconnected = []
            for ws in connected_clients:
                try:
                    await ws.send_text(payload)
                except Exception:
                    disconnected.append(ws)
            for ws in disconnected:
                connected_clients.remove(ws)

            logger.info(f"✓ Scan complete – {len(storms)} active storms detected")
        except Exception as exc:
            logger.error(f"✖ Storm scan error: {exc}")

        await asyncio.sleep(settings.scan_interval_seconds)


@app.on_event("startup")
async def startup():
    db.init()
    asyncio.create_task(storm_scan_loop())
    logger.info("🚀 WeatherBot started")


# ---------------------------------------------------------------------------
# Routes – Pages
# ---------------------------------------------------------------------------
@app.get("/", response_class=HTMLResponse)
async def serve_index():
    return FileResponse("static/index.html")


# ---------------------------------------------------------------------------
# Routes – API
# ---------------------------------------------------------------------------
@app.get("/api/health")
async def health():
    return {"status": "ok", "timestamp": datetime.now(timezone.utc).isoformat()}


@app.get("/api/storms")
async def get_storms():
    """Return all currently active storms."""
    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "count": len(current_storms),
        "storms": current_storms,
    }


@app.get("/api/storms/filter")
async def filter_storms(
    region: Optional[str] = Query(None, description="Region: atlantic, pacific, indian, global"),
    min_wind: Optional[float] = Query(None, description="Minimum wind speed km/h"),
    max_wind: Optional[float] = Query(None, description="Maximum wind speed km/h"),
    min_category: Optional[int] = Query(None, description="Minimum Saffir-Simpson category"),
    storm_type: Optional[str] = Query(None, description="Storm type filter"),
):
    filtered = current_storms.copy()
    if region and region != "global":
        region_bounds = {
            "atlantic": {"lon_min": -100, "lon_max": 0, "lat_min": 0, "lat_max": 60},
            "pacific": {"lon_min": 100, "lon_max": 180, "lat_min": 0, "lat_max": 60},
            "indian": {"lon_min": 40, "lon_max": 100, "lat_min": -30, "lat_max": 30},
            "southern": {"lon_min": -180, "lon_max": 180, "lat_min": -60, "lat_max": 0},
        }
        bounds = region_bounds.get(region)
        if bounds:
            filtered = [
                s for s in filtered
                if bounds["lon_min"] <= s["lon"] <= bounds["lon_max"]
                and bounds["lat_min"] <= s["lat"] <= bounds["lat_max"]
            ]
    if min_wind is not None:
        filtered = [s for s in filtered if s.get("wind_speed", 0) >= min_wind]
    if max_wind is not None:
        filtered = [s for s in filtered if s.get("wind_speed", 0) <= max_wind]
    if min_category is not None:
        filtered = [s for s in filtered if s.get("category", 0) >= min_category]
    if storm_type:
        filtered = [
            s for s in filtered
            if s.get("type", "").lower() == storm_type.lower()
        ]
    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "count": len(filtered),
        "storms": filtered,
    }


@app.get("/api/storms/{storm_id}")
async def get_storm(storm_id: str, limit: int = Query(24, description="History record limit")):
    for storm in current_storms:
        if storm["id"] == storm_id:
            history = db.get_storm_history(storm_id, limit=limit)
            return {**storm, "history": history}
    return {"error": "Storm not found"}, 404


@app.get("/api/storms/history")
async def storm_history(hours: int = Query(24, description="Hours of history to return")):
    records = db.get_recent_history(hours)
    return {
        "hours": hours,
        "count": len(records),
        "records": records,
    }


@app.post("/api/alerts/config")
async def configure_alerts(config: dict):
    alert_manager.update_config(config)
    return {"status": "updated", "config": alert_manager.get_config()}


# ---------------------------------------------------------------------------
# WebSocket – Real-time storm feed
# ---------------------------------------------------------------------------
@app.websocket("/ws/storms")
async def websocket_storms(websocket: WebSocket):
    await websocket.accept()
    connected_clients.append(websocket)
    logger.info(f"📡 WebSocket client connected ({len(connected_clients)} total)")

    await websocket.send_text(json.dumps({
        "type": "storm_update",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "storms": current_storms,
        "count": len(current_storms),
        "alerts": [],
    }))

    try:
        while True:
            data = await websocket.receive_text()
            msg = json.loads(data)
            if msg.get("type") == "ping":
                await websocket.send_text(json.dumps({"type": "pong"}))
    except WebSocketDisconnect:
        connected_clients.remove(websocket)
        logger.info(f"📡 WebSocket client disconnected ({len(connected_clients)} total)")


# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
