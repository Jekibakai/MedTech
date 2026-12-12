"""Вымышленные данные для локального демо."""

from base64 import b64decode
from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING

from app.integrations.mydoc.client import (
    AccessDeniedError,
    MyDocValidationError,
    NotFoundError,
    SlotTakenError,
)
from app.integrations.mydoc.models import Booking, RequestContext, Slot, VisitOptions

if TYPE_CHECKING:
    from .client import FakeMyDocClient
    from .store import DemoStore


PATIENT_PHONE = "+77000000001"
PATIENT_FEATURES = (
    "booking",
    "compare_visits",
    "visits",
    "history",
    "analyses",
    "documents",
    "bonuses",
    "payments",
    "chat",
    "care",
    "messages",
)
# Пациент, идентификатор занятого слота. Не занимать варианты из сценария Angime.
DEMO_VISITS = (("aliya", "s-arai-1219-1000"), ("aliya", "s-samal-1222-1000"))


# Синтетические кадр PNG и ролик WebM (64×48), без медицинских данных.
PHOTO = b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAEAAAAAwCAIAAAAuKetIAAAACXBIWXMAAAABAAAAAQBPJcTWAAAA"
    "nElEQVR4nO3PQQqAAAwDwX26P9ez4EGa4iJkzqVsOH4OOyCFHZDCDkhhB6SwA1LYASnsgBR2QAo7"
    "IIUdkMIOSPHm6JR0wH3Am8stHTB9t6UDpu+2dMD03ZYOmL7b0gHTd1s6YPpuSwdM323pgOm7LR0w"
    "fbelA57efa8D/gA7IIUdkMIOSGEHpLADUtgBKeyAFHZACjsghR2Qwg5IXZHdZk4cFHIqAAAAAElF"
    "TkSuQmCC"
)
VIDEO = b64decode(
    "GkXfo59ChoEBQveBAULygQRC84EIQoKEd2VibUKHgQJChYECGFOAZwH/////////EU2bdKtNu4tT"
    "q4QVSalmU6yBoU27i1OrhBZUrmtTrIG7TbuMU6uEElTDZ1OsggEB7AEAAAAAAABoAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAVSalmlSrXsYMPQkBNgIRMYXZm"
    "V0GETGF2ZhZUrmvBrgEAAAAAAAA414EBc8WIAAAAAAAAAAGcgQAitZyDdW5kiIEAhoVWX1ZQOIOB"
    "ASPjg4QdzWUA4ImwgUC6gTCagQISVMNnrHNzqWPAi2PFiAAAAAAAAAABZ8iYRaOHRU5DT0RFUkSH"
    "i0xhdmMgbGlidnB4H0O2dUCk54EAo0CGgQAAgFAFAJ0BKkAAMAAARwiFhYiFhIgCAgAQ4H+u/YDv"
    "IGIOSC29iCh7qIAE3cWKOlfrvu5JaKD51nLKf/+g2/+mN/0pHXhf++Ot/LqKqSY3ot/cF/7QiF9m"
    "f63H/3dBf/qBAyy+neNAkP8AtB/6c5roNKdFrfmhUypsiV0o9s9w0k6TDACjloEB9ADRAQAFEKwA"
    "GAAYWC/0AAiMAAA="
)


@dataclass(frozen=True, slots=True)
class Study:
    visit_id: str
    date: date
    name: str
    result: str


@dataclass(frozen=True, slots=True)
class StudyMedia:
    patient_id: str
    clinic_id: str
    branch_id: str
    service_id: str | None
    studied_at: datetime
    kind: str
    name: str
    media_type: str
    content: bytes
    published: bool = True


def seed_media(store: "DemoStore", booking: Booking) -> None:
    slot = booking.slot
    photo = StudyMedia(
        booking.patient_id,
        slot.clinic_id,
        slot.branch_id,
        slot.service_id,
        slot.start + timedelta(minutes=30),
        "photo",
        "Фото исследования",
        "image/png",
        PHOTO,
    )
    store.media[f"photo-{booking.id}"] = photo
    store.media[f"video-{booking.id}"] = replace(
        photo, kind="video", name="Видео исследования", media_type="video/webm", content=VIDEO
    )
    if slot.branch_id != "arai-north":
        store.media[f"email-{booking.id}"] = replace(
            photo,
            kind="ultrasound",
            name="УЗИ из e-mail",
            studied_at=slot.start + timedelta(hours=2),
        )
        store.media[f"unlinked-{booking.id}"] = replace(
            photo, service_id=None, name="Фото без протокола из e-mail"
        )


