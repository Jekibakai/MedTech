"""Очередь диалогов Angime для администратора клиники (ТЗ v3, стр. 15–17).

Хранит только организационную переписку о записи — без медкарт, протоколов и расписаний.
Права, клиника и филиал проверяются в роутерах; здесь — чистая логика без HTTP.
"""

import re
from dataclasses import dataclass, field
from datetime import datetime
from itertools import count
from typing import Literal

from pydantic import BaseModel, Field

Mode = Literal["auto", "review", "manual"]
Outcome = Literal["booked", "waitlist", "info"]
Sender = Literal["patient", "ai", "admin"]
MAX_MESSAGES = 200


class InboxMessage(BaseModel):
    sender_type: Sender
    text: str
    at: datetime


class Fact(BaseModel):
    """Сведение, которое ИИ сверил с API MyDoc перед черновиком."""

    label: str
    value: str


class Dialog(BaseModel):
    id: str
    clinic_id: str
    branch_id: str
    patient_id: str
    patient_label: str
    channel: Literal["mobile"] = "mobile"
    language: Literal["ru", "kk"] = "ru"
    mode: Mode = "auto"
    version: int = 1
    created_at: datetime
    messages: list[InboxMessage] = Field(default_factory=list)
    draft: str | None = None
    draft_source: Literal["ai", "template"] | None = None
    facts: list[Fact] = Field(default_factory=list)
    handoff_reason: str | None = None
    offers: list[str] = Field(default_factory=list)
    booking_id: str | None = None
    outcome: Outcome | None = None
    accepted_by_staff: bool = False
    first_response_at: datetime | None = None
    closed: bool = False

    @property
    def waiting(self) -> bool:
        """Нужен сотрудник: передан человеку или ждёт проверки черновика."""
        return not self.closed and (self.mode != "auto" or self.handoff_reason is not None)


class DialogView(Dialog):
    wishes: list[str]
    waiting_staff: bool


class Report(BaseModel):
    branch_id: str
    channel: str
    dialogs: int
    first_response_seconds: int | None
    booked_share: float | None
    staff_share: float | None
    freed_slots: int
    refilled_slots: int
    refilled_share: float | None


# --- пожелания пациента: только организационные признаки ---------------------------------

_MONTHS = (
    r"январ\w*|феврал\w*|март\w*|апрел\w*|ма[йя]\w*|июн\w*|июл\w*|август\w*|сентябр\w*"
    r"|октябр\w*|ноябр\w*|декабр\w*|қаңтар\w*|ақпан\w*|наурыз\w*|сәуір\w*|мамыр\w*"
    r"|маусым\w*|шілде\w*|тамыз\w*|қыркүйек\w*|қазан\w*|қараша\w*|желтоқсан\w*"
)
_DATE = re.compile(rf"\b(\d{{1,2}})[-\s]*(?:{_MONTHS})", re.IGNORECASE)
_PATTERNS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    ("утро", "таңертең", re.compile(r"утр\w*|до обеда|түске дейін|таңерт\w*", re.IGNORECASE)),
    ("вечер", "кешке", re.compile(r"вечер\w*|после обеда|кешк\w*|түстен кейін", re.IGNORECASE)),
    ("перенос", "ауыстыру", re.compile(r"перен[её]с\w*|перенест\w*|ауыстыр\w*", re.IGNORECASE)),
    ("отмена", "болдырмау", re.compile(r"отмен\w*|болдырма\w*", re.IGNORECASE)),
    ("лист ожидания", "күту тізімі", re.compile(r"подожд\w*|ожидани\w*|күт\w*", re.IGNORECASE)),
    ("цена", "баға", re.compile(r"цен\w*|стоимост\w*|сколько стоит|баға\w*", re.IGNORECASE)),
    ("адрес", "мекенжай", re.compile(r"адрес\w*|где находит\w*|мекенжай\w*", re.IGNORECASE)),
)
_SPECIALISTS = re.compile(
    r"терапевт\w*|педиатр\w*|кардиолог\w*|гинеколог\w*|невролог\w*|лор\b|окулист\w*"
    r"|офтальмолог\w*|стоматолог\w*|анализ\w*|талдау\w*",
    re.IGNORECASE,
)


