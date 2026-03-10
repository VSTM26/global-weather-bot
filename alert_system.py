"""
Alert System – Manages storm notifications across multiple channels.
Supports browser TTS, desktop notifications, Discord webhooks, and Telegram.
"""

import logging
from datetime import datetime, timezone
import httpx

logger = logging.getLogger("weatherbot.alerts")


class AlertManager:
    """Manages storm alert distribution across multiple channels."""

    def __init__(self):
        self._config = {
            "browser_tts": True,
            "desktop_notifications": True,
            "discord_webhook_url": "",
            "telegram_bot_token": "",
            "telegram_chat_id": "",
            "min_category_alert": 1,  # Only alert for Cat 1+
        }

    def update_config(self, config: dict):
        """Update alert configuration."""
        for key in config:
            if key in self._config:
                self._config[key] = config[key]
        logger.info(f"Alert config updated: {self._config}")

    def get_config(self) -> dict:
        """Return current config (masking sensitive values)."""
        safe = self._config.copy()
        if safe.get("discord_webhook_url"):
            safe["discord_webhook_url"] = "***configured***"
        if safe.get("telegram_bot_token"):
            safe["telegram_bot_token"] = "***configured***"
        return safe

    async def send_alerts(self, storms: list[dict]) -> list[dict]:
        """Send alerts for severe storms to all configured channels."""
        alerts = []
        for storm in storms:
            category = storm.get("category", 0)
            if category < self._config.get("min_category_alert", 1):
                continue

            message = self._format_alert(storm)
            logger.info(f"⚠️ ALERT: {message}")
            alerts.append({"storm_id": storm["id"], "message": message, "category": category})

            if self._config.get("discord_webhook_url"):
                await self._send_discord(storm, message)

            if self._config.get("telegram_bot_token") and self._config.get("telegram_chat_id"):
                await self._send_telegram(storm, message)

        return alerts

    def _format_alert(self, storm: dict) -> str:
        """Format a storm into an alert message."""
        trajectory_text = ""
        if storm.get("trajectory"):
            t24 = next((t for t in storm["trajectory"] if t["hours"] == 24), None)
            if t24:
                trajectory_text = f" | Predicted in 24h: ({t24['lat']}°, {t24['lon']}°)"

        return (
            f"⚠️ STORM ALERT: {storm.get('name', 'Unknown')} | "
            f"{storm.get('category_name', 'Unknown')} | "
            f"Location: ({storm['lat']}°, {storm['lon']}°) | "
            f"Region: {storm.get('region', 'Unknown')} | "
            f"Wind: {storm.get('wind_speed', 0)} km/h | "
            f"Gusts: {storm.get('wind_gusts', 0)} km/h | "
            f"Pressure: {storm.get('pressure', '?')} hPa"
            f"{trajectory_text}"
        )

    async def _send_discord(self, storm: dict, message: str):
        """Send alert to Discord via webhook."""
        url = self._config["discord_webhook_url"]
        embed = {
            "title": f"🌧️ {storm.get('name', 'Storm Alert')}",
            "description": message,
            "color": int(storm.get("color", "#FF0000").lstrip("#"), 16),
            "fields": [
                {"name": "Category", "value": storm.get("category_name", "Unknown"), "inline": True},
                {"name": "Wind Speed", "value": f"{storm.get('wind_speed', 0)} km/h", "inline": True},
                {"name": "Location", "value": f"({storm['lat']}°, {storm['lon']}°)", "inline": True},
                {"name": "Region", "value": storm.get("region", "Unknown"), "inline": True},
                {"name": "Pressure", "value": f"{storm.get('pressure', '?')} hPa", "inline": True},
            ],
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

        try:
            async with httpx.AsyncClient() as client:
                resp = await client.post(url, json={"embeds": [embed]})
                if resp.status_code in (200, 204):
                    logger.info("✅ Discord alert sent")
                else:
                    logger.warning(f"Discord webhook returned {resp.status_code}")
        except Exception as e:
            logger.error(f"Discord alert failed: {e}")

    async def _send_telegram(self, storm: dict, message: str):
        """Send alert to Telegram."""
        token = self._config["telegram_bot_token"]
        chat_id = self._config["telegram_chat_id"]
        url = f"https://api.telegram.org/bot{token}/sendMessage"

        try:
            async with httpx.AsyncClient() as client:
                resp = await client.post(url, json={
                    "chat_id": chat_id,
                    "text": message,
                    "parse_mode": "HTML",
                })
                if resp.status_code == 200:
                    logger.info("✅ Telegram alert sent")
                else:
                    logger.warning(f"Telegram API returned {resp.status_code}")
        except Exception as e:
            logger.error(f"Telegram alert failed: {e}")
