"""Инструменты помощника записи (по образцу Angime `ai/tools.py`, C-02 §7).

Модель передаёт только аргументы запроса; пациента задаёт шлюз (`ToolRunner`). Все
данные — из API MyDoc в этом ходе. Инструментов, которые создают запись, нет: ИИ
готовит вариант (`prepare_booking` перепроверяет слот), а запись создаёт MyDoc по
кнопке «Подтвердить запись» в приложении (ТЗ стр. 14).

Результат — `{"ok": true, "data": ...}` или `{"ok": false, "error": {"code", "message"}}`;
ошибки — короткие и без внутренних деталей.
"""

import json
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from app.ai.guardrails import FactsBuilder, times_in_text
from app.ai.providers.base import ToolCall, ToolSpec
from app.core.logging import get_logger
from app.integrations.mydoc.client import (
    AccessDeniedError,
    MyDocClient,
    MyDocError,
    UnavailableError,
)
from app.integrations.mydoc.models import Access, Clinic, RequestContext, Slot

log = get_logger(__name__)
MAX_SLOTS = 8
MAX_DAYS = 31
HANDOFF_REASONS = (
    "patient_request",
    "complaint",
    "existing_booking",
    "payment_or_documents",
    "no_free_time",
    "cannot_help",
)

_NULLABLE_STR = {"type": ["string", "null"]}


