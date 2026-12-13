"""Только нейтральные сообщения. Ответ провайдера не подтверждает прочтение."""

import re
from urllib.parse import urlsplit

import httpx

from app.core.config import Settings
from app.integrations.mydoc.client import UnavailableError


class Delivery:
    def __init__(self, config: Settings, transport: httpx.AsyncBaseTransport | None = None):
        self.config = config
        self.transport = transport

    @property
    def green(self) -> bool:
        cfg = self.config
        url = urlsplit(cfg.green_api_url)
        return bool(
            cfg.whatsapp_enabled
            and url.scheme == "https"
            and url.hostname
            and not url.username
            and not url.password
            and not url.query
            and not url.fragment
            and cfg.green_api_token
            and cfg.green_api_token.get_secret_value()
            and cfg.green_api_instance_id.isdigit()
        )

    async def _send(self, url, payload, headers=None):
        try:
            async with httpx.AsyncClient(
                transport=self.transport, timeout=8, trust_env=False
            ) as client:
                response = await client.post(url, json=payload, headers=headers)
                response.raise_for_status()
                data = response.json()
                if isinstance(data, dict):
                    return data
        except (httpx.HTTPError, ValueError):
            pass
        raise UnavailableError

    async def whatsapp(self, phone: str, text: str):
        if not self.green or not re.fullmatch(r"\+[1-9][0-9]{7,14}", phone):
            raise UnavailableError
        cfg = self.config
        base = f"{cfg.green_api_url.rstrip('/')}/waInstance{cfg.green_api_instance_id}"
        url = f"{base}/sendMessage/{cfg.green_api_token.get_secret_value()}"
        data = await self._send(url, {"chatId": phone[1:] + "@c.us", "message": text})
        if not data.get("idMessage"):
            raise UnavailableError

    async def push(self, token: str, text: str):
        if not self.config.push_enabled:
            raise UnavailableError
        secret = self.config.expo_access_token
        headers = {"Authorization": f"Bearer {secret.get_secret_value()}"} if secret else {}
        data = await self._send(
            "https://exp.host/--/api/v2/push/send",
            {"to": token, "title": "MyDoc", "body": text, "channelId": "mydoc", "sound": "default"},
            headers,
        )
        ticket = data.get("data")
        if not isinstance(ticket, dict) or ticket.get("status") != "ok":
            raise UnavailableError