def seed_history(store: "DemoStore") -> None:
    """Прошедшие приёмы не занимают окна из сценария записи."""
    # Те же результаты, что в карте врача. doctor импортирует построители документов отсюда.
    from .doctor import STUDIES

    studies = {
        **STUDIES,
        "visit-past-s-arai-north-1218-1400": ("Анализ крови", "Гемоглобин 131 г/л"),
    }
    for source, days_ago, status in (
        ("s-arai-1216-1030", 7, "published"),
        ("s-arai-1216-1500", 2, "saved"),
        ("s-samal-1216-1130", 4, "published"),
        ("s-arai-north-1218-1400", 10, "published"),
    ):
        original = next(s for s in store.slots if s.id == source)
        start = store.now.replace(hour=original.start.hour, minute=original.start.minute)
        slot = replace(original, id=f"past-{source}", start=start - timedelta(days=days_ago))
        visit_id = f"visit-{slot.id}"
        booking = Booking(visit_id, slot, "aliya", "completed", slot.id)
        store.bookings.append(booking)
        if visit_id in studies:
            store.studies[f"study-{visit_id}"] = Study(
                visit_id, slot.start.date(), *studies[visit_id]
            )
        if status == "published":
            seed_media(store, booking)
            for kind, name, body in (
                ("contract", "Договор", "Договор на оказание медицинских услуг."),
                ("consent", "Согласие", "Согласие на проведение осмотра."),
                ("certificate", "Справка", "Подтверждение посещения клиники."),
            ):
                store.patient_files[f"{kind}-{visit_id}"] = (visit_id, kind, name, body)
        store.protocols[visit_id] = {
            "id": f"protocol-{visit_id}",
            "visit_id": visit_id,
            "status": status,
            "updated_at": slot.start + timedelta(minutes=slot.duration_minutes),
            "content": {
                "template_id": "therapist",
                "fields": {
                    "complaints": "Плановый осмотр, жалоб нет.",
                    "conclusion": "Плановый осмотр завершён.",
                    "recommendations": "Вести дневник самочувствия.",
                    "prescriptions": "Контрольный анализ крови.",
                },
            },
        }


def in_branch(ctx: RequestContext, slot: Slot) -> bool:
    """Запись и кабинет врача работают в выбранном филиале."""
    return slot.clinic_id == ctx.clinic_id and slot.branch_id == ctx.branch_id


def in_clinic(
    store: "DemoStore", ctx: RequestContext, slot: Slot | StudyMedia, feature: str
) -> bool:
    """Визиты, история, документы и платежи пациента — по всей клинике (CLAUDE.md, правило 3),
    но только из филиалов, где МИС дала пациенту эту функцию."""
    grants = store.grants.get(ctx.user_id, {}).get("patient", {})
    return slot.clinic_id == ctx.clinic_id and feature in grants.get(slot.branch_id, ())


def check_access(store: "DemoStore", ctx: RequestContext, feature: str) -> None:
    grants = store.grants.get(ctx.user_id, {}).get("patient", {})
    if (
        ctx.role != "patient"
        or feature not in ctx.features
        or feature not in grants.get(ctx.branch_id, ())
        or not any(
            c.id == ctx.clinic_id and any(b.id == ctx.branch_id for b in c.branches)
            for c in store.clinics
        )
    ):
        raise AccessDeniedError


def visits(store: "DemoStore", ctx: RequestContext, feature: str = "visits") -> list[Booking]:
    return [
        b
        for b in store.bookings
        if b.patient_id == ctx.user_id and in_clinic(store, ctx, b.slot, feature)
    ]


def visit(
    store: "DemoStore", ctx: RequestContext, visit_id: str, feature: str = "visits"
) -> Booking:
    for booking in store.bookings:
        if booking.id == visit_id:
            if booking.patient_id != ctx.user_id or not in_clinic(
                store, ctx, booking.slot, feature
            ):
                raise AccessDeniedError
            return booking
    raise NotFoundError


def visit_options(store: "DemoStore", ctx: RequestContext, booking: Booking) -> VisitOptions:
    if booking.patient_id != ctx.user_id or booking.slot.clinic_id != ctx.clinic_id:
        raise AccessDeniedError
    clinic = next(c for c in store.clinics if c.id == ctx.clinic_id)
    remaining = booking.slot.start - store.now
    upcoming = booking.status in {"created", "confirmed"} and remaining > timedelta(0)
    allowed = (
        upcoming and "visits" in ctx.features and in_clinic(store, ctx, booking.slot, "visits")
    )

    def permits(hours: int | None) -> bool:
        return allowed and hours is not None and remaining >= timedelta(hours=hours)

    return VisitOptions(
        upcoming=upcoming,
        past=booking.status != "cancelled" and remaining <= timedelta(0),
        can_cancel=permits(clinic.cancel_notice_hours),
        can_reschedule=permits(clinic.reschedule_notice_hours)
        and in_clinic(store, ctx, booking.slot, "booking"),
    )


