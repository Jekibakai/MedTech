"""Демо-МИС в памяти: две клиники из ТЗ, пока нет доступа к API MyDoc (Q-01, Q-02).

Данные вымышлены (ТЗ стр. 1): Алия, терапевт Дана Омарова, клиники «Арай» и «Самал»,
16 декабря «Арай» 10:30 и «Самал» 11:30 (дешевле), контрольный анализ 22 декабря 09:00.
У «Арай» два филиала: запись идёт по филиалу, визиты, документы, платежи и бонусы — по клинике.
Используется в тестах и в локальной разработке (`MYDOC_USE_FAKE=true`).
"""

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from app.integrations.mydoc.models import (
    Booking,
    Branch,
    Clinic,
    Doctor,
    FamilyProfile,
    Guardianship,
    Role,
    Service,
    SignatureImages,
    Slot,
)

from . import patient
from .care_store import CareStore
from .doctor import DOCTOR_FEATURES, DOCTOR_PHONE, demo_doctors
from .identity import IdentityStore
from .intake import IntakeStore
from .patient import PATIENT_FEATURES, PATIENT_PHONE
from .planner import PlannerStore
from .sharing import ShareStore
from .support_store import SupportStore
from .uploads import StoredUpload
from .voice_store import VoiceStore

ALMATY = ZoneInfo("Asia/Almaty")
YEAR = 2026


