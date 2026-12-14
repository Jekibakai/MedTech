"""Чтение журнала для радара. Объекты Row существуют только в рамках одного запроса."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

from app.domain.no_show import Analysis, Event, Settings, Visit, analyze
from app.integrations.mydoc.client import MyDocError, UnavailableError
from app.integrations.mydoc.fake.patient import PATIENT_FEATURES
from app.integrations.mydoc.fake.store import ALMATY
from app.integrations.mydoc.live.client import _branch_id, _day_start, _num
from app.integrations.mydoc.models import Booking, Slot

DEMO = (
    ("Жумабаев А.", 8, 30, 21, 4),
    ("Омарова С.", 9, 30, 8, 2),
    ("Антонов К.", 10, 0, 3, 0),
    ("Муратова М.", 12, 30, 9, 1),
    ("Нурланов Б.", 14, 0, 1, 0),
)
ANCHOR = datetime(2026, 12, 17, tzinfo=ALMATY)


def seed(client):
    for i, (_, hour, minute, _, _) in enumerate(DEMO):
        patient = f"radar-{i}"
        slot = Slot(
            f"s-{patient}",
            "arai",
            "arai-center",
            "dana",
            "arai-therapist",
            ANCHOR.replace(hour=hour, minute=minute),
            30,
            Decimal(12000),
        )
        client.grants[patient] = {"patient": {"arai-center": PATIENT_FEATURES}}
        client.slots.append(slot)
        client.taken.add(slot.id)
        client.bookings.append(Booking(patient, slot, patient, "created", slot.id))


@dataclass(frozen=True)
class Row:
    booking: Booking
    visit: Visit
    patient: str
    doctor: str
    service: str
    contactable: bool


def description(booking, data, prepaid=False):
    days = None
    if created := data.get("create_date") or data.get("created_at"):
        try:
            days = max(0, (booking.slot.start.date() - _day_start(created).date()).days)
        except (ValueError, TypeError, OSError, OverflowError):
            pass
    return Visit(
        booking.slot.start,
        float(booking.slot.price or 0),
        days,
        data.get("is_primary") == 1,
        prepaid,
        booking.status == "confirmed",
    )


def demo_events(client, branch):
    events = []
    for i, (_, hour, minute, lead, missed) in enumerate(DEMO):
        for n in range(1, 11):
            start = ANCHOR.replace(hour=hour, minute=minute) - timedelta(days=n * 8)
            events.append(
                Event(
                    f"radar-{i}",
                    Visit(start, 12000, lead),
                    "no_show" if (n - 1) % 5 < missed else "arrived",
                )
            )
    for b in client.bookings:
        if b.slot.branch_id == branch and b.status in {"arrived", "no_show", "cancelled"}:
            events.append(Event(b.patient_id, description(b, {}), b.status))
    return events


async def journal(client, branch, **params):
    """Не используем кэш журнала и перепроверяем фильтр филиала на каждом ответе."""
    branch_id = _branch_id(branch)
    result = []
    rows = await client.http.get_all(
        "journal",
        {"branch_id": branch_id, "limit": 100, **params},
        pages=2 if "day" in params else 100,
    )
    for raw in rows:
        if int(raw.get("branch_id") or 0) != branch_id or not raw.get("patient_id"):
            continue
        if booking := client._row_booking(raw):
            result.append((booking, raw))
    return result


async def analysis(client, branch, until, since, settings: Settings) -> Analysis:
    if branch == "arai-center":
        events = demo_events(client, branch)
    else:
        events = [
            Event(b.patient_id, description(b, raw), b.status)
            for b, raw in await journal(client, branch)
            if b.status in {"arrived", "no_show", "cancelled"}
        ]
    return analyze(events, until, since, settings)


def demo_rows(client, branch, day):
    result = []
    for b in client.bookings:
        if (
            b.slot.branch_id != branch
            or b.slot.start.date() != day
            or b.status not in {"created", "confirmed"}
        ):
            continue
        patient = {
            "aliya": "Серикова А.",
            "nurlan": "Асанов Н.",
            "dina": "Садыкова Д.",
            "arman": "Алиев А.",
            "madina": "Жанова М.",
        }.get(b.patient_id, "—")
        data = {}
        prepaid = False
        for i, (label, _, _, days, _) in enumerate(DEMO):
            if b.patient_id == f"radar-{i}":
                patient = label
                data = {"create_date": (ANCHOR - timedelta(days=days)).isoformat()}
                prepaid = i == 4
        doctor = next((d.name for d in client.doctors if d.id == b.slot.doctor_id), "—")
        service = next((s.name for s in client.services if s.id == b.slot.service_id), "—")
        result.append(Row(b, description(b, data, prepaid), patient, doctor, service, True))
    return result


async def patient_label(client, uid):
    records = await client.http.get("patients", {"id": uid})
    for row in records or ():
        if row.get("id") != uid:
            continue
        parts = str(row.get("fio") or "").split()
        if parts:
            return parts[0] + (f" {parts[1][0]}." if len(parts) > 1 else "")
    return "—"


async def payments(client, uid, branch):
    try:
        rows = await client.http.get_all(
            "journalpayments", {"client_id": uid, "status": 1, "is_product": 0}
        )
    except MyDocError:
        # Отсутствующая интеграция не даёт оснований снижать риск.
        return {}
    totals = {}
    for row in rows:
        if (
            row.get("client_id") == uid
            and row.get("branch_id") == _branch_id(branch)
            and row.get("status") == 1
            and not row.get("is_product")
            and row.get("operation_type") in ("income", "refund")
        ):
            key = f"md-v-{row.get('record_id')}"
            sign = 1 if row["operation_type"] == "income" else -1
            totals[key] = totals.get(key, 0) + sign * abs(float(row.get("money") or 0))
    return totals


async def rows(client, branch: str, day: date) -> list[Row]:
    if branch == "arai-center":
        return demo_rows(client, branch, day)
    source = [
        (b, raw)
        for b, raw in await journal(client, branch, day=day.isoformat())
        if b.slot.start.date() == day and b.status in {"created", "confirmed"}
    ]
    await client._names([b for b, _ in source])
    result = []
    patients = {}
    for b, data in source:
        uid = _num(b.patient_id, "md-p-")
        if uid not in patients:
            patients[uid] = await patient_label(client, uid), await payments(client, uid, branch)
        label, paid = patients[uid]
        grants = client.grants.get(b.patient_id, {}).get("patient", {}).get(branch, ())
        result.append(
            Row(
                b,
                description(b, data, paid.get(b.id, 0) > 0),
                label,
                client.live_doctors[b.slot.doctor_id].name,
                client.live_services[b.slot.service_id].name,
                {"visits", "booking"}.issubset(grants),
            )
        )
    return result


async def current(client, branch, day, visit_id):
    if branch == "arai-center":
        matches = [r.booking for r in demo_rows(client, branch, day) if r.booking.id == visit_id]
    else:
        matches = [
            b
            for b, _ in await journal(client, branch, id=_num(visit_id, "md-v-"))
            if b.id == visit_id and b.slot.start.date() == day and b.status == "created"
        ]
    if len(matches) != 1:
        raise UnavailableError
    return matches[0]