def find_operation(
    store: "DemoStore", ctx: RequestContext, visit_id: str, slot_id: str | None, key: str
) -> Booking | None:
    check_access(store, ctx, "visits")
    booking = visit(store, ctx, visit_id)
    previous = store.visit_operations.get((ctx.user_id, key))
    if previous:
        target, result = previous
        if result.slot.clinic_id != ctx.clinic_id:
            raise AccessDeniedError
        if result.id != visit_id or target != slot_id:
            raise MyDocValidationError
    if slot_id is not None:
        check_access(store, ctx, "booking")
        if not in_branch(ctx, booking.slot):
            raise AccessDeniedError
    return previous[1] if previous else None


async def change_visit(
    store: "FakeMyDocClient", ctx: RequestContext, visit_id: str, slot_id: str | None, key: str
) -> Booking:
    """Одна операция МИС без await между последней проверкой занятости и сменой окна."""
    previous = find_operation(store, ctx, visit_id, slot_id, key)
    if previous:
        return previous
    booking = visit(store, ctx, visit_id)
    options = visit_options(store, ctx, booking)
    if slot_id is None:
        if not options.can_cancel:
            raise AccessDeniedError
        updated = replace(booking, status="cancelled")
    else:
        if not options.can_reschedule:
            raise AccessDeniedError
        target = await store.patient_slot(ctx, slot_id)
        if target.service_id != booking.slot.service_id or target.start <= store.now:
            raise MyDocValidationError
        if await store.get_slot(slot_id) != target or slot_id in store.taken:
            raise SlotTakenError
        updated = replace(booking, slot=target)
        store.taken.add(target.id)
    store.bookings[store.bookings.index(booking)] = updated
    store.taken.discard(booking.slot.id)
    store.visit_operations[ctx.user_id, key] = (slot_id, updated)
    return updated


def published(
    store: "DemoStore", ctx: RequestContext, feature: str
) -> Iterator[tuple[Booking, dict]]:
    for booking in visits(store, ctx, feature):
        protocol = store.protocols.get(booking.id)
        if (
            booking.slot.start < store.now
            and booking.status != "cancelled"
            and protocol
            and protocol["visit_id"] == booking.id
            and protocol["status"] == "published"
        ):
            yield booking, protocol


def history(store: "DemoStore", ctx: RequestContext) -> list[dict]:
    entries = []
    for booking, protocol in published(store, ctx, "history"):
        slot = booking.slot
        fields = protocol["content"]["fields"]
        doctor = next(d for d in store.doctors if d.id == slot.doctor_id)
        entries.append(
            {
                "visit_id": booking.id,
                "clinic_id": slot.clinic_id,
                "branch_id": slot.branch_id,
                "date": slot.start.date(),
                "doctor": doctor.name,
                "conclusion": fields.get("conclusion"),
                "recommendations": fields.get("recommendations", "").splitlines(),
                "prescriptions": fields.get("prescriptions", "").splitlines(),
                "document_ids": [protocol["id"]]
                if "documents" in ctx.features and in_clinic(store, ctx, slot, "documents")
                else [],
            }
        )
    return sorted(entries, key=lambda row: row["date"], reverse=True)


def visible_studies(
    store: "DemoStore", ctx: RequestContext
) -> Iterator[tuple[str, Study, Booking]]:
    if "analyses" not in ctx.features:
        return
    owned = {b.id: b for b in visits(store, ctx, "analyses")}
    for doc_id, study in store.studies.items():
        booking = owned.get(study.visit_id)
        if booking and booking.status != "cancelled" and study.date <= store.now.date():
            yield doc_id, study, booking


def analyses(store: "DemoStore", ctx: RequestContext) -> list[dict]:
    rows = []
    for doc_id, study, booking in visible_studies(store, ctx):
        slot = booking.slot
        can_download = "documents" in ctx.features and in_clinic(store, ctx, slot, "documents")
        rows.append(
            {
                "id": f"analysis-{booking.id}",
                "clinic_id": slot.clinic_id,
                "branch_id": slot.branch_id,
                "date": study.date,
                "name": study.name,
                "result": study.result,
                "document_ids": [doc_id] if can_download else [],
            }
        )
    return sorted(rows, key=lambda row: row["date"], reverse=True)