def wishes(dialog: Dialog) -> list[str]:
    """Сводка пожеланий для администратора: дата, время суток, специалист, тип запроса."""
    kk = dialog.language == "kk"
    found: list[str] = []
    for message in dialog.messages:
        if message.sender_type != "patient":
            continue
        text = message.text
        found += [m.group(0).lower() for m in _DATE.finditer(text)]
        found += [m.group(0).lower() for m in _SPECIALISTS.finditer(text)]
        found += [kk_label if kk else ru for ru, kk_label, rx in _PATTERNS if rx.search(text)]
    return list(dict.fromkeys(found))


def handoff_draft(dialog: Dialog) -> str:
    """Шаблон ответа сотрудника. Без утверждений о враче, цене и времени — их сверяет человек."""
    asked = wishes(dialog)
    if dialog.language == "kk":
        if "ауыстыру" in asked or "күту тізімі" in asked:
            return (
                "Сәлеметсіз бе! Қалаған уақытта бос орын әзірге жоқ. Сізді күту тізіміне "
                "қоса аламын: орын босаса, ұсыныс келеді, ал қазіргі жазылуыңыз "
                "ауыстырылғанша сақталады."
            )
        return "Сәлеметсіз бе! Мен емхана әкімшісімін. Ыңғайлы күн мен уақытты нақтылаңызшы."
    if "перенос" in asked or "лист ожидания" in asked:
        return (
            "Здравствуйте! Свободного времени на желаемую дату пока нет. Могу добавить вас "
            "в лист ожидания: если место освободится, придёт предложение, а текущая запись "
            "сохранится до переноса."
        )
    return "Здравствуйте! Я администратор клиники. Уточните, пожалуйста, удобные дату и время."


def ratio(part: int, whole: int) -> float | None:
    return round(part / whole, 2) if whole else None


# --- хранилище ----------------------------------------------------------------------------


class VersionConflict(Exception):
    """Диалог изменился с момента, когда сотрудник его открыл."""


class DialogClosed(Exception):
    pass


