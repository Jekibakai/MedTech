"""Финансовые данные существуют только в вымышленной МИС. Денег демо не списывает."""

from datetime import timedelta
from decimal import Decimal
from typing import TYPE_CHECKING

from app.integrations.mydoc.client import MyDocValidationError, NotFoundError
from app.integrations.mydoc.models import Booking, RequestContext

from . import patient

if TYPE_CHECKING:
    from .store import DemoStore


TERMS = {
    "arai": "В «Арай» можно оплатить бонусами до 20% стоимости приёма до даты сгорания.",
    "samal": "В «Самал» бонусы действуют до указанной даты на анализы, до 10% стоимости.",
}


def seed(store: "DemoStore") -> None:
    # В демо есть два оплаченных визита. Публикация протокола на оплату не влияет.
    for visit_id, credit, debit, days, prepaid in (
        ("visit-past-s-arai-1216-1030", "1200", "-300", 90, "3000"),
        ("visit-past-s-samal-1216-1130", "450", "-50", 60, "1500"),
        ("visit-past-s-arai-north-1218-1400", "500", "-100", 90, "0"),
    ):
        visit = next(v for v in store.bookings if v.id == visit_id)
        slot = visit.slot
        day = slot.start.date()
        # Бонусный счёт один на клинику, у строки — филиал, где начислили или списали.
        store.bonuses.setdefault((visit.patient_id, slot.clinic_id), []).extend(
            [
                dict(branch_id=slot.branch_id, date=day, amount=debit, expires=None),
                dict(
                    branch_id=slot.branch_id,
                    date=day - timedelta(days=1),
                    amount=credit,
                    expires=day + timedelta(days=days),
                ),
            ]
        )
        receipt = f"receipt-{visit.id}"
        payment = _new_payment(store, visit, f"demo-{visit.id}")
        payment.update(
            date=day, prepaid=prepaid, status="paid", checkout_url=None, document_ids=[receipt]
        )
        store.patient_files[receipt] = (
            visit.id,
            "receipt",
            "Чек WebKassa (демо)",
            f"Оплачено через Kaspi: {payment['amount']} ₸. Предоплата: {prepaid} ₸.",
        )


def bonuses(store: "DemoStore", ctx: RequestContext) -> dict:
    patient.check_access(store, ctx, "bonuses")
    rows = sorted(
        store.bonuses.get((ctx.user_id, ctx.clinic_id), []),
        key=lambda row: row["date"],
        reverse=True,
    )
    balance = sum((Decimal(row["amount"]) for row in rows), Decimal(0))
    return dict(
        clinic_id=ctx.clinic_id, balance=str(balance), terms=TERMS[ctx.clinic_id], history=rows
    )


def _new_payment(store: "DemoStore", visit: Booking, key: str) -> dict:
    slot = visit.slot
    if slot.price is None or slot.price <= 0 or visit.status == "cancelled":
        raise MyDocValidationError
    payment_id = f"payment-{len(store.payments) + 1}"
    payment = {
        "id": payment_id,
        "visit_id": visit.id,
        "clinic_id": slot.clinic_id,
        "branch_id": slot.branch_id,
        "date": store.now.date(),
        "amount": format(slot.price, "f"),
        "prepaid": "0",
        "status": "pending",
        "checkout_url": f"https://kaspi.invalid/demo/{payment_id}",
        "document_ids": [],
    }
    store.payments[payment_id] = payment
    store.payment_keys[visit.patient_id, key] = payment_id
    return payment


def _visible(ctx: RequestContext, row: dict) -> dict:
    return {**row, "document_ids": list(row["document_ids"]) if "documents" in ctx.features else []}


def history(store: "DemoStore", ctx: RequestContext) -> list[dict]:
    patient.check_access(store, ctx, "payments")
    owned = {v.id for v in patient.visits(store, ctx, "payments")}
    rows = [_visible(ctx, row) for row in store.payments.values() if row["visit_id"] in owned]
    return sorted(rows, key=lambda row: row["date"], reverse=True)


def status(store: "DemoStore", ctx: RequestContext, key: str) -> dict:
    patient.check_access(store, ctx, "payments")
    payment_id = store.payment_keys.get((ctx.user_id, key))
    if payment_id is None:
        raise NotFoundError
    row = store.payments[payment_id]
    patient.visit(store, ctx, row["visit_id"], "payments")
    return _visible(ctx, row)


def create(store: "DemoStore", ctx: RequestContext, visit_id: str, key: str) -> dict:
    patient.check_access(store, ctx, "payments")
    visit = patient.visit(store, ctx, visit_id, "payments")
    if not key.strip():
        raise MyDocValidationError
    if (ctx.user_id, key) in store.payment_keys:
        previous = status(store, ctx, key)
        if previous["visit_id"] != visit.id:
            raise MyDocValidationError
        return previous
    # Даже с другого устройства нельзя выставить второй счёт за тот же визит.
    for row in store.payments.values():
        if row["visit_id"] == visit.id and row["status"] in {"pending", "paid"}:
            store.payment_keys[ctx.user_id, key] = row["id"]
            return _visible(ctx, row)
    return _visible(ctx, _new_payment(store, visit, key))
