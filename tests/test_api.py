import asyncio

import pytest
from fastapi.testclient import TestClient

import main as weather_main
from alert_system import AlertManager
from storm_db import StormDatabase
from storm_detector import StormDetector


@pytest.fixture
def client(tmp_path, monkeypatch):
    test_db = StormDatabase(str(tmp_path / "storms.db"))
    test_db.init()

    monkeypatch.setattr(weather_main, "db", test_db)
    monkeypatch.setattr(weather_main, "detector", StormDetector())
    monkeypatch.setattr(weather_main, "alert_manager", AlertManager())
    async def _noop_loop():
        return
    monkeypatch.setattr(weather_main, "storm_scan_loop", _noop_loop)
    monkeypatch.setattr(asyncio, "create_task", lambda coro: asyncio.get_event_loop().create_task(coro))

    weather_main.current_storms.clear()
    weather_main.alerted_storms.clear()

    with TestClient(weather_main.app) as tc:
        yield tc

    test_db.conn.close()


def test_health_endpoint(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_empty_storms_list(client):
    response = client.get("/api/storms")
    assert response.status_code == 200
    assert response.json()["count"] == 0


def test_filter_returns_expected_storm(client):
    storm = {
        "id": "STORM-TEST",
        "lat": 20.0,
        "lon": -50.0,
        "category": 4,
        "wind_speed": 150,
        "type": "Hurricane",
        "region": "North Atlantic",
        "color": "#ff4500",
        "history": [],
    }
    weather_main.current_storms[:] = [storm]

    response = client.get("/api/storms/filter?min_category=3&region=atlantic")
    assert response.status_code == 200
    assert response.json()["count"] == 1

    weather_main.current_storms.clear()


def test_alert_configuration_endpoint(client):
    payload = {"discord_webhook_url": "https://example.com/webhook"}
    response = client.post("/api/alerts/config", json=payload)
    data = response.json()
    assert response.status_code == 200
    assert data["status"] == "updated"
    assert data["config"]["discord_webhook_url"] == "***configured***"
