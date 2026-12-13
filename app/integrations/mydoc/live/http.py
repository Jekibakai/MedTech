"""HTTP-клиент REST API MyDoc v1.1 (https://api.my-doc.kz/).

Правила API:
- токен подписчика в заголовке ``Authorization`` без префикса ``Bearer``;
- не больше одного запроса в 2 секунды (интервал настраивается: у тестового токена лимит выше);
- ответ ``{"IsSuccess", "Error", "Data", "Pagination"}``; «не найдено» может прийти как 200
  с ``IsSuccess=false``.

Здесь только транспорт: очередь с интервалом, короткий кэш GET в памяти и перевод ошибок
в исключения контракта ``MyDocClient``. В логах — путь и код ответа, без параметров запроса:
в них бывают телефон, ИИН и ID пациента.
"""

import asyncio
import logging
import time
from collections.abc import Mapping
from typing import Any

import httpx

from app.integrations.mydoc.client import (
    AccessDeniedError,
    MyDocValidationError,
    NotFoundError,
    UnavailableError,
)

log = logging.getLogger(__name__)

type Params = Mapping[str, str | int]


class MyDocApiError(MyDocValidationError):
    """МИС отклонила запрос (``IsSuccess=false``). Текст ошибки МИС — для разбора причины."""

    def __init__(self, message: str, status: int):
        super().__init__(message)
        self.message = message
        self.status = status


class MyDocHttp:
    def __init__(
        self,
        base_url: str,
        token: str,
        *,
        min_interval: float = 2.0,
        timeout: float = 15.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=base_url.rstrip("/") + "/",
            headers={"Authorization": token, "Accept": "application/json"},
            timeout=timeout,
            transport=transport,
        )
        self._interval = min_interval
        self._lock = asyncio.Lock()
        self._last = 0.0
        # Кэш GET: ключ — путь и параметры, значение — (срок, Data, Pagination).
        self._cache: dict[tuple[str, tuple], tuple[float, Any, Any]] = {}
        self.calls = 0

    async def aclose(self) -> None:
        await self._http.aclose()

    def forget(self, path: str) -> None:
        """Сбросить кэш пути после изменения в МИС (запись, отмена, перенос)."""
        for key in [k for k in self._cache if k[0] == path]:
            del self._cache[key]

    async def get(self, path: str, params: Params | None = None, *, ttl: float = 0) -> Any:
        data, _ = await self.get_page(path, params, ttl=ttl)
        return data

    async def get_page(
        self, path: str, params: Params | None = None, *, ttl: float = 0
    ) -> tuple[Any, Any]:
        key = (path, tuple(sorted((params or {}).items())))
        cached = self._cache.get(key)
        if ttl and cached and cached[0] > time.monotonic():
            return cached[1], cached[2]
        body = await self._send("GET", path, params=params)
        result = (body.get("Data"), body.get("Pagination"))
        if ttl:
            self._cache[key] = (time.monotonic() + ttl, *result)
        return result

    async def get_all(
        self, path: str, params: Params | None = None, *, ttl: float = 0, pages: int = 5
    ) -> list[dict]:
        """Курсорная пагинация (``NextCursor``/``HasMore``); не больше ``pages`` страниц."""
        rows: list[dict] = []
        query = dict(params or {})
        for _ in range(pages):
            data, page = await self.get_page(path, query, ttl=ttl)
            rows.extend(data or [])
            cursor = (page or {}).get("NextCursor")
            if not (page or {}).get("HasMore") or not cursor:
                break
            query["cursor"] = cursor
        return rows

    async def post(self, path: str, body: dict) -> Any:
        return (await self._send("POST", path, json=body)).get("Data")

    async def patch(self, path: str, body: dict) -> Any:
        return (await self._send("PATCH", path, json=body)).get("Data")

    async def delete(self, path: str, params: Params | None = None) -> Any:
        return (await self._send("DELETE", path, params=params)).get("Data")

    async def _send(self, method: str, path: str, **kwargs: Any) -> dict:
        async with self._lock:
            wait = self._last + self._interval - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
            try:
                response = await self._http.request(method, path, **kwargs)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                log.warning("mydoc %s /%s: нет ответа (%s)", method, path, type(exc).__name__)
                raise UnavailableError from exc
            finally:
                self._last = time.monotonic()
                self.calls += 1
        log.info("mydoc %s /%s → %s", method, path, response.status_code)
        try:
            body = response.json()
        except ValueError as exc:
            raise UnavailableError from exc
        if not isinstance(body, dict):
            raise UnavailableError
        if response.status_code == 401:
            # Токен подписчика не принят — ошибка настройки шлюза, а не пользователя.
            log.error("mydoc: токен подписчика отклонён")
            raise UnavailableError
        if response.status_code >= 500 or response.status_code == 429:
            raise UnavailableError
        if body.get("IsSuccess"):
            return body
        message = str(body.get("Error") or "")
        if response.status_code == 404:
            raise NotFoundError(message)
        if response.status_code == 403:
            raise AccessDeniedError(message)
        raise MyDocApiError(message, response.status_code)
