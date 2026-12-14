"""Шлюз MyDoc. Swagger UI показывает весь мобильный контракт, включая будущие методы."""

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import FileResponse, HTMLResponse

from app.api.errors import install_handlers
from app.api.routes import (
    ai,
    assist,
    auth,
    bonuses,
    chat_voice,
    clinic_care,
    context,
    digitization,
    doctor,
    drug,
    family,
    follow_up,
    intake,
    opinions,
    patient,
    payments,
    planner,
    profile,
    sharing,
    uploads,
    visit_support,
    voice,
    waitlist,
)
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.domain.angime_inbox import Inbox
from app.integrations.mydoc.factory import build_client, mode
from app.integrations.mydoc.fake import FakeMyDocClient
from app.integrations.mydoc.fake.check_ins import tick
from app.integrations.notifications import Delivery
from app.services.angime import seed as angime_seed
from app.services.auth import Sessions
from app.services.notifications import Alerts
from app.web.api import install_web


def install_cors(server: FastAPI, config: Settings) -> None:
    if config.panel_origin:
        server.add_middleware(
            CORSMiddleware,
            allow_origins=[config.panel_origin],
            allow_methods=["GET", "POST", "PUT", "PATCH"],
            allow_headers=[
                "Authorization",
                "Content-Type",
                "X-Role",
                "X-Clinic-Id",
                "X-Branch-Id",
                "X-Angime-Voice",
                "Idempotency-Key",
            ],
        )


@asynccontextmanager
async def lifespan(server: FastAPI):
    client = getattr(server.state, "mydoc", None)
    if not isinstance(client, FakeMyDocClient):
        yield
        return
    async with asyncio.TaskGroup() as group:
        server.state.alerts = Alerts(Delivery(get_settings()), server.state.sessions)
        sender = group.create_task(server.state.alerts.run(client))
        ticker = group.create_task(tick(client))
        web = getattr(server.state, "web", None)
        radar = group.create_task(web.radar.run()) if web else None
        try:
            yield
        finally:
            ticker.cancel()
            if radar:
                radar.cancel()
            sender.cancel()


settings = get_settings()
configure_logging(settings.log_level)
contract = Path(__file__).resolve().parents[1] / "docs/api/openapi.yaml"

app = FastAPI(title="MyDoc Gateway", version="0.1.0", docs_url=None, lifespan=lifespan)
install_cors(app, settings)
app.state.mydoc = build_client(settings)
app.state.sessions = Sessions()
app.state.angime = Inbox()
if isinstance(app.state.mydoc, FakeMyDocClient):
    angime_seed(app.state.angime)
install_handlers(app)
for router in (
    auth.router,
    context.router,
    opinions.router,
    patient.router,
    profile.router,
    bonuses.router,
    chat_voice.router,
    payments.router,
    uploads.router,
    digitization.router,
    sharing.router,
    doctor.router,
    drug.router,
    follow_up.router,
    clinic_care.router,
    visit_support.router,
    intake.router,
    planner.router,
    voice.router,
    assist.router,
    ai.router,
    waitlist.router,
    family.router,
):
    app.include_router(router, prefix="/api/v1")


@app.get("/openapi.yaml", include_in_schema=False)
async def openapi_yaml() -> FileResponse:
    return FileResponse(contract, media_type="application/yaml")


@app.get("/docs", include_in_schema=False)
async def docs() -> HTMLResponse:
    return get_swagger_ui_html(openapi_url="/openapi.yaml", title="MyDoc Gateway · API v0")


@app.get("/health", summary="Состояние шлюза")
async def health() -> dict[str, str]:
    # live — клиника «MD» через API MyDoc, остальные клиники — демо (`live_clinics`).
    info = {"status": "ok", "mydoc": mode(settings)}
    if info["mydoc"] == "live":
        info["live_clinics"] = "md"
    return info


# Mount after the mobile routes so existing bearer clients retain their contract.
app.state.web = install_web(
    app,
    settings.web_demo if settings.web_demo is not None else settings.environment == "local",
    panel_origin=settings.panel_origin,
)
