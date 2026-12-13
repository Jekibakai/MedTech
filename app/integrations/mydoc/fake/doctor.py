"""Дана может работать врачом только в «Арай»."""

from copy import deepcopy
from dataclasses import replace
from datetime import date
from hashlib import sha256
from typing import TYPE_CHECKING

from app.integrations.mydoc.client import (
    AccessDeniedError,
    InvalidVisitTransitionError,
    MyDocValidationError,
    NotFoundError,
    ProtocolValidationError,
)
from app.integrations.mydoc.models import Booking, Doctor, RequestContext, SignatureImages, Slot

from .patient import document, in_branch, protocol_document

if TYPE_CHECKING:
    from .store import DemoStore

DOCTOR_PHONE = "+77000000002"
DOCTOR_FEATURES = (
    "schedule",
    "visit_status",
    "chart",
    "protocols",
    "care",
    "messages",
    "shared_documents",
)


# Правила демо-МИС. Шлюз получает доступные действия вместе с записью.
TRANSITIONS = {
    "created": ("arrived", "no_show"),
    "confirmed": ("arrived", "no_show"),
    "arrived": ("in_progress",),
    "in_progress": ("completed",),
}


def demo_doctors() -> list[Doctor]:
    return [
        Doctor("dana", "arai", "Дана Омарова", "терапевт", ("arai-center",)),
        Doctor("mira", "samal", "Мира Садыкова", "кардиолог", ("samal-main",)),
        Doctor("aidos", "samal", "Айдос Серикбаев", "терапевт", ("samal-main",)),
        Doctor("erlan", "arai", "Ерлан Ахметов", "терапевт", ("arai-north",)),
        Doctor("lab-arai", "arai", "Процедурный кабинет", "анализ", ("arai-center",)),
        Doctor("lab-samal", "samal", "Процедурный кабинет", "анализ", ("samal-main",)),
    ]


PATIENT_NAMES = {"amina": "Амина", "aliya": "Алия", "dana": "Дана Омарова"}
# Материалы двух вымышленных исследований привязаны к визитам, а не к роли в шлюзе.
STUDIES = {
    "visit-past-s-arai-1216-1030": ("Анализ крови", "Гемоглобин 132 г/л"),
    "visit-past-s-samal-1216-1130": ("Анализ крови", "Гемоглобин 135 г/л"),
}


def _field(field_id: str, label: str, required: bool, fmt: str = "multiline") -> dict:
    return {"id": field_id, "label": label, "required": required, "format": fmt}


def templates() -> list[dict]:
    conclusion = _field("conclusion", "Заключение", True)
    recommendations = _field("recommendations", "Рекомендации", False)
    prescriptions = _field("prescriptions", "Назначения", False)
    return [
        {
            "id": "therapist",
            "name": "Приём специалиста — терапевт",
            "fields": [
                _field("complaints", "Жалобы", True),
                _field("duration", "Продолжительность", False),
                _field("allergies", "Аллергии", False),
                _field("follow_up", "Повторный приём", False),
                _field("examination", "Осмотр", False),
                conclusion,
                prescriptions,
                recommendations,
            ],
        },
        {
            "id": "consultation",
            "name": "Консультация",
            "fields": [conclusion, prescriptions, recommendations],
        },
        {
            "id": "ultrasound",
            "name": "УЗИ",
            "fields": [_field("study", "Описание исследования", True), conclusion],
        },
        {
            "id": "certificate",
            "name": "Справка",
            "fields": [_field("conclusion", "Текст справки", True)],
        },
    ]


def _validate(template_id: str, fields: dict[str, str]) -> None:
    template = next((t for t in templates() if t["id"] == template_id), None)
    if template is None:
        raise NotFoundError
    missing = [
        f["id"] for f in template["fields"] if f["required"] and not fields.get(f["id"], "").strip()
    ]
    if missing or fields.keys() - {f["id"] for f in template["fields"]}:
        raise ProtocolValidationError(missing)


