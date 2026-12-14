"""Организационные действия филиала. У интеграции Green отдельная аутентификация."""

import secrets
from datetime import date, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from app.domain.no_show import Settings
from app.integrations import green_radar
from app.integrations.mydoc.client import MyDocError
from app.web.core import Web, require

router = APIRouter(tags=["Радар неявок"])
WEBHOOK = "/integrations/green/webhook"
Language = Literal["ru", "kk"]


class Confirm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    visit_ids: list[str] = Field(min_length=1, max_length=200)


class DemoReply(BaseModel):
    model_config = ConfigDict(extra="forbid")
    visit_id: str
    answer: Literal["1", "2", "3"]


def selected(ctx, day):
    require(ctx, "manager", "registrar")
    today = ctx.workspace.radar.now(ctx.branch).date()
    day = day or today + timedelta(days=1)
    if not today <= day <= today + timedelta(days=90):
        raise HTTPException(422, "day")
    return day


@router.get("/clinic/radar")
async def board(ctx: Web, day: date | None = None, language: Language = "ru"):
    return await ctx.workspace.radar.board(ctx, selected(ctx, day), language)


@router.post("/clinic/radar/confirm")
async def confirm(ctx: Web, body: Confirm, day: date | None = None, language: Language = "ru"):
    return await ctx.workspace.radar.confirm(ctx, selected(ctx, day), language, body.visit_ids)


@router.post("/clinic/radar/demo-reply")
async def simulate(ctx: Web, body: DemoReply, day: date | None = None):
    if ctx.live or ctx.branch != "arai-center":
        raise HTTPException(403, "forbidden")
    radar = ctx.workspace.radar
    item = radar.attempts.get((ctx.branch, body.visit_id))
    if not item or item.day != selected(ctx, day) or item.status not in {"sent", "select"}:
        raise HTTPException(409, "stale")
    try:
        await radar.reply(item, body.answer)
    except MyDocError:
        radar.handoff(item)
        raise HTTPException(409, "stale") from None
    return dict(status=item.status, slots=radar.slots(item))


@router.get("/clinic/radar/report")
async def report(ctx: Web, to: date, start: Annotated[date, Query(alias="from")]):
    require(ctx, "manager", "registrar")
    if not 0 <= (to - start).days <= 90 or to == date.max:
        raise HTTPException(422, "period")
    return await ctx.workspace.radar.report(ctx, start, to)


@router.get("/clinic/radar/settings")
async def settings(ctx: Web) -> Settings:
    require(ctx, "manager")
    return ctx.workspace.radar.options(ctx.branch)


@router.post("/clinic/radar/settings")
async def update(ctx: Web, body: Settings) -> Settings:
    require(ctx, "manager")
    radar = ctx.workspace.radar
    radar.settings[ctx.branch] = body
    radar.history.pop(ctx.branch, None)
    return body


@router.post(WEBHOOK)
async def webhook(request: Request, payload: dict):
    radar = request.app.state.radar
    config = radar.config
    secret = config.green_webhook_secret
    instance = payload.get("instanceData")
    if not (
        radar.channel.green
        and secret
        and secrets.compare_digest(
            request.headers.get("authorization", "").encode(),
            b"Bearer " + secret.get_secret_value().encode(),
        )
        and isinstance(instance, dict)
        and str(instance.get("idInstance")) == config.green_api_instance_id
    ):
        raise HTTPException(403, "forbidden")
    if answer := green_radar.incoming(payload):
        await radar.receive(answer)
    return {"ok": True}
