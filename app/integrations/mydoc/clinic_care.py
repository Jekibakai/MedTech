"""Чтение в МИС. Изменения проходят через единый apply_care и care_status."""

from datetime import date
from typing import Protocol

from app.domain import clinic_care as clinic
from app.domain import follow_up as care
from app.integrations.mydoc.models import RequestContext


class ClinicCareClient(Protocol):
    async def clinic_preview(
        self, ctx: RequestContext, task_id: str, proposal: care.TrackPrescription
    ) -> clinic.RevisionPreview: ...

    async def clinic_history(self, ctx: RequestContext, task_id: str) -> list[care.Task]: ...

    async def clinic_policy(self, ctx: RequestContext) -> clinic.PolicyView: ...

    async def clinic_reminders(self, ctx: RequestContext) -> list[clinic.Reminder]: ...

    async def clinic_payments(self, ctx: RequestContext) -> list[clinic.ConsultationPayment]: ...

    async def clinic_report(
        self, ctx: RequestContext, start: date, end: date
    ) -> clinic.CareReport: ...
