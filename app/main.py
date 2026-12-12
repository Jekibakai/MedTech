"""Шлюз MyDoc. Swagger UI показывает весь мобильный контракт, включая будущие методы."""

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
    clinic_care,
    context,
    doctor,
    follow_up,
    patient,
    payments,
    planner,
    profile,
    uploads,
    visit_support,
    voice,
)
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.integrations.mydoc.fake import FakeMyDocClient
from app.services.auth import Sessions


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
                "Idempotency-Key",
            ],
        )


settings = get_settings()
configure_logging(settings.log_level)
contract = Path(__file__).resolve().parents[1] / "docs/api/openapi.yaml"

app = FastAPI(title="MyDoc Gateway", version="0.1.0", docs_url=None)
install_cors(app, settings)
app.state.mydoc = FakeMyDocClient.with_visits() if settings.mydoc_use_fake else None
if settings.mydoc_use_fake:
    app.state.mydoc.faults.update(settings.mydoc_fake_faults)
    app.state.mydoc.show_codes = settings.mydoc_fake_show_codes
    app.state.mydoc.care.policies.update(settings.mydoc_fake_contact_policies)
app.state.sessions = Sessions()
install_handlers(app)
for router in (
    auth.router,
    context.router,
    patient.router,
    profile.router,
    bonuses.router,
    payments.router,
    uploads.router,
    doctor.router,
    follow_up.router,
    clinic_care.router,
    visit_support.router,
    planner.router,
    voice.router,
    assist.router,
    ai.router,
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
    return {"status": "ok", "mydoc": "fake" if settings.mydoc_use_fake else "api"}
