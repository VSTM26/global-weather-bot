"""
Storm Detection Engine
Scans global Open-Meteo data and clusters cells into storm systems.
"""

import math
import uuid
import logging
from datetime import datetime, timezone
from typing import Optional

import httpx

from config import settings

logger = logging.getLogger("weatherbot.detector")


# Saffir-Simpson scale thresholds (wind speed in km/h)
STORM_CATEGORIES = {
    0: {"name": "Tropical Depression", "min_wind": 0, "max_wind": 62, "color": "#5B9BD5"},
    1: {"name": "Tropical Storm", "min_wind": 63, "max_wind": 118, "color": "#70AD47"},
    2: {"name": "Category 1 Hurricane", "min_wind": 119, "max_wind": 153, "color": "#FFC000"},
    3: {"name": "Category 2 Hurricane", "min_wind": 154, "max_wind": 177, "color": "#FF8C00"},
    4: {"name": "Category 3 Hurricane", "min_wind": 178, "max_wind": 208, "color": "#FF4500"},
    5: {"name": "Category 4 Hurricane", "min_wind": 209, "max_wind": 251, "color": "#FF0000"},
    6: {"name": "Category 5 Hurricane", "min_wind": 252, "max_wind": 9999, "color": "#8B0000"},
}

# Rough clustering radius in degrees to merge nearby cells
CLUSTER_DISTANCE_DEGREES = 15