def media_documents(store: "DemoStore", ctx: RequestContext) -> Iterator[tuple[dict, bytes]]:
    # Сопоставляем по дате исследования, а не по времени получения письма.
    protocols = sorted(
        (b for b, _ in published(store, ctx, "documents")),
        key=lambda b: b.slot.start,
        reverse=True,
    )
    for doc_id, media in store.media.items():
        if (
            not media.published
            or media.patient_id != ctx.user_id
            or not in_clinic(store, ctx, media, "documents")
        ):
            continue
        visit_id = next(
            (
                b.id
                for b in protocols
                if b.slot.branch_id == media.branch_id
                and b.slot.service_id == media.service_id
                and b.slot.start <= media.studied_at
            ),
            None,
        )
        yield (
            {
                "id": doc_id,
                "clinic_id": media.clinic_id,
                "branch_id": media.branch_id,
                "date": media.studied_at.date(),
                "visit_id": visit_id,
                "name": media.name,
                "kind": media.kind,
                "media_type": media.media_type,
            },
            media.content,
        )


def documents(store: "DemoStore", ctx: RequestContext) -> Iterator[tuple[dict, str | bytes]]:
    """Метаданные и файл строятся из одних данных, включая текущий статус публикации."""
    owned = {b.id: b for b in visits(store, ctx, "documents")}
    for doc_id, (visit_id, kind, name, body) in store.patient_files.items():
        if kind == "receipt" and "payments" not in ctx.features:
            continue
        if visit_id in owned:
            yield document(owned[visit_id], doc_id, kind, name), body
    for booking, protocol in published(store, ctx, "documents"):
        fields = protocol["content"]["fields"]
        details = "\n".join(
            f"{label}: {fields[key]}"
            for key, label in (
                ("complaints", "Жалобы"),
                ("duration", "Продолжительность"),
                ("allergies", "Аллергии"),
                ("follow_up", "Повторный приём"),
                ("examination", "Осмотр"),
                ("study", "Описание исследования"),
                ("conclusion", "Заключение"),
                ("recommendations", "Рекомендации"),
                ("prescriptions", "Назначения"),
            )
            if fields.get(key)
        )
        yield protocol_document(booking, protocol), details
    for doc_id, study, booking in visible_studies(store, ctx):
        if booking.id in owned:
            doc = document(booking, doc_id, "study", study.name)
            yield {**doc, "date": study.date}, study.result
    yield from media_documents(store, ctx)
    grants = store.grants.get(ctx.user_id, {}).get("patient", {})
    for item in store.uploads.values():
        doc = item.result.document
        if (
            item.patient_id == ctx.user_id
            and doc["clinic_id"] == ctx.clinic_id
            and "documents" in grants.get(doc["branch_id"], ())
        ):
            yield doc, item.body


def protocol_document(booking: Booking, protocol: dict) -> dict:
    if protocol["status"] != "published":
        return document(booking, protocol["id"], "protocol", "Протокол")
    if protocol["content"]["template_id"] == "certificate":
        return document(booking, protocol["id"], "certificate", "Справка")
    return document(booking, protocol["id"], "conclusion", "Заключение врача")


def document(booking: Booking, doc_id: str, kind: str, name: str) -> dict:
    return {
        "id": doc_id,
        "clinic_id": booking.slot.clinic_id,
        "branch_id": booking.slot.branch_id,
        "date": booking.slot.start.date(),
        "visit_id": booking.id,
        "name": name,
        "kind": kind,
        "media_type": "text/plain",
    }


def download(store: "DemoStore", ctx: RequestContext, document_id: str) -> bytes:
    for doc, body in documents(store, ctx):
        if doc["id"] == document_id:
            if isinstance(body, bytes):
                return body
            clinic = next(c for c in store.clinics if c.id == doc["clinic_id"])
            branch = next(b for b in clinic.branches if b.id == doc["branch_id"])
            header = f"{doc['name']}\n{clinic.name}, {branch.name}, {doc['date']}"
            return f"{header}\n{body}\n".encode()
    if document_id in store.uploads:
        raise AccessDeniedError
    if document_id in store.media:
        media = store.media[document_id]
        if media.patient_id != ctx.user_id or not in_clinic(store, ctx, media, "documents"):
            raise AccessDeniedError
    if document_id in store.studies:
        visit_id = store.studies[document_id].visit_id
        visit(store, ctx, visit_id, "documents")
        check_access(store, ctx, "analyses")
        visit(store, ctx, visit_id, "analyses")
    if document_id in store.patient_files:
        visit_id, kind, _, _ = store.patient_files[document_id]
        visit(store, ctx, visit_id, "documents")
        if kind == "receipt":
            check_access(store, ctx, "payments")
    for protocol in store.protocols.values():
        if protocol["id"] == document_id and protocol["status"] == "published":
            visit(store, ctx, protocol["visit_id"], "documents")
    raise NotFoundError
