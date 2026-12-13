"""Вымышленные данные и правила МИС для сопровождения визита."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from math import ceil

from app.domain import visit_support as vs
from app.integrations.mydoc.models import Booking

from .care_store import Participants


@dataclass
class VisitRecord:
    preparation_revision: str | None = None
    preparation_response: str | None = None
    questions_version: int = 0
    checked: list[str] = field(default_factory=list)
    survey: vs.Survey | None = None
    questions: list[vs.Question] = field(default_factory=list)
    explanations: list[vs.Explanation] = field(default_factory=list)


@dataclass
class SupportStore:
    delay_threshold: int = 15
    records: dict[tuple[str, Participants], VisitRecord] = field(default_factory=dict, repr=False)
    events: dict[str, dict[str, datetime]] = field(default_factory=dict)
    commands: dict[tuple[str, str, str], tuple[str, vs.VisitSupport]] = field(
        default_factory=dict, repr=False
    )
    # Текст задан клиникой в демо, медицинские инструкции из названия услуги не выводим.
    instructions: dict[tuple[str, str], list[vs.Instruction]] = field(
        default_factory=lambda: {
            ("arai-center", "arai-lab"): [
                vs.Instruction(
                    id="referral",
                    ru="Возьмите направление на исследование.",
                    kk="Зерттеуге жолдаманы алып келіңіз.",
                ),
                vs.Instruction(
                    id="checkin",
                    ru="Перед процедурой обратитесь в регистратуру.",
                    kk="Процедура алдында тіркеу бөліміне барыңыз.",
                ),
            ],
            ("arai-center", "arai-therapist"): [
                vs.Instruction(
                    id="reports",
                    ru="Подготовьте имеющиеся результаты для врача.",
                    kk="Қолда бар нәтижелерді дәрігерге дайындаңыз.",
                )
            ],
        }
    )

    def seed(self, bookings: list[Booking]) -> None:
        for b in bookings:
            if b.id == "visit-past-s-arai-1216-1030":
                self.records[b.id, Participants.of(b)] = VisitRecord(
                    survey=vs.Survey(
                        wellbeing=6, activity=5, submitted_at=b.slot.start - timedelta(hours=1)
                    )
                )

    def delay(
        self, visit: Booking, bookings: list[Booking], now: datetime
    ) -> tuple[int | None, datetime | None]:
        """Оценка по последнему фактическому событию той же смены за вычетом зазоров."""
        if (
            visit.status not in ("created", "confirmed", "arrived")
            or visit.slot.start.date() != now.date()
        ):
            return None, None
        earlier = sorted(
            (
                v
                for v in bookings
                if v.slot.doctor_id == visit.slot.doctor_id
                and v.slot.clinic_id == visit.slot.clinic_id
                and v.slot.branch_id == visit.slot.branch_id
                and v.slot.start.date() == now.date()
                and v.slot.start < visit.slot.start
                and v.status not in ("cancelled", "no_show")
            ),
            key=lambda v: v.slot.start,
        )
        projected = updated = None
        for b in earlier:
            events = self.events.get(b.id, {})
            duration = timedelta(minutes=b.slot.duration_minutes)
            if b.status == "completed" and "completed" in events:
                projected = updated = events["completed"]
            elif b.status == "in_progress" and "in_progress" in events:
                updated = events.get("estimated_at", events["in_progress"])
                projected = events.get("estimate", updated + duration)
                if projected < now:
                    projected = updated = None
            elif projected is not None:
                projected = max(b.slot.start, projected) + duration
        if projected is None:
            return None, None
        return max(0, ceil((projected - visit.slot.start).total_seconds() / 60)), updated