def _at(month: int, day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(YEAR, month, day, hour, minute, tzinfo=ALMATY)


def demo_clinics() -> list[Clinic]:
    return [
        Clinic(
            "arai",
            "Арай",
            (
                Branch("arai-center", "arai", "Центральный филиал", "ул. Абая, 10"),
                Branch("arai-north", "arai", "Северный филиал", "пр. Сейфуллина, 45"),
            ),
            cancel_notice_hours=2,
            reschedule_notice_hours=4,
        ),
        Clinic(
            "samal",
            "Самал",
            (Branch("samal-main", "samal", "Филиал на Самале", "мкр. Самал-2, 5"),),
            cancel_notice_hours=None,
            reschedule_notice_hours=None,
        ),
    ]


def demo_services() -> list[Service]:
    return [
        Service("arai-therapist", "arai", "Приём терапевта", "терапевт", Decimal(12000), 30),
        Service("samal-therapist", "samal", "Приём терапевта", "терапевт", Decimal(9000), 30),
        Service("arai-lab", "arai", "Контрольный анализ крови", "анализ", Decimal(4500), 15),
        Service("samal-ecg", "samal", "ЭКГ", "диагностика", Decimal(3200), 15),
        Service("samal-lab", "samal", "Контрольный анализ крови", "анализ", Decimal(5200), 15),
    ]


def demo_slots() -> list[Slot]:
    p = Decimal
    return [
        Slot("s-arai-1216-1030", "arai", "arai-center", "dana", "arai-therapist",
             _at(12, 16, 10, 30), 30, p(12000)),
        Slot("s-arai-1216-1500", "arai", "arai-center", "dana", "arai-therapist",
             _at(12, 16, 15, 0), 30, p(12000)),
        Slot("s-samal-1216-1130", "samal", "samal-main", "aidos", "samal-therapist",
             _at(12, 16, 11, 30), 30, p(9000)),
        Slot("s-arai-1219-1000", "arai", "arai-center", "dana", "arai-therapist",
             _at(12, 19, 10, 0), 30, p(12000)),
        Slot("s-arai-north-1218-1400", "arai", "arai-north", "erlan", "arai-therapist",
             _at(12, 18, 14, 0), 30, p(12000)),
        Slot("s-arai-1222-0900", "arai", "arai-center", "lab-arai", "arai-lab",
             _at(12, 22, 9, 0), 15, p(4500)),
        Slot("s-arai-1222-1400", "arai", "arai-center", "lab-arai", "arai-lab",
             _at(12, 22, 14, 0), 15, p(4500)),
        Slot("s-arai-1222-1530", "arai", "arai-center", "lab-arai", "arai-lab",
             _at(12, 22, 15, 30), 15, p(4500)),
        Slot("s-samal-1222-1030", "samal", "samal-main", "lab-samal", "samal-ecg",
             _at(12, 22, 10, 30), 15, p(3200)),
        Slot("s-samal-1222-1000", "samal", "samal-main", "lab-samal", "samal-lab",
             _at(12, 22, 10, 0), 15, p(5200)),
        Slot("s-samal-1223-0830", "samal", "samal-main", "lab-samal", "samal-lab",
             _at(12, 23, 8, 30), 15, p(5200)),
    ]  # fmt: skip


# Что клиника разрешила законному представителю в демо: запись, визиты, история, анализы,
# документы и план лечения. Платежи, бонусы, переписка и согласия — только сам пациент.
REPRESENTATIVE_SCOPE = ("booking", "visits", "history", "analyses", "documents", "care")


def demo_guardianships() -> dict[str, tuple[Guardianship, ...]]:
    """Вымышленные дети Алии: права на Амину подтверждены, на Армана — ещё нет."""
    return {
        "aliya": (
            Guardianship("amina", "Амина", 2018, True, REPRESENTATIVE_SCOPE),
            Guardianship("arman", "Арман", 2021, False, REPRESENTATIVE_SCOPE),
        )
    }


# Код каталога МИС: одна и та же услуга в разных клиниках (контрольный анализ 6.6).
SERVICE_CODES = {"arai-lab": "lab-blood-control", "samal-lab": "lab-blood-control"}


@dataclass
class DemoStore:
    sharing: ShareStore = field(default_factory=ShareStore, repr=False)
    planner_state: PlannerStore = field(default_factory=PlannerStore, repr=False)
    voice: VoiceStore = field(default_factory=VoiceStore, repr=False)
    identity: IdentityStore = field(default_factory=IdentityStore, repr=False)
    support: SupportStore = field(default_factory=SupportStore, repr=False)
    intakes: IntakeStore = field(default_factory=IntakeStore, repr=False)
    care: CareStore = field(default_factory=CareStore, repr=False)
    clinics: list[Clinic] = field(default_factory=demo_clinics)
    services: list[Service] = field(default_factory=demo_services)
    doctors: list[Doctor] = field(default_factory=demo_doctors)
    slots: list[Slot] = field(default_factory=demo_slots)
    bookings: list[Booking] = field(default_factory=list)
    guardians: dict[str, tuple[Guardianship, ...]] = field(default_factory=demo_guardianships)
    taken: set[str] = field(default_factory=set)
    calls: list[str] = field(default_factory=list)
    faults: dict[str, str] = field(default_factory=dict)
    # MYDOC_FAKE_SHOW_CODES: код врача и пароль нового пациента в stderr, мимо логов.
    # Только локальная проверка: настоящая МИС отправляет их в WhatsApp.
    show_codes: bool = False
    drug_scan_branches: list[str] | None = None
    voice_angime_branches: list[str] | None = None

    # Демо-пароли вымышлены. В реальном клиенте их проверяет только МИС.
    accounts: dict[str, tuple[str, str]] = field(
        default_factory=lambda: {
            PATIENT_PHONE: ("aliya", "aliya-demo"),
            DOCTOR_PHONE: ("dana", "dana-demo"),
            "+77000000050": ("mira", "mira-demo"),
        },
        repr=False,
    )
    representatives: dict[tuple[str, str, str], tuple[FamilyProfile, ...]] = field(
        default_factory=lambda: {
            ("aliya", "arai", "arai-center"): (
                FamilyProfile("amina", "Амина", True),
                FamilyProfile("arman", "Арман", False),
            )
        },
        repr=False,
    )
    grants: dict[str, dict[Role, dict[str, tuple[str, ...]]]] = field(
        default_factory=lambda: {
            "aliya": {
                "patient": {
                    "arai-center": PATIENT_FEATURES,
                    "arai-north": PATIENT_FEATURES,
                    "samal-main": PATIENT_FEATURES,
                }
            },
            "mira": {"doctor": {"samal-main": ("opinions", "shared_documents")}},
            # Дети входа не имеют: их данные открывает представитель (6.7).
            "amina": {"patient": {"arai-center": PATIENT_FEATURES, "samal-main": PATIENT_FEATURES}},
            "arman": {"patient": {"arai-center": PATIENT_FEATURES}},
            "dana": {
                "patient": {"arai-center": PATIENT_FEATURES, "samal-main": PATIENT_FEATURES},
                "doctor": {"arai-center": (*DOCTOR_FEATURES, "clinic_settings", "clinic_reports")},
            },
        }
    )
    codes: dict[str, tuple[str, float, int]] = field(default_factory=dict, repr=False)
    # Время сценария демо. Протоколы обеих ролей по visit_id, формат OpenAPI Protocol.
    now: datetime = field(default_factory=lambda: _at(12, 12, 18))
    protocols: dict[str, dict] = field(default_factory=dict, repr=False)
    protocol_operations: dict[tuple[str, str, str, str, str], dict] = field(
        default_factory=dict, repr=False
    )
    visit_operations: dict[tuple[str, str], tuple[str | None, Booking]] = field(
        default_factory=dict, repr=False
    )
    studies: dict[str, patient.Study] = field(default_factory=dict, repr=False)
    media: dict[str, patient.StudyMedia] = field(default_factory=dict, repr=False)
    upload_keys: dict[tuple[str, str], str] = field(default_factory=dict, repr=False)
    uploads: dict[str, StoredUpload] = field(default_factory=dict, repr=False)
    patient_files: dict[str, tuple[str, str, str, str]] = field(default_factory=dict, repr=False)
    bonuses: dict[tuple[str, str], list[dict]] = field(default_factory=dict, repr=False)
    payments: dict[str, dict] = field(default_factory=dict, repr=False)
    payment_keys: dict[tuple[str, str], str] = field(default_factory=dict, repr=False)
    visit_status_operations: dict[tuple[str, str, str, str, str], dict] = field(
        default_factory=dict, repr=False
    )
    protocol_signatures: dict[str, SignatureImages] = field(default_factory=dict, repr=False)
    signature_operations: dict[tuple[str, str, str, str, str], tuple[tuple[bytes, bytes], dict]] = (
        field(default_factory=dict, repr=False)
    )
