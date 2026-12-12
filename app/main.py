"""Шлюз MyDoc (FastAPI). Пока только служебные маршруты; API кабинетов — этапы 2–5."""

from fastapi import FastAPI

from app.core.config import get_settings
from app.core.logging import configure_logging

settings = get_settings()
configure_logging(settings.log_level)

app = FastAPI(title="MyDoc Gateway", version="0.1.0")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "mydoc": "fake" if settings.mydoc_use_fake else "api"}
