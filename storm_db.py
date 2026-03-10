"""
Storm Database – SQLite persistence for historical storm tracking.
"""

import json
import sqlite3
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

logger = logging.getLogger("weatherbot.db")

DB_PATH = "storms.db"


class StormDatabase:
    """SQLite-based storage for storm data and history."""

    def __init__(self, db_path: str = DB_PATH):
        self.db_path = db_path
        self.conn: Optional[sqlite3.Connection] = None

    def init(self):
        """Initialize the database and create tables."""
        self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._create_tables()
        logger.info(f"📦 Database initialized at {self.db_path}")

    def _create_tables(self):
        cursor = self.conn.cursor()
        cursor.executescript("""
            CREATE TABLE IF NOT EXISTS storms (
                id TEXT PRIMARY KEY,
                name TEXT,
                lat REAL,
                lon REAL,
                wind_speed REAL,
                wind_gusts REAL,
                pressure REAL,
                precipitation REAL,
                category INTEGER,
                category_name TEXT,
                type TEXT,
                region TEXT,
                color TEXT,
                radius_km REAL,
                first_seen TEXT,
                last_seen TEXT,
                data_json TEXT
            );

            CREATE TABLE IF NOT EXISTS storm_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                storm_id TEXT,
                lat REAL,
                lon REAL,
                wind_speed REAL,
                wind_gusts REAL,
                precipitation REAL,
                pressure REAL,
                category INTEGER,
                movement_speed REAL,
                movement_bearing REAL,
                timestamp TEXT,
                data_json TEXT,
                FOREIGN KEY (storm_id) REFERENCES storms(id)
            );

            CREATE TABLE IF NOT EXISTS alerts_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                storm_id TEXT,
                alert_type TEXT,
                message TEXT,
                timestamp TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_history_storm ON storm_history(storm_id);
            CREATE INDEX IF NOT EXISTS idx_history_time ON storm_history(timestamp);
        """)
        self.conn.commit()

    def upsert_storm(self, storm: dict):
        """Insert or update a storm record."""
        cursor = self.conn.cursor()
        now = datetime.now(timezone.utc).isoformat()

        # Check if storm exists
        cursor.execute("SELECT first_seen FROM storms WHERE id = ?", (storm["id"],))
        row = cursor.fetchone()
        first_seen = row["first_seen"] if row else now

        cursor.execute("""
            INSERT OR REPLACE INTO storms
            (id, name, lat, lon, wind_speed, wind_gusts, pressure, precipitation,
             category, category_name, type, region, color, radius_km, first_seen, last_seen, data_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            storm["id"], storm.get("name", ""),
            storm["lat"], storm["lon"],
            storm.get("wind_speed", 0), storm.get("wind_gusts", 0),
            storm.get("pressure", 1013), storm.get("precipitation", 0),
            storm.get("category", 0), storm.get("category_name", ""),
            storm.get("type", ""), storm.get("region", ""),
            storm.get("color", "#888"), storm.get("radius_km", 100),
            first_seen, now, json.dumps(storm),
        ))

        # Also log to history
        movement = storm.get("movement", {})
        cursor.execute("""
            INSERT INTO storm_history
            (storm_id, lat, lon, wind_speed, wind_gusts, precipitation, pressure,
             category, movement_speed, movement_bearing, timestamp, data_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            storm["id"], storm["lat"], storm["lon"],
            storm.get("wind_speed", 0), storm.get("wind_gusts", 0),
            storm.get("precipitation", 0), storm.get("pressure", 1013),
            storm.get("category", 0), movement.get("speed_kmh", 0),
            movement.get("bearing_deg", 0), now, json.dumps(storm),
        ))

        self.conn.commit()

    def get_storm_history(self, storm_id: str, limit: int = 24) -> list[dict]:
        """Get the movement history of a specific storm."""
        cursor = self.conn.cursor()
        cursor.execute("""
            SELECT lat, lon, wind_speed, wind_gusts, precipitation,
                   pressure, category, movement_speed, movement_bearing, timestamp
            FROM storm_history
            WHERE storm_id = ?
            ORDER BY timestamp DESC
            LIMIT ?
        """, (storm_id, limit))
        rows = cursor.fetchall()
        return [dict(row) for row in reversed(rows)]

    def get_recent_history(self, hours: int = 24) -> list[dict]:
        """Get all storm records from the last N hours."""
        cursor = self.conn.cursor()
        since = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
        cursor.execute("""
            SELECT s.id, s.name, s.type, s.region, s.category_name,
                   h.lat, h.lon, h.wind_speed, h.pressure, h.category, h.timestamp
            FROM storm_history h
            JOIN storms s ON s.id = h.storm_id
            WHERE h.timestamp >= ?
            ORDER BY h.timestamp DESC
        """, (since,))
        return [dict(row) for row in cursor.fetchall()]

    def get_active_storms(self) -> list[dict]:
        """Get storms that were updated in the last 30 minutes."""
        cursor = self.conn.cursor()
        since = (datetime.now(timezone.utc) - timedelta(minutes=30)).isoformat()
        cursor.execute("""
            SELECT * FROM storms WHERE last_seen >= ?
        """, (since,))
        rows = cursor.fetchall()
        return [json.loads(dict(row)["data_json"]) for row in rows]

    def log_alert(self, storm_id: str, alert_type: str, message: str):
        """Log an alert that was sent."""
        cursor = self.conn.cursor()
        cursor.execute("""
            INSERT INTO alerts_log (storm_id, alert_type, message, timestamp)
            VALUES (?, ?, ?, ?)
        """, (storm_id, alert_type, message, datetime.now(timezone.utc).isoformat()))
        self.conn.commit()
