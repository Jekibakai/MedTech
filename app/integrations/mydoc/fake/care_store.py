"""Состояние только внутри демо-МИС. В шлюзе отдельного хранилища нет."""

from dataclasses import dataclass, field
from datetime import date, datetime

from app.domain import follow_up as care
from app.domain.clinic_care import ConsultationPayment
from app.domain.opinions import Opinion
from app.integrations.mydoc.models import Booking


@dataclass(frozen=True)
class Participants:
    patient: str
    doctor: str
    clinic: str
    branch: str

    @classmethod
    def of(cls, visit: Booking) -> "Participants":
        slot = visit.slot
        return cls(visit.patient_id, slot.doctor_id, slot.clinic_id, slot.branch_id)


@dataclass
class CheckIn:
    scheduled_at: datetime
    text: str
    case_id: str | None = None
    cancelled: bool = False
    private_reply: str | None = field(default=None, repr=False)


@dataclass
class Assignment:
    id: str
    visit_id: str
    participants: Participants
    version: int
    prescription: care.TrackPrescription
    status: care.TaskStatus = "active"
    marked_at: datetime | None = None
    barrier: care.Barrier | None = None
    reviews: list[care.Review] = field(default_factory=list)
    # У протокола и конкретного назначения разные номера редакций.
    series_id: str = ""
    protocol_version: int = 1
    occurrence: int = 1
    published_at: datetime | None = None
    superseded_by: str | None = None
    barriers: list[tuple[datetime, care.Barrier]] = field(default_factory=list)
    check_in: CheckIn | None = None

    def __post_init__(self) -> None:
        if not self.series_id:
            self.series_id = self.id


@dataclass
class Thread:
    id: str
    visit_id: str
    participants: Participants
    topic: care.Topic
    task_id: str | None = None
    analysis_id: str | None = None
    status: care.CaseStatus = "new"
    messages: list[care.Message] = field(default_factory=list)
    read: dict[str, int] = field(default_factory=dict)
    expected_reply_at: datetime | None = None


@dataclass
class Operation:
    branch_id: str
    clinic_id: str
    fingerprint: str
    receipt: care.Receipt
    features: set[str]
    at: datetime


@dataclass
class CareStore:
    opinions: dict[str, Opinion] = field(default_factory=dict, repr=False)
    file_hashes: dict[tuple[str, str], bytes] = field(default_factory=dict, repr=False)
    opinion_keys: dict[tuple[str, str, str, str], tuple[bytes, str]] = field(
        default_factory=dict, repr=False
    )
    policies: dict[str, care.ContactPolicy] = field(default_factory=dict)
    tasks: dict[str, Assignment] = field(default_factory=dict)
    cases: dict[str, Thread] = field(default_factory=dict)
    operations: dict[tuple[str, str, str], Operation] = field(default_factory=dict)
    revisions: dict[str, int] = field(default_factory=dict)
    policy_versions: dict[str, int] = field(default_factory=dict)
    reminders: dict[str, care.ReminderPreference] = field(default_factory=dict)
    delivered: set[str] = field(default_factory=set)
    repeat_visits: dict[tuple[str, int], str] = field(default_factory=dict)
    payments: dict[str, ConsultationPayment] = field(default_factory=dict)

    def seed(self) -> None:
        task = Assignment(
            id="task-aliya-lab",
            visit_id="visit-past-s-arai-1216-1030",
            participants=Participants("aliya", "dana", "arai", "arai-center"),
            version=1,
            prescription=care.TrackPrescription(
                prescription="Контрольный анализ крови.",
                service_id="arai-lab",
                due_date=date(2026, 12, 22),
                requires_result=True,
            ),
        )
        self.tasks[task.id] = task


def seed_drug(client) -> None:
    """Пример для двух кабинетов демо-клиники Арай. Без привязки к действующей МИС."""
    from app.domain.drug_check import DrugCard

    task = client.care.tasks.get("task-aliya-lab")
    branches = client.drug_scan_branches
    if not task or (branches is not None and "arai-center" not in branches):
        return
    line = "Амлодипин 5 мг, 1 таблетка утром, 30 дней."
    fields = client.protocols[task.visit_id]["content"]["fields"]
    if line in fields["prescriptions"].splitlines():
        return
    fields["prescriptions"] += "\n" + line
    drug = Assignment(
        id="task-aliya-drug",
        visit_id=task.visit_id,
        participants=task.participants,
        version=1,
        prescription=care.TrackPrescription(
            prescription=line,
            drug=DrugCard(
                inn="Амлодипин",
                strength="5 мг",
                form="таблетки",
                regimen="1 таблетка утром",
                duration_days=30,
                allowed_brands=["Норваск", "Амлодипин-Тева", "Амлодипин"],
            ),
            due_date=client.now.date(),
            requires_result=False,
        ),
    )
    client.care.tasks[drug.id] = drug