class StormDetector:
    """Detects and tracks storms globally using Open-Meteo weather data."""

    def __init__(self):
        self._previous_storms: list[dict] = []
        self._storm_ids: dict[str, str] = {}  # bucket -> storm id

    async def scan_global(self) -> list[dict]:
        """Scan the entire globe for storm activity."""
        grid_points = self._generate_grid()
        logger.info(f"Scanning {len(grid_points)} grid points...")

        raw_cells = await self._fetch_weather_batch(grid_points)

        stormy_cells = [
            cell for cell in raw_cells
            if cell["wind_speed"] >= settings.wind_threshold
            or cell["precipitation"] >= settings.precipitation_threshold
            or cell["pressure"] <= settings.pressure_threshold
        ]

        logger.info(f"{len(stormy_cells)} stormy cells found out of {len(raw_cells)} total")

        storms = self._cluster_storms(stormy_cells)
        storms = self._calculate_trajectories(storms)
        self._previous_storms = storms
        return storms

    def _generate_grid(self) -> list[tuple[float, float]]:
        """Generate evenly spaced lat/lon points across the globe."""
        points = []
        lat = -80
        while lat <= 80:
            lon = -180
            while lon < 180:
                points.append((lat, lon))
                lon += settings.grid_step
            lat += settings.grid_step
        return points

    async def _fetch_weather_batch(self, points: list[tuple[float, float]]) -> list[dict]:
        """Query Open-Meteo for a batch of points."""
        results = []
        batch_size = settings.batch_size
        async with httpx.AsyncClient(timeout=30.0) as client:
            for i in range(0, len(points), batch_size):
                batch = points[i:i + batch_size]
                tasks = [self._fetch_single_point(client, lat, lon) for lat, lon in batch]
                batch_results = await asyncio.gather(*tasks, return_exceptions=True)
                for result in batch_results:
                    if isinstance(result, dict):
                        results.append(result)
                    else:
                        logger.debug(f"Grid point fetch error: {result}")
                if i + batch_size < len(points):
                    await asyncio.sleep(0.5)
        return results

    async def _fetch_single_point(self, client: httpx.AsyncClient, lat: float, lon: float) -> dict:
        """Fetch current conditions for one grid point."""
        params = {
            "latitude": lat,
            "longitude": lon,
            "current": "temperature_2m,relative_humidity_2m,precipitation,surface_pressure,wind_speed_10m,wind_direction_10m,wind_gusts_10m",
            "wind_speed_unit": "kmh",
            "timezone": "auto",
        }

        response = await client.get(settings.api_base_url, params=params)
        response.raise_for_status()
        data = response.json()
        current = data.get("current", {})

        return {
            "lat": lat,
            "lon": lon,
            "temperature": current.get("temperature_2m", 0),
            "humidity": current.get("relative_humidity_2m", 0),
            "precipitation": current.get("precipitation", 0),
            "pressure": current.get("surface_pressure", 1013),
            "wind_speed": current.get("wind_speed_10m", 0),
            "wind_direction": current.get("wind_direction_10m", 0),
            "wind_gusts": current.get("wind_gusts_10m", 0),
            "timestamp": current.get("time", datetime.now(timezone.utc).isoformat()),
        }

    def _cluster_storms(self, cells: list[dict]) -> list[dict]:
        """Cluster stormy cells into distinct storms."""
        if not cells:
            return []

        clusters: list[list[dict]] = []
        used = set()

        for i, cell in enumerate(cells):
            if i in used:
                continue
            cluster = [cell]
            used.add(i)
            for j, other in enumerate(cells):
                if j in used:
                    continue
                dist = self._haversine(cell["lat"], cell["lon"], other["lat"], other["lon"])
                if dist < CLUSTER_DISTANCE_DEGREES * 111:
                    cluster.append(other)
                    used.add(j)
            clusters.append(cluster)

        storms = []
        for cluster in clusters:
            storm = self._cluster_to_storm(cluster)
            if storm:
                storms.append(storm)
        return storms

    def _cluster_to_storm(self, cells: list[dict]) -> Optional[dict]:
        """Translate a cluster of cells into a storm object."""
        if not cells:
            return None

        center = max(cells, key=lambda c: c["wind_speed"])
        avg_wind = sum(c["wind_speed"] for c in cells) / len(cells)
        max_wind = max(c["wind_speed"] for c in cells)
        max_gusts = max(c["wind_gusts"] for c in cells)
        avg_pressure = sum(c["pressure"] for c in cells) / len(cells)
        total_precip = sum(c["precipitation"] for c in cells)
        avg_humidity = sum(c["humidity"] for c in cells) / len(cells)

        category = 0
        category_name = "Disturbance"
        color = "#888888"
        for cat_num, cat_info in sorted(STORM_CATEGORIES.items(), reverse=True):
            if max_wind >= cat_info["min_wind"]:
                category = cat_num
                category_name = cat_info["name"]
                color = cat_info["color"]
                break

        matched = self._match_previous(center["lat"], center["lon"])
        now_iso = datetime.now(timezone.utc).isoformat()
        if matched:
            storm_id = matched["id"]
            first_seen = matched.get("first_seen") or now_iso
            is_new = False
        else:
            storm_id = f"STORM-{uuid.uuid4().hex[:8].upper()}"
            first_seen = now_iso
            is_new = True

        bucket = f"{round(center['lat'] / settings.grid_step) * settings.grid_step},{round(center['lon'] / settings.grid_step) * settings.grid_step}"
        self._storm_ids[bucket] = storm_id

        region = self._get_region(center["lat"], center["lon"])
        storm_type = self._get_storm_type(center["lat"], center["lon"], max_wind)

        storm = {
            "id": storm_id,
            "name": f"{storm_type} {storm_id[-8:]}",
            "lat": round(center["lat"], 2),
            "lon": round(center["lon"], 2),
            "wind_speed": round(max_wind, 1),
            "wind_gusts": round(max_gusts, 1),
            "wind_direction": center["wind_direction"],
            "pressure": round(avg_pressure, 1),
            "precipitation": round(total_precip, 1),
            "humidity": round(avg_humidity, 1),
            "temperature": center["temperature"],
            "category": category,
            "category_name": category_name,
            "type": storm_type,
            "region": region,
            "color": color,
            "cell_count": len(cells),
            "radius_km": self._estimate_radius(cells),
            "timestamp": now_iso,
            "trajectory": None,
            "is_new": is_new,
            "first_seen": first_seen,
            "last_seen": now_iso,
            "_matched_prev": matched,
        }
        return storm

    def _calculate_trajectories(self, storms: list[dict]) -> list[dict]:
        """Predict movement and compare against prior positions."""
        for storm in storms:
            wind_dir_rad = math.radians(storm["wind_direction"])
            speed_factor = storm["wind_speed"] / 20
            predicted_path = []
            lat, lon = storm["lat"], storm["lon"]
            for hours in [6, 12, 24, 48]:
                dlat = -speed_factor * math.cos(wind_dir_rad) * (hours / 6) * 0.5
                dlon = speed_factor * math.sin(wind_dir_rad) * (hours / 6) * 0.5
                coriolis = 0.1 * (hours / 6) * (1 if lat >= 0 else -1)
                dlat += coriolis
                predicted_path.append({
                    "hours": hours,
                    "lat": round(lat + dlat, 2),
                    "lon": round(lon + dlon, 2),
                    "wind_speed_est": round(max(0, storm["wind_speed"] - hours * 0.5), 1),
                })
            storm["trajectory"] = predicted_path

            matched = storm.pop("_matched_prev", None)
            if matched:
                dist = self._haversine(storm["lat"], storm["lon"], matched["lat"], matched["lon"])
                hours = settings.scan_interval_seconds / 3600
                if hours <= 0:
                    hours = settings.scan_interval_seconds / 3600 or 0.1
                speed_kmh = dist / hours if hours else 0
                bearing = self._bearing(matched["lat"], matched["lon"], storm["lat"], storm["lon"])
                storm["movement"] = {
                    "dlat": round(storm["lat"] - matched["lat"], 2),
                    "dlon": round(storm["lon"] - matched["lon"], 2),
                    "speed_change": round(storm["wind_speed"] - matched["wind_speed"], 1),
                    "distance_km": round(dist, 1),
                    "speed_kmh": round(speed_kmh, 1),
                    "bearing_deg": round(bearing, 1),
                }

        return storms

    def _match_previous(self, lat: float, lon: float) -> Optional[dict]:
        """Find the closest previously tracked storm within the match distance."""
        nearest = None
        best_dist = settings.match_distance_km + 1
        for prev in self._previous_storms:
            dist = self._haversine(lat, lon, prev["lat"], prev["lon"])
            if dist < best_dist:
                nearest = prev
                best_dist = dist
        if best_dist <= settings.match_distance_km:
            return nearest
        return None

    @staticmethod
    def _haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        """Calculate distance in kilometers between two coordinates."""
        R = 6371
        dlat = math.radians(lat2 - lat1)
        dlon = math.radians(lon2 - lon1)
        a = (math.sin(dlat / 2) ** 2
             + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2))
             * math.sin(dlon / 2) ** 2)
        return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))

    @staticmethod
    def _bearing(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        """Calculate bearing from point A to B."""
        lat1_rad = math.radians(lat1)
        lat2_rad = math.radians(lat2)
        diff_lon = math.radians(lon2 - lon1)
        x = math.sin(diff_lon) * math.cos(lat2_rad)
        y = math.cos(lat1_rad) * math.sin(lat2_rad) - math.sin(lat1_rad) * math.cos(lat2_rad) * math.cos(diff_lon)
        initial_bearing = math.degrees(math.atan2(x, y))
        return (initial_bearing + 360) % 360

    @staticmethod
    def _estimate_radius(cells: list[dict]) -> float:
        """Estimate the radius of a storm cluster in kilometers."""
        if len(cells) < 2:
            return 100.0
        center_lat = sum(c["lat"] for c in cells) / len(cells)
        center_lon = sum(c["lon"] for c in cells) / len(cells)
        max_dist = 0.0
        for c in cells:
            dist = StormDetector._haversine(center_lat, center_lon, c["lat"], c["lon"])
            max_dist = max(max_dist, dist)
        return round(max(max_dist, 100.0), 1)

    @staticmethod
    def _get_region(lat: float, lon: float) -> str:
        """Determine the ocean basin for a coordinate."""
        if -100 <= lon <= 0 and 0 <= lat <= 60:
            return "North Atlantic"
        if 100 <= lon <= 180 and 0 <= lat <= 60:
            return "Western Pacific"
        if -180 <= lon <= -100 and 0 <= lat <= 60:
            return "Eastern Pacific"
        if 40 <= lon <= 100 and -30 <= lat <= 30:
            return "Indian Ocean"
        if lat < 0:
            return "Southern Hemisphere"
        return "Northern Hemisphere"

    @staticmethod
    def _get_storm_type(lat: float, lon: float, wind_speed: float) -> str:
        """Return an appropriate storm name based on region/intensity."""
        if wind_speed < 63:
            return "Tropical Depression"
        if wind_speed < 119:
            return "Tropical Storm"
        if -100 <= lon <= 0 and 0 <= lat <= 60:
            return "Hurricane"
        if 100 <= lon <= 180 or (-180 <= lon <= -100):
            return "Typhoon" if lat >= 0 else "Tropical Cyclone"
        if 40 <= lon <= 100:
            return "Cyclone"
        return "Tropical Cyclone"