def _schema(properties: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


TOOLS: list[ToolSpec] = [
    ToolSpec(
        "list_clinics",
        "Клиники и филиалы, доступные пациенту: названия, адреса.",
        _schema({}),
    ),
    ToolSpec(
        "search_services",
        "Найти услуги (приём специалиста, анализ, УЗИ) и их цены. В query — специальность или "
        "услуга по-русски («терапевт», «анализ крови»).",
        _schema(
            {
                "query": {"type": "string"},
                "clinic_id": {**_NULLABLE_STR, "description": "Клиника или null — все"},
            }
        ),
    ),
    ToolSpec(
        "find_free_slots",
        "Свободное время по услуге или специальности во всех клиниках пациента (или в одной). "
        "Возвращает до 8 вариантов: клиника, филиал, адрес, врач, время, цена, slot_id.",
        _schema(
            {
                "query": {"type": "string", "description": "Специальность или услуга по-русски"},
                "date_from": {"type": "string", "description": "YYYY-MM-DD"},
                "date_to": {"type": "string", "description": "YYYY-MM-DD, не дальше 31 дня"},
                "time_from": {**_NULLABLE_STR, "description": "HH:MM или null"},
                "time_to": {**_NULLABLE_STR, "description": "HH:MM или null"},
                "clinic_id": _NULLABLE_STR,
            }
        ),
    ),
    ToolSpec(
        "prepare_booking",
        "Перепроверить, что время ещё свободно, и показать пациенту карточку варианта с "
        "кнопкой «Подтвердить запись». Саму запись создаёт MyDoc по кнопке.",
        _schema({"slot_id": {"type": "string"}}),
    ),
    ToolSpec(
        "get_my_bookings",
        "Предстоящие записи пациента: клиника, врач, время, статус.",
        _schema({}),
    ),
    ToolSpec(
        "handoff_to_admin",
        "Передать диалог администратору клиники.",
        _schema(
            {
                "reason": {"type": "string", "enum": list(HANDOFF_REASONS)},
                "note": {**_NULLABLE_STR, "description": "Коротко: что нужно пациенту"},
            }
        ),
    ),
]

ERROR_TEXT = {
    "not_found": "Такого варианта нет. Найди время через поиск свободных слотов.",
    "slot_taken": "Это время уже заняли. Найди и предложи пациенту другие варианты.",
    "access_denied": "Эти данные пациенту недоступны — передай администратору.",
    "invalid_dates": "Неверные даты: формат YYYY-MM-DD, период не больше 31 дня, не в прошлом.",
    "invalid_time": "Неверное время: формат HH:MM.",
    "mydoc_unavailable": "MyDoc сейчас не отвечает. Скажи пациенту, что уточнишь позже.",
    "mydoc_error": "Не получилось получить данные MyDoc. Предложи администратора.",
    "invalid_arguments": "Неверные аргументы инструмента.",
}


class _ToolFailure(Exception):
    def __init__(self, code: str, extra: dict[str, Any] | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.extra = extra or {}


def _ok(data: dict[str, Any]) -> dict[str, Any]:
    return {"ok": True, "data": data}


def _date(value: Any) -> date:
    try:
        return date.fromisoformat(str(value))
    except ValueError as exc:
        raise _ToolFailure("invalid_dates") from exc


def _time(value: Any) -> time | None:
    if value in (None, ""):
        return None
    try:
        return time.fromisoformat(str(value))
    except ValueError as exc:
        raise _ToolFailure("invalid_time") from exc


@dataclass
class ToolRunner:
    client: MyDocClient
    patient_id: str
    today: date
    timezone: ZoneInfo
    now: datetime | None = None
    booking_clinic_id: str | None = None
    facts: FactsBuilder = field(default_factory=FactsBuilder)
    trace: list[dict[str, Any]] = field(default_factory=list)
    offers: list[dict[str, Any]] = field(default_factory=list)
    # Свободное время без цены в МИС: кнопки нет, цену уточняет администратор (правило 6).
    unpriced: list[dict[str, Any]] = field(default_factory=list)
    handoff_reason: str | None = None
    _branches: dict[tuple[str, str], RequestContext] = field(default_factory=dict)
    _clinics: dict[str, Clinic] | None = None
    _access: Access | None = None
    _found: list[dict[str, Any]] = field(default_factory=list)
    _prepared: bool = False

    async def run(self, call: ToolCall) -> dict[str, Any]:
        try:
            arguments = json.loads(call.arguments or "{}")
            if not isinstance(arguments, dict):
                raise _ToolFailure("invalid_arguments")
            handler = getattr(self, f"_tool_{call.name}", None)
            if handler is None:
                raise _ToolFailure("invalid_arguments")
            result: dict[str, Any] = _ok(await handler(**arguments))
        except _ToolFailure as failure:
            result = self._error(failure.code, failure.extra)
        except UnavailableError:
            result = self._error("mydoc_unavailable")
        except MyDocError as exc:
            result = self._error(exc.code if exc.code in ERROR_TEXT else "mydoc_error")
        except (TypeError, json.JSONDecodeError):
            result = self._error("invalid_arguments")
        except Exception as exc:  # внутренние детали модели не показываются
            log.error("ai_tool_failed", tool=call.name, error=type(exc).__name__)
            result = {
                "ok": False,
                "error": {
                    "code": "internal_error",
                    "message": "Не получилось. Предложи администратора.",
                },
            }
        self.trace.append(
            {
                "name": call.name,
                "ok": result["ok"],
                "code": None if result["ok"] else result["error"]["code"],
                "arguments": _safe_arguments(call.arguments),
            }
        )
        return result

    @staticmethod
    def _error(code: str, extra: dict[str, Any] | None = None) -> dict[str, Any]:
        return {
            "ok": False,
            "error": {"code": code, "message": ERROR_TEXT.get(code, code), **(extra or {})},
        }

    # --- клиники ---

    async def check_access(self) -> None:
        """Останавливаем весь ход, если во время генерации отозваны права."""
        access = await self.client.access(self.patient_id)
        if access.user_id != self.patient_id or self._access != access:
            raise AccessDeniedError

    async def clinics(self) -> dict[str, Clinic]:
        if self._clinics is None:
            found = await self.client.patient_clinics(self.patient_id)
            access = await self.client.access(self.patient_id)
            if access.user_id != self.patient_id:
                raise AccessDeniedError
            self._access = access
            self._branches = {
                (clinic.id, b.id): RequestContext(
                    self.patient_id, "patient", clinic.id, b.id, b.features
                )
                for role in access.roles
                if role.role == "patient"
                for clinic in role.clinics
                for b in clinic.branches
                if "chat" in b.features and "booking" in b.features
            }
            self._clinics = {}
            for clinic in found:
                branches = tuple(b for b in clinic.branches if (clinic.id, b.id) in self._branches)
                if branches:
                    self._clinics[clinic.id] = replace(clinic, branches=branches)
            for clinic in self._clinics.values():
                for branch in clinic.branches:
                    self.facts.business_text.append(
                        f"{clinic.name}, {branch.name}: {branch.address}"
                    )
        return self._clinics

    async def clinics_payload(self) -> list[dict[str, Any]]:
        return [
            {
                "clinic_id": c.id,
                "name": c.name,
                "branches": [{"name": b.name, "address": b.address} for b in c.branches],
            }
            for c in (await self.clinics()).values()
        ]

    async def _tool_list_clinics(self) -> dict[str, Any]:
        return {"clinics": await self.clinics_payload()}

    async def _known_clinic(self, clinic_id: str | None) -> str | None:
        if clinic_id in (None, ""):
            return None
        if clinic_id not in await self.clinics():
            raise _ToolFailure("not_found")
        return clinic_id

    # --- услуги и время ---

    async def _tool_search_services(self, query: str, clinic_id: str | None) -> dict[str, Any]:
        clinic_id = await self._known_clinic(clinic_id)
        clinics = await self.clinics()
        services = {
            (service.clinic_id, service.id): service
            for ctx in self._branches.values()
            if clinic_id is None or ctx.clinic_id == clinic_id
            for service in await self.client.patient_services(ctx, query)
            if service.clinic_id == ctx.clinic_id
        }.values()
        self.facts.add_money(s.price for s in services)
        return {
            "services": [
                {
                    "clinic": clinics[s.clinic_id].name,
                    "clinic_id": s.clinic_id,
                    "name": s.name,
                    "price": str(s.price) if s.price is not None else "уточнит администратор",
                    "duration_minutes": s.duration_minutes,
                }
                for s in services
            ]
        }

    async def _tool_find_free_slots(
        self,
        query: str,
        date_from: str,
        date_to: str,
        time_from: str | None,
        time_to: str | None,
        clinic_id: str | None,
    ) -> dict[str, Any]:
        day_from, day_to = _date(date_from), _date(date_to)
        if day_to < day_from or day_to < self.today or (day_to - day_from).days > MAX_DAYS:
            raise _ToolFailure("invalid_dates")
        day_from = max(day_from, self.today)
        clinic_id = await self._known_clinic(clinic_id)
        await self.clinics()
        slots = [
            s
            for s in await self.client.free_slots(
                query=query,
                day_from=day_from,
                day_to=day_to,
                time_from=_time(time_from),
                time_to=_time(time_to),
                clinic_id=clinic_id,
            )
            if (s.clinic_id, s.branch_id) in self._branches and self._future(s)
        ][:MAX_SLOTS]
        self.facts.slots_checked = True  # и «свободного времени нет» — тоже сведения
        self._found = [await self._slot_payload(s) for s in slots]
        return {"slots": self._found}

    async def _slot_payload(self, slot: Slot) -> dict[str, Any]:
        clinic = (await self.clinics())[slot.clinic_id]
        branch = next((b for b in clinic.branches if b.id == slot.branch_id), None)
        doctor = await self.client.get_doctor(slot.doctor_id)
        service = await self.client.get_service(slot.service_id)
        local = slot.start.astimezone(self.timezone)
        self.facts.add_money([slot.price])
        self.facts.add_time(local.strftime("%H:%M"))
        return {
            "slot_id": slot.id,
            "clinic_id": slot.clinic_id,
            "branch_id": slot.branch_id,
            "clinic": clinic.name,
            "branch": branch.name if branch else None,
            "address": branch.address if branch else None,
            "doctor": doctor.name,
            "specialty": doctor.specialty,
            "service": service.name,
            "date": local.date().isoformat(),
            "time": local.strftime("%H:%M"),
            "duration_minutes": slot.duration_minutes,
            "price": str(slot.price) if slot.price is not None else "уточнит администратор",
        }

    def _future(self, slot: Slot) -> bool:
        if self.now:
            return slot.start > self.now
        return slot.start.astimezone(self.timezone).date() >= self.today

    async def _tool_prepare_booking(self, slot_id: str) -> dict[str, Any]:
        self._prepared = True
        self.offers = [o for o in self.offers if o["slot_id"] != slot_id]
        slot = await self.client.get_slot(slot_id)  # перепроверка прямо перед предложением
        if slot is None:
            self.facts.slots_checked = True
            raise _ToolFailure("slot_taken")
        await self.clinics()
        if (slot.clinic_id, slot.branch_id) not in self._branches or not self._future(slot):
            raise _ToolFailure("access_denied")
        self.facts.slots_checked = True
        offer = await self._slot_payload(slot)
        self.offers.append(offer)
        return {
            "offer": offer,
            "next": "Покажи вариант и скажи, что запись можно подтвердить кнопкой под ним.",
        }

    async def refresh_offers(self, text: str) -> bool:
        """После последнего ответа LLM исключить устаревшие карточки и цены."""
        candidates = self.offers
        if not self._prepared and self._found and times_in_text(text):
            # Модель могла сравнить варианты, ещё не вызвав prepare_booking.
            candidates = self._found
        self.offers, self.unpriced = [], []
        for offer in candidates[:3]:
            slot = await self.client.get_slot(offer["slot_id"])
            if not slot or not self._future(slot):
                continue
            if (slot.clinic_id, slot.branch_id) not in self._branches:
                raise AccessDeniedError
            if await self._slot_payload(slot) != offer:
                continue
            (self.offers if slot.price is not None else self.unpriced).append(offer)
        return not (candidates or self._prepared) or bool(self.offers or self.unpriced)

    async def _tool_get_my_bookings(self) -> dict[str, Any]:
        items = []
        await self.clinics()
        for booking in await self.client.patient_bookings(self.patient_id):
            ctx = self._branches.get((booking.slot.clinic_id, booking.slot.branch_id))
            if not ctx or "visits" not in ctx.features or booking.patient_id != self.patient_id:
                continue
            if (
                booking.status not in ("confirmed", "created")
                or not self._future(booking.slot)
                or (self.booking_clinic_id and booking.slot.clinic_id != self.booking_clinic_id)
            ):
                continue
            payload = await self._slot_payload(booking.slot)
            payload.pop("slot_id", None)
            items.append({**payload, "status": booking.status})
            self.facts.booking_ids.add(booking.id)
        return {"bookings": items}

    async def _tool_handoff_to_admin(self, reason: str, note: str | None) -> dict[str, Any]:
        if reason not in HANDOFF_REASONS:
            reason = "cannot_help"
        self.handoff_reason = reason
        return {"handed_off": True, "next": "Коротко скажи, что подключаешь администратора."}


def _safe_arguments(raw: str) -> dict[str, Any]:
    """Трасса без личных данных: свободный текст пациента маскируется."""
    try:
        arguments = json.loads(raw or "{}")
    except json.JSONDecodeError:
        return {}
    if not isinstance(arguments, dict):
        return {}
    for key in ("note", "query"):
        if arguments.get(key):
            arguments[key] = "***"
    return arguments
