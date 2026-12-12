"""Вымышленные данные для локального демо."""

from collections.abc import Iterator
from dataclasses import replace
from datetime import timedelta
from typing import TYPE_CHECKING

from app.integrations.mydoc.client import AccessDeniedError, NotFoundError
from app.integrations.mydoc.models import Booking, RequestContext, Slot

if TYPE_CHECKING:
    from .store import DemoStore


PATIENT_PHONE = "+77000000001"
PATIENT_FEATURES = (
    "booking",
    "visits",
    "history",
    "analyses",
    "documents",
    "bonuses",
    "payments",
    "chat",
)
# Пациент, идентификатор занятого слота. Не занимать варианты из сценария Angime.
DEMO_VISITS = (("aliya", "s-arai-1219-1000"), ("aliya", "s-samal-1222-1000"))


def seed_history(store: "DemoStore") -> None:
    """Прошедшие приёмы не занимают окна из сценария записи."""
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
        store.bookings.append(Booking(visit_id, slot, "aliya", "completed", slot.id))
        if status == "published":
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


def in_clinic(store: "DemoStore", ctx: RequestContext, slot: Slot, feature: str) -> bool:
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
                "document_ids": [protocol["id"]] if "documents" in ctx.features else [],
            }
        )
    return sorted(entries, key=lambda row: row["date"], reverse=True)


def documents(store: "DemoStore", ctx: RequestContext) -> Iterator[tuple[dict, str]]:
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
                ("examination", "Осмотр"),
                ("study", "Описание исследования"),
                ("conclusion", "Заключение"),
                ("recommendations", "Рекомендации"),
                ("prescriptions", "Назначения"),
            )
            if fields.get(key)
        )
        yield protocol_document(booking, protocol), details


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
            clinic = next(c for c in store.clinics if c.id == doc["clinic_id"])
            branch = next(b for b in clinic.branches if b.id == doc["branch_id"])
            header = f"{doc['name']}\n{clinic.name}, {branch.name}, {doc['date']}"
            return f"{header}\n{body}\n".encode()
    if document_id in store.patient_files:
        visit_id, kind, _, _ = store.patient_files[document_id]
        visit(store, ctx, visit_id, "documents")
        if kind == "receipt":
            check_access(store, ctx, "payments")
    for protocol in store.protocols.values():
        if protocol["id"] == document_id and protocol["status"] == "published":
            visit(store, ctx, protocol["visit_id"], "documents")
    raise NotFoundError