@dataclass
class Inbox:
    """Один процесс шлюза, как и остальные демо-хранилища. После рестарта очередь пуста."""

    dialogs: dict[str, Dialog] = field(default_factory=dict)
    defaults: dict[tuple[str, str], Mode] = field(default_factory=dict)
    _ids: count = field(default_factory=lambda: count(1))

    def reset(self) -> None:
        self.dialogs.clear()
        self.defaults.clear()

    # пациент ------------------------------------------------------------------------------
    def current(self, clinic: str, branch: str, patient: str) -> Dialog | None:
        return next(
            (
                d
                for d in reversed(self.dialogs.values())
                if (d.clinic_id, d.branch_id, d.patient_id) == (clinic, branch, patient)
                and not d.closed
            ),
            None,
        )

    def patient_message(
        self,
        clinic: str,
        branch: str,
        patient: str,
        label: str,
        language: Literal["ru", "kk"],
        text: str,
        now: datetime,
    ) -> Dialog:
        dialog = self.current(clinic, branch, patient)
        if dialog is None:
            dialog = Dialog(
                id=f"dlg-{next(self._ids)}",
                clinic_id=clinic,
                branch_id=branch,
                patient_id=patient,
                patient_label=label,
                language=language,
                mode=self.defaults.get((clinic, branch), "auto"),
                created_at=now,
            )
            self.dialogs[dialog.id] = dialog
        dialog.language = language
        self._add(dialog, "patient", text, now)
        return dialog

    def ai_reply(self, dialog: Dialog, text: str, now: datetime, offers: list[str]) -> None:
        self._add(dialog, "ai", text, now)
        dialog.offers = list(dict.fromkeys([*dialog.offers, *offers]))

    def hand_off(self, dialog: Dialog, reason: str) -> None:
        dialog.handoff_reason = reason
        dialog.mode = "manual"
        dialog.draft = handoff_draft(dialog)
        dialog.draft_source = "template"
        dialog.facts = []
        dialog.version += 1

    def review(self, dialog: Dialog, draft: str, facts: list[Fact], offers: list[str]) -> None:
        dialog.draft = draft
        dialog.draft_source = "ai"
        dialog.facts = facts
        dialog.offers = list(dict.fromkeys([*dialog.offers, *offers]))
        dialog.version += 1

    def staff_messages(self, clinic: str, branch: str, patient: str) -> Dialog | None:
        return self.current(clinic, branch, patient)

    def booked(self, clinic: str, branch: str, patient: str, slot: str, visit: str) -> None:
        """Запись подтверждена МИС по слоту, который предлагали в этом диалоге."""
        for dialog in self.dialogs.values():
            if (dialog.clinic_id, dialog.branch_id, dialog.patient_id) == (
                clinic,
                branch,
                patient,
            ) and slot in dialog.offers:
                dialog.booking_id = visit
                dialog.outcome = "booked"
                dialog.version += 1

    # сотрудник ----------------------------------------------------------------------------
    def get(self, dialog_id: str, clinic: str, branch: str) -> Dialog | None:
        dialog = self.dialogs.get(dialog_id)
        if dialog and (dialog.clinic_id, dialog.branch_id) == (clinic, branch):
            return dialog
        return None

    def queue(self, clinic: str, branch: str) -> list[Dialog]:
        items = [d for d in self.dialogs.values() if (d.clinic_id, d.branch_id) == (clinic, branch)]
        return sorted(items, key=lambda d: (not d.waiting, d.closed, -d.created_at.timestamp()))

    def staff_reply(self, dialog: Dialog, text: str, version: int, now: datetime) -> None:
        self._check(dialog, version)
        self._add(dialog, "admin", text, now)
        dialog.accepted_by_staff = True
        dialog.draft = None
        dialog.draft_source = None
        dialog.facts = []
        dialog.version += 1

    def set_mode(self, dialog: Dialog, mode: Mode, version: int) -> None:
        self._check(dialog, version)
        dialog.mode = mode
        if mode == "auto":
            dialog.handoff_reason = None
        dialog.version += 1

    def close(self, dialog: Dialog, outcome: Outcome, version: int) -> None:
        self._check(dialog, version)
        if outcome == "booked" and not dialog.booking_id:
            # «Записан» ставит только подтверждение МИС, а не сотрудник.
            raise VersionConflict
        dialog.outcome = outcome
        dialog.closed = True
        dialog.version += 1

    # отчёт --------------------------------------------------------------------------------
    def report(self, clinic: str, branch: str, freed: int, refilled: int) -> Report:
        items = [d for d in self.dialogs.values() if (d.clinic_id, d.branch_id) == (clinic, branch)]
        waits = [
            (d.first_response_at - d.messages[0].at).total_seconds()
            for d in items
            if d.first_response_at and d.messages
        ]
        return Report(
            branch_id=branch,
            channel="mobile",
            dialogs=len(items),
            first_response_seconds=round(sum(waits) / len(waits)) if waits else None,
            booked_share=ratio(sum(d.booking_id is not None for d in items), len(items)),
            staff_share=ratio(sum(d.accepted_by_staff for d in items), len(items)),
            freed_slots=freed,
            refilled_slots=refilled,
            refilled_share=ratio(refilled, freed),
        )

    # служебное ----------------------------------------------------------------------------
    def _check(self, dialog: Dialog, version: int) -> None:
        if dialog.closed:
            raise DialogClosed
        if dialog.version != version:
            raise VersionConflict

    def _add(self, dialog: Dialog, sender: Sender, text: str, now: datetime) -> None:
        dialog.messages.append(InboxMessage(sender_type=sender, text=text, at=now))
        del dialog.messages[:-MAX_MESSAGES]
        if sender != "patient" and dialog.first_response_at is None:
            dialog.first_response_at = now
        dialog.version += 1


def view(dialog: Dialog) -> DialogView:
    return DialogView(**dialog.model_dump(), wishes=wishes(dialog), waiting_staff=dialog.waiting)
