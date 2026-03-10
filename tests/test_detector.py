import pytest

from storm_detector import StormDetector


class StaticDetector(StormDetector):
    def __init__(self):
        super().__init__()
        self.cells = [
            {
                "lat": 12.0,
                "lon": -45.0,
                "temperature": 28.0,
                "humidity": 80,
                "precipitation": 10.0,
                "pressure": 998,
                "wind_speed": 140.0,
                "wind_direction": 190,
                "wind_gusts": 160,
                "timestamp": "2025-03-01T12:00:00Z",
            }
        ]

    async def _fetch_weather_batch(self, points):
        return self.cells

    def _generate_grid(self):
        return [(0.0, 0.0)]


@pytest.mark.asyncio
async def test_detector_tracks_movement_between_scans():
    detector = StaticDetector()

    first_pass = await detector.scan_global()
    assert first_pass
    assert first_pass[0]["is_new"]
    assert first_pass[0]["category"] >= 2

    second_pass = await detector.scan_global()
    assert second_pass[0]["is_new"] is False
    movement = second_pass[0].get("movement", {})
    assert movement.get("speed_kmh", 0) >= 0
    assert "bearing_deg" in movement