class DoctorCabinet:
    """Права МИС действуют на один вызов, включая повтор операции по ключу."""

    def __init__(self, store: "DemoStore", ctx: RequestContext, feature: str):
        self.store = store
        self.ctx = ctx
        grants = store.grants.get(ctx.user_id, {}).get("doctor", {}).get(ctx.branch_id, ())
        self.features = set(grants).intersection(ctx.features)
        if ctx.role != "doctor" or feature not in self.features:
            raise AccessDeniedError
        self.clinic = next((c for c in store.clinics if c.id == ctx.clinic_id), None)
        if not self.clinic or not any(b.id == ctx.branch_id for b in self.clinic.branches):
            raise AccessDeniedError
        self.doctors = {
            d.id: d.name
            for d in store.doctors
            if d.clinic_id == ctx.clinic_id and ctx.branch_id in d.branch_ids
        }
        self.services = {s.id: s.name for s in store.services if s.clinic_id == ctx.clinic_id}
        if ctx.user_id not in self.doctors:
            raise AccessDeniedError

    def _own(self, slot: Slot) -> bool:
        return in_branch(self.ctx, slot) and slot.doctor_id == self.ctx.user_id

    def _visit(self, visit_id: str) -> Booking:
        for visit in self.store.bookings:
            if visit.id == visit_id:
                if not self._own(visit.slot) or visit.status == "cancelled":
                    raise AccessDeniedError
                return visit
        raise NotFoundError

    def _prefill(self, visit: Booking) -> dict:
        return {
            "patient_id": visit.patient_id,
            "patient_name": PATIENT_NAMES.get(visit.patient_id, "Пациент"),
            "doctor_id": visit.slot.doctor_id,
            "doctor_name": self.doctors[visit.slot.doctor_id],
            "clinic_id": self.clinic.id,
            "clinic_name": self.clinic.name,
            "branch_id": visit.slot.branch_id,
        }

    def _allowed(self, visit: Booking | None) -> list[str]:
        if not visit or "visit_status" not in self.features:
            return []
        return list(TRANSITIONS.get(visit.status, ()))

    def _appointment(self, slot: Slot, visit: Booking | None) -> dict:
        prefill = self._prefill(visit) if visit else None
        return {
            "slot": slot,
            "service": self.services[slot.service_id],
            "visit_id": visit.id if visit else None,
            "patient_id": visit.patient_id if visit else None,
            "patient_name": prefill["patient_name"] if prefill else None,
            "status": visit.status if visit else "free",
            "allowed_statuses": self._allowed(visit),
            "prefill": prefill,
        }

    def find_status(self, visit_id: str, status: str, key: str) -> dict | None:
        self._visit(visit_id)
        previous = self.store.visit_status_operations.get(self._key("status", key))
        if previous and (previous["visit_id"] != visit_id or previous["status"] != status):
            raise MyDocValidationError
        return deepcopy(previous)

    def set_status(self, visit_id: str, status: str, key: str) -> dict:
        if previous := self.find_status(visit_id, status, key):
            return previous
        visit = self._visit(visit_id)
        if status not in self._allowed(visit):
            raise InvalidVisitTransitionError
        if status == "completed":
            from .care_store import Participants

            record = self.store.support.records.get((visit.id, Participants.of(visit)))
            if record and any(q.outcome == "open" for q in record.questions):
                raise InvalidVisitTransitionError
        self.store.support.events.setdefault(visit.id, {})[status] = self.store.now
        changed = replace(visit, status=status)
        result = self._appointment(changed.slot, changed)
        self.store.bookings[self.store.bookings.index(visit)] = changed
        self.store.visit_status_operations[self._key("status", key)] = result
        return deepcopy(result)

    def schedule(self, day: date) -> list[dict]:
        busy = {
            v.slot.id: v
            for v in self.store.bookings
            if self._own(v.slot) and v.status != "cancelled"
        }
        # Прошедшие приёмы могут отсутствовать в списке доступных для записи слотов.
        slots = {v.slot.id: v.slot for v in busy.values()}
        slots.update(
            {
                s.id: s
                for s in self.store.slots
                if self._own(s) and (s.id not in self.store.taken or s.id in busy)
            }
        )
        rows = []
        for slot in sorted(slots.values(), key=lambda s: s.start):
            if slot.start.astimezone(self.store.now.tzinfo).date() != day:
                continue
            rows.append(self._appointment(slot, busy.get(slot.id)))
        return rows

    def _protocol(self, visit: Booking) -> dict | None:
        protocol = self.store.protocols.get(visit.id)
        if not protocol or protocol["visit_id"] != visit.id:
            return None
        return {**deepcopy(protocol), "prefill": self._prefill(visit)}

    def chart(self, patient_id: str) -> dict:
        visits = [
            v
            for v in self.store.bookings
            if v.patient_id == patient_id
            and in_branch(self.ctx, v.slot)
            and v.status != "cancelled"
        ]
        if not any(self._own(v.slot) for v in visits):
            raise AccessDeniedError
        history, analyses, documents, protocols = [], [], [], []
        for visit in sorted(visits, key=lambda v: v.slot.start, reverse=True):
            slot = visit.slot
            if slot.start >= self.store.now or slot.doctor_id not in self.doctors:
                continue
            metadata = {
                "clinic_id": slot.clinic_id,
                "branch_id": slot.branch_id,
                "date": slot.start.date(),
            }
            ids = []
            if study := STUDIES.get(visit.id):
                doc_id = f"study-{visit.id}"
                documents.append(document(visit, doc_id, "study", study[0]))
                ids.append(doc_id)
                analyses.append(
                    {
                        **metadata,
                        "id": f"analysis-{visit.id}",
                        "name": study[0],
                        "result": study[1],
                        "document_ids": [doc_id],
                    }
                )
            fields = {}
            protocol = self._protocol(visit)
            if protocol and (
                protocol["status"] == "published"
                or (
                    protocol["status"] == "saved"
                    and self._own(slot)
                    and "protocols" in self.features
                )
            ):
                fields = protocol["content"]["fields"]
                if "protocols" in self.features:
                    protocols.append(protocol)
                    documents.append(protocol_document(visit, protocol))
                    ids.append(protocol["id"])
            history.append(
                {
                    **metadata,
                    "visit_id": visit.id,
                    "doctor": self.doctors[slot.doctor_id],
                    "conclusion": fields.get("conclusion"),
                    "recommendations": fields.get("recommendations", "").splitlines(),
                    "prescriptions": fields.get("prescriptions", "").splitlines(),
                    "document_ids": ids,
                }
            )
        # Отчёты лаборатории без визита (6.5) — в филиале врача, как и визиты карты.
        for doc_id, study in self.store.studies.items():
            if (
                study.visit_id is None
                and study.patient_id == patient_id
                and study.clinic_id == self.ctx.clinic_id
                and study.branch_id == self.ctx.branch_id
                and study.date <= self.store.now.date()
            ):
                metadata = {
                    "clinic_id": study.clinic_id,
                    "branch_id": study.branch_id,
                    "date": study.date,
                }
                analyses.append(
                    {
                        **metadata,
                        "id": f"analysis-{doc_id}",
                        "name": study.name,
                        "result": study.result,
                        "document_ids": [doc_id],
                    }
                )
                documents.append(
                    {
                        **metadata,
                        "id": doc_id,
                        "visit_id": None,
                        "name": study.name,
                        "kind": "study",
                        "media_type": "text/plain",
                    }
                )
        for item in self.store.uploads.values():
            doc = item.result.document
            if (
                item.patient_id == patient_id
                and doc["clinic_id"] == self.ctx.clinic_id
                and doc["branch_id"] == self.ctx.branch_id
            ):
                documents.append(doc)
        return {
            "patient_id": patient_id,
            "name": PATIENT_NAMES.get(patient_id, "Пациент"),
            "history": history,
            "analyses": analyses,
            "documents": documents,
            "protocols": protocols,
        }

    def download(self, patient_id: str, document_id: str) -> tuple[dict, bytes]:
        # Только документы, доступные в карте прямо сейчас, включая правила для черновиков.
        chart = self.chart(patient_id)
        doc = next((d for d in chart["documents"] if d["id"] == document_id), None)
        if not doc:
            raise NotFoundError
        if doc["kind"] == "upload":
            return doc, self.store.uploads[document_id].body
        if doc["kind"] == "study":
            body = (
                STUDIES[doc["visit_id"]][1]
                if doc["visit_id"]
                else self.store.studies[document_id].result
            )
        else:
            protocol = next(p for p in chart["protocols"] if p["id"] == document_id)
            content = protocol["content"]
            template = next(t for t in templates() if t["id"] == content["template_id"])
            body = "\n".join(
                f"{field['label']}: {value}"
                for field in template["fields"]
                if (value := content["fields"].get(field["id"]))
            )
        header = f"{doc['name']}\n{self.clinic.name}, {doc['date']}"
        return doc, f"{header}\n{body}\n".encode()

    def read(self, visit_id: str) -> dict:
        protocol = self._protocol(self._visit(visit_id))
        if not protocol:
            raise NotFoundError
        return protocol

    def _key(self, action: str, key: str) -> tuple[str, str, str, str, str]:
        if not key.strip():
            raise ProtocolValidationError
        return self.ctx.user_id, self.ctx.clinic_id, self.ctx.branch_id, action, key

    def find(self, visit_id: str, action: str, key: str) -> dict | None:
        self._visit(visit_id)
        result = self.store.protocol_operations.get(self._key(action, key))
        if result and result["visit_id"] != visit_id:
            raise ProtocolValidationError
        return deepcopy(result)

    def save(self, visit_id: str, template_id: str, fields: dict[str, str], key: str) -> dict:
        content = {"template_id": template_id, "fields": fields.copy()}
        previous = self.find(visit_id, "save", key)
        if previous:
            if previous["content"] != content:
                raise ProtocolValidationError
            return previous
        _validate(template_id, fields)
        visit = self._visit(visit_id)
        current = self.store.protocols.get(visit_id)
        protocol = {
            "id": current["id"] if current else f"protocol-{visit_id}",
            "visit_id": visit_id,
            "content": content,
            "prefill": self._prefill(visit),
            "status": "saved",
            "updated_at": self.store.now,
        }
        # Новая редакция не наследует подпись предыдущей.
        revisions = self.store.care.revisions
        revisions[visit_id] = revisions.get(visit_id, 1) + 1 if current else 1
        self.store.protocol_signatures.pop(visit_id, None)
        self.store.protocols[visit_id] = protocol
        self.store.protocol_operations[self._key("save", key)] = protocol
        return deepcopy(protocol)

    def publish(self, visit_id: str, key: str) -> dict:
        previous = self.find(visit_id, "publish", key)
        if previous:
            return previous
        protocol = self.read(visit_id)
        if protocol["status"] != "published":
            protocol.update(status="published", updated_at=self.store.now)
            self.store.protocols[visit_id] = protocol
        self.store.protocol_operations[self._key("publish", key)] = protocol
        return deepcopy(protocol)

    @staticmethod
    def _image_hashes(images: SignatureImages) -> tuple[bytes, bytes]:
        # Для сверки повторов достаточно хешей, сами PNG нужны только текущей редакции.
        return sha256(images.signature).digest(), sha256(images.stamp).digest()

    def find_signature(self, visit_id: str, images: SignatureImages, key: str) -> dict | None:
        self._visit(visit_id)
        previous = self.store.signature_operations.get(self._key("sign", key))
        if not previous:
            return None
        original, result = previous
        if result["visit_id"] != visit_id or original != self._image_hashes(images):
            raise ProtocolValidationError
        return deepcopy(result)

    def sign(self, visit_id: str, images: SignatureImages, key: str) -> dict:
        if previous := self.find_signature(visit_id, images, key):
            return previous
        protocol = self.read(visit_id)
        if protocol["status"] != "saved":
            raise ProtocolValidationError
        protocol.update(signed=True, updated_at=self.store.now)
        self.store.protocol_signatures[visit_id] = images
        self.store.protocols[visit_id] = protocol
        self.store.signature_operations[self._key("sign", key)] = (
            self._image_hashes(images),
            protocol,
        )
        return deepcopy(protocol)
