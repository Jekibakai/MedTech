"""Организационный чат Angime. Медицинские диалоги сюда не подмешиваются."""

from datetime import date
from decimal import Decimal
from functools import lru_cache
from typing import Annotated, Literal, Self

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.ai.agent import AgentLimits, BookingAgent
from app.ai.agent import ChatRequest as AgentRequest
from app.ai.context import MAX_MESSAGE_CHARS, MAX_MESSAGES, provider_text
from app.ai.factory import build_provider
from app.ai.generator import ContextMessage, GenerationError
from app.ai.planner import planner_intent
from app.ai.prompts import HANDOFF_REPLY
from app.ai.providers.base import LLMProvider
from app.api.dependencies import MyDoc, require_role
from app.core.config import DEFAULT_AI_PRICING, get_settings
from app.domain.angime_inbox import InboxMessage
from app.domain.handoff import forced_handoff
from app.domain.planner import PlanSearch
from app.integrations.mydoc.client import MyDocError
from app.integrations.mydoc.fake import FakeMyDocClient
from app.integrations.mydoc.models import RequestContext
from app.services import angime
from app.services.chat_voice import voice_state

router = APIRouter(tags=["Чат"])
ChatContext = Annotated[RequestContext, Depends(require_role("patient", "chat"))]


class ChatMessage(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    sender_type: Literal["patient", "ai", "admin"]
    text: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    language: Literal["ru", "kk"]
    messages: list[ChatMessage] = Field(min_length=1, max_length=MAX_MESSAGES)

    @model_validator(mode="after")
    def last_is_patient(self) -> Self:
        if self.messages[-1].sender_type != "patient":
            raise ValueError("Последнее сообщение должно быть от пациента")
        return self


class Offer(BaseModel):
    slot_id: str
    clinic_id: str
    branch_id: str
    clinic: str
    branch: str | None
    address: str | None
    doctor: str
    specialty: str
    service: str
    date: date
    time: str
    duration_minutes: int
    price: str


class ChatReply(BaseModel):
    reply: str
    offers: list[Offer]
    handoff_reason: str | None
    planner: PlanSearch | None = None


ASK_PRICE = {
    "ru": "цену уточните у администратора",
    "kk": "бағасын әкімшіден нақтылаңыз",
}


def _offer_line(offer: Offer, price: str) -> str:
    return (
        f"{offer.date:%d.%m} {offer.time} · {offer.clinic}, {offer.branch} · "
        f"{offer.doctor} · {offer.service} · {price}"
    )


def offer_summary(offers: list[Offer], unpriced: list[Offer], language: str) -> str:
    """Берём весь вариант из одной записи МИС, включая цену, адрес и врача.

    Вариант без цены в МИС показываем без кнопки и с просьбой уточнить цену (правило 6).
    """
    lines = [_offer_line(o, f"{Decimal(o.price):,f}".replace(",", " ") + " ₸") for o in offers]
    lines += [_offer_line(o, ASK_PRICE[language]) for o in unpriced]
    if offers:
        lines.append(
            "Уақытты таңдап, жазылуды растаңыз."
            if language == "kk"
            else "Выберите время и подтвердите запись."
        )
    return "\n".join(lines)


class AIUnavailable(MyDocError):
    code = "ai_unavailable"


@lru_cache
def chat_provider() -> LLMProvider | None:
    return build_provider(get_settings())


@router.post("/chat", operation_id="chat", summary="Ответ Angime и варианты записи")
async def chat(
    body: ChatRequest,
    request: Request,
    ctx: ChatContext,
    client: MyDoc,
    provider: Annotated[LLMProvider | None, Depends(chat_provider)],
) -> ChatReply:
    reply = await _reply(body, request, ctx, client, provider)
    if "voice_angime" in ctx.features:
        voice_state(request.app.state).allow(ctx, body.language, reply.reply)
    return reply


async def _reply(
    body: ChatRequest,
    request: Request,
    ctx: RequestContext,
    client: MyDoc,
    provider: LLMProvider | None,
) -> ChatReply:
    inbox = angime.inbox_of(request.app.state)
    # Для голосового хода в очереди остаётся только факт обращения, без расшифровки.
    incoming = body.messages[-1].text
    if request.headers.get("X-Angime-Voice") == "1":
        incoming = "[Дауыстық сұрау]" if body.language == "kk" else "[Голосовой запрос]"
    dialog = await angime.incoming(inbox, client, ctx, body.language, incoming)
    if dialog.mode == "manual":
        # Диалог ведёт сотрудник: автоответы приостановлены (стр. 15, «Ручной»).
        reason = dialog.handoff_reason or "manual"
        return ChatReply(reply=angime.STAFF_REPLY[body.language], offers=[], handoff_reason=reason)
    handoff = forced_handoff(body.messages[-1].text)
    if handoff:
        inbox.hand_off(dialog, handoff.reason)
        return ChatReply(
            reply=HANDOFF_REPLY[body.language], offers=[], handoff_reason=handoff.reason
        )
    previous = next(
        (m.text for m in reversed(body.messages[:-1]) if m.sender_type == "patient"), None
    )
    suggestion = await planner_intent(
        client, ctx, body.messages[-1].text, body.language, previous=previous
    )
    if suggestion:
        inbox.ai_reply(dialog, suggestion.reply, angime.now(), [])
        return ChatReply(
            reply=suggestion.reply, offers=[], handoff_reason=None, planner=suggestion.planner
        )
    if provider is None:
        raise AIUnavailable
    agent = BookingAgent(
        provider,
        client,
        limits=AgentLimits.from_settings(get_settings()),
        pricing=DEFAULT_AI_PRICING,
        now=(lambda: client.now) if isinstance(client, FakeMyDocClient) else None,
    )
    request = AgentRequest(
        patient_id=ctx.user_id,
        messages=[ContextMessage(m.sender_type, provider_text(m.text)) for m in body.messages],
        languages=(body.language,),
        booking_clinic_id=ctx.clinic_id,
    )
    try:
        result = await agent.generate(request)
    except GenerationError:
        raise AIUnavailable from None
    if result.handoff_reason:
        inbox.hand_off(dialog, result.handoff_reason)
        return ChatReply(
            reply=HANDOFF_REPLY[body.language], offers=[], handoff_reason=result.handoff_reason
        )
    offers = [Offer(**o) for o in result.offers]
    unpriced = [Offer(**o) for o in result.unpriced]
    text = offer_summary(offers, unpriced, body.language) if offers or unpriced else result.text
    slots = [o.slot_id for o in [*offers, *unpriced]]
    if dialog.mode == "review":
        # «С проверкой»: черновик и сверенные с API сведения уходят администратору.
        facts = angime.offer_facts([*result.offers, *result.unpriced], body.language)
        inbox.review(dialog, text, facts, slots)
        return ChatReply(reply=angime.REVIEW_REPLY[body.language], offers=[], handoff_reason=None)
    inbox.ai_reply(dialog, text, angime.now(), slots)
    return ChatReply(reply=text, offers=offers, handoff_reason=None)


class StaffMessages(BaseModel):
    mode: Literal["auto", "review", "manual"] | None
    messages: list[InboxMessage]


@router.get("/chat/inbox", operation_id="chatInbox", summary="Ответы администратора в чате Angime")
async def chat_inbox(request: Request, ctx: ChatContext) -> StaffMessages:
    inbox = angime.inbox_of(request.app.state)
    dialog = inbox.current(ctx.clinic_id, ctx.branch_id, ctx.user_id)
    if dialog is None:
        return StaffMessages(mode=None, messages=[])
    staff = [m for m in dialog.messages if m.sender_type == "admin"]
    return StaffMessages(mode=dialog.mode, messages=staff)
