"""Панель Angime для администратора клиники (ТЗ v3, стр. 15–17).

Очередь общая с мобильным чатом шлюза: пациент пишет в приложении, сотрудник отвечает здесь.
Регистратор видит только диалоги своего филиала. Руководитель — только отчёт.
"""

from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.domain.angime_inbox import (
    Dialog,
    DialogClosed,
    DialogView,
    Inbox,
    Mode,
    Outcome,
    Report,
    VersionConflict,
    view,
)
from app.services import angime
from app.web.core import Context, Web, require

router = APIRouter(tags=["Angime · панель администратора"])


class Row(BaseModel):
    id: str
    patient_label: str
    mode: Mode
    waiting_staff: bool
    handoff_reason: str | None
    last_text: str
    last_sender: str
    updated_at: str
    outcome: Outcome | None
    closed: bool
    has_draft: bool


class Reply(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=2000)
    expected_version: int


class ModeChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Mode
    expected_version: int


class Close(BaseModel):
    model_config = ConfigDict(extra="forbid")
    outcome: Outcome
    expected_version: int


class Defaults(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Mode


class Settings(BaseModel):
    mode: Mode
    channels: list[str]
    external_channels: Literal["not_connected"] = "not_connected"


def inbox(ctx: Context) -> Inbox:
    return angime.inbox_of(ctx.workspace.gateway.state)


def dialog(ctx: Context, dialog_id: str) -> Dialog:
    require(ctx, "registrar")
    found = inbox(ctx).get(dialog_id, ctx.clinic, ctx.branch)
    if found is None:
        # Чужой филиал неотличим от несуществующего диалога.
        raise HTTPException(404, "not_found")
    return found


def guarded(action):
    try:
        action()
    except VersionConflict:
        raise HTTPException(409, "version") from None
    except DialogClosed:
        raise HTTPException(409, "closed") from None


@router.get("/clinic/angime/dialogs")
async def dialogs(ctx: Web) -> list[Row]:
    require(ctx, "registrar")
    rows = []
    for d in inbox(ctx).queue(ctx.clinic, ctx.branch):
        last = d.messages[-1] if d.messages else None
        rows.append(
            Row(
                id=d.id,
                patient_label=d.patient_label,
                mode=d.mode,
                waiting_staff=d.waiting,
                handoff_reason=d.handoff_reason,
                last_text=last.text[:140] if last else "",
                last_sender=last.sender_type if last else "",
                updated_at=(last.at if last else d.created_at).isoformat(),
                outcome=d.outcome,
                closed=d.closed,
                has_draft=d.draft is not None,
            )
        )
    return rows


@router.get("/clinic/angime/dialogs/{dialog_id}")
async def one(ctx: Web, dialog_id: str) -> DialogView:
    return view(dialog(ctx, dialog_id))


@router.post("/clinic/angime/dialogs/{dialog_id}/reply")
async def reply(ctx: Web, dialog_id: str, body: Reply) -> DialogView:
    """Сотрудник отправляет ответ — свой или отредактированный черновик ИИ."""
    d = dialog(ctx, dialog_id)
    guarded(lambda: inbox(ctx).staff_reply(d, body.text, body.expected_version, angime.now()))
    return view(d)


@router.post("/clinic/angime/dialogs/{dialog_id}/mode")
async def mode(ctx: Web, dialog_id: str, body: ModeChange) -> DialogView:
    d = dialog(ctx, dialog_id)
    guarded(lambda: inbox(ctx).set_mode(d, body.mode, body.expected_version))
    return view(d)


@router.post("/clinic/angime/dialogs/{dialog_id}/close")
async def close(ctx: Web, dialog_id: str, body: Close) -> DialogView:
    d = dialog(ctx, dialog_id)
    guarded(lambda: inbox(ctx).close(d, body.outcome, body.expected_version))
    return view(d)


@router.get("/clinic/angime/settings")
async def settings(ctx: Web) -> Settings:
    require(ctx, "registrar", "manager")
    current = inbox(ctx).defaults.get((ctx.clinic, ctx.branch), "auto")
    return Settings(mode=current, channels=["mobile"])


@router.post("/clinic/angime/settings")
async def change_settings(ctx: Web, body: Defaults) -> Settings:
    """Режим для новых диалогов филиала. Открытые диалоги сохраняют свой режим."""
    require(ctx, "manager")
    inbox(ctx).defaults[(ctx.clinic, ctx.branch)] = body.mode
    return Settings(mode=body.mode, channels=["mobile"])


@router.get("/clinic/angime/report")
async def report(ctx: Web) -> Report:
    require(ctx, "registrar", "manager")
    alerts = getattr(ctx.workspace.gateway.state, "alerts", None)
    freed, refilled = alerts.waitlist.counts(ctx.clinic, ctx.branch) if alerts else (0, 0)
    return inbox(ctx).report(ctx.clinic, ctx.branch, freed, refilled)
