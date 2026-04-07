"""Alert notifications - Email and Telegram dispatchers."""

import asyncio
import smtplib
import time as time_mod
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import Dict, Any, Optional, List


class AlertManager:
    """Manages alert notifications with cooldown to prevent spam."""

    def __init__(self, config: Dict[str, Any]):
        """Initialize alert manager from config.

        Args:
            config: Alert configuration dict from config.yaml
        """
        self.config = config
        self.last_alert_times: Dict[str, float] = {}
        self.cooldown_seconds = 300  # 5 minutes minimum between same alert type

    def should_send_alert(self, incident_type: str) -> bool:
        """Check if enough time has passed since last alert of this type.

        Args:
            incident_type: Type of incident

        Returns:
            True if alert should be sent
        """
        if not self.config.get("enabled", False):
            return False

        last_time = self.last_alert_times.get(incident_type, 0)
        return (time_mod.time() - last_time) >= self.cooldown_seconds

    def mark_alert_sent(self, incident_type: str) -> None:
        """Record that an alert was just sent for cooldown tracking."""
        self.last_alert_times[incident_type] = time_mod.time()

    async def send_alert(self, incident: Dict[str, Any]) -> bool:
        """Send alert for an incident through all configured channels.

        Uses asyncio.to_thread() to avoid blocking the event loop with
        synchronous SMTP and HTTP calls.

        Args:
            incident: Dict with 'type', 'severity', 'description' keys

        Returns:
            True if alert was sent through at least one channel
        """
        if not self.should_send_alert(incident.get("type", "")):
            return False

        sent = False

        # Try email
        email_config = self.config.get("email", {})
        if email_config.get("enabled", False):
            try:
                await asyncio.to_thread(self._send_email_alert, incident, email_config)
                sent = True
            except Exception as e:
                print(f"Email alert failed: {e}")

        # Try Telegram
        telegram_config = self.config.get("telegram", {})
        if telegram_config.get("enabled", False):
            try:
                await asyncio.to_thread(self._send_telegram_alert, incident, telegram_config)
                sent = True
            except Exception as e:
                print(f"Telegram alert failed: {e}")

        if sent:
            self.mark_alert_sent(incident.get("type", ""))

        return sent

    def _send_email_alert(self, incident: Dict[str, Any], config: Dict[str, Any]) -> None:
        """Send email alert."""
        subject = f"WiFi Doctor Alert: {incident['severity']} - {incident['type']}"

        body = (
            f"WiFi Doctor Alert\n\n"
            f"Severity: {incident['severity']}\n"
            f"Type: {incident['type']}\n"
            f"Description: {incident['description']}\n"
            f"Time: {incident.get('timestamp', 'N/A')}\n"
        )

        msg = MIMEMultipart()
        msg['Subject'] = subject
        msg['From'] = config['username']
        msg['To'] = config['to']
        msg.attach(MIMEText(body, 'plain'))

        with smtplib.SMTP(config['smtp_host'], config['smtp_port']) as server:
            server.starttls()
            server.login(config['username'], config['password'])
            server.send_message(msg)

    def _send_telegram_alert(self, incident: Dict[str, Any], config: Dict[str, Any]) -> None:
        """Send Telegram alert using bot API."""
        import urllib.request
        import urllib.parse

        severity_emoji = {"CRITICAL": "🔴", "WARNING": "🟡", "INFO": "ℹ️"}
        emoji = severity_emoji.get(incident['severity'], "⚠️")

        text = (
            f"{emoji} *WiFi Doctor Alert*\n\n"
            f"*Severity:* {incident['severity']}\n"
            f"*Type:* {incident['type']}\n"
            f"*Description:* {incident['description']}\n"
            f"*Time:* {incident.get('timestamp', 'N/A')}"
        )

        url = f"https://api.telegram.org/bot{config['bot_token']}/sendMessage"
        data = urllib.parse.urlencode({
            "chat_id": config['chat_id'],
            "text": text,
            "parse_mode": "Markdown",
        }).encode()

        request = urllib.request.Request(url, data=data)
        urllib.request.urlopen(request)
