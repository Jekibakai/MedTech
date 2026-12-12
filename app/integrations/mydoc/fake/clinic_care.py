"""Чтение настроек, истории назначений и агрегатов из общей демо-МИС."""

from datetime import date

from app.domain import clinic_care as clinic
from app.domain import follow_up as care
from app.integrations.mydoc.client import AccessDeniedError, NotFoundError, StateConflictError
from app.integrations.mydoc.models import RequestContext

from .care_commands import CareCabinet
from .care_reports import report
from .faults import mis_call


class ClinicCareMixin:
    @mis_call
    async def clinic_preview(
        self, ctx: RequestContext, task_id: str, proposal: care.TrackPrescription
    ) -> clinic.RevisionPreview:
        preview, _, _ = CareCabinet(self, ctx).revision(task_id, proposal)
        return preview

    @mis_call
    async def clinic_history(self, ctx: RequestContext, task_id: str) -> list[care.Task]:
        return CareCabinet(self, ctx).history(task_id)

    @mis_call
    async def clinic_policy(self, ctx: RequestContext) -> clinic.PolicyView:
        cab = CareCabinet(self, ctx)
        cab.require("clinic_settings")
        if not cab.doctor:
            raise AccessDeniedError
        return clinic.PolicyView(version=cab.policy_version, policy=cab.policy)

    @mis_call
    async def clinic_reminders(self, ctx: RequestContext) -> list[clinic.Reminder]:
        cab = CareCabinet(self, ctx)
        cab.require("care")
        if cab.doctor:
            raise AccessDeniedError
        reminders = []
        for task_id in cab.data.tasks:
            try:
                item = cab.reminder(cab.task(task_id))
                if item:
                    reminders.append(item)
            except (StateConflictError, AccessDeniedError, NotFoundError):
                continue
        return sorted(reminders, key=lambda r: r.scheduled_at)

    @mis_call
    async def clinic_payments(self, ctx: RequestContext) -> list[clinic.ConsultationPayment]:
        cab = CareCabinet(self, ctx)
        cab.require("payments", "messages")
        if cab.doctor:
            raise AccessDeniedError
        result = []
        for payment in cab.data.payments.values():
            try:
                cab.thread(payment.case_id)
            except (AccessDeniedError, NotFoundError):
                continue
            result.append(payment.model_copy())
        return result

    @mis_call
    async def clinic_report(self, ctx: RequestContext, start: date, end: date) -> clinic.CareReport:
        return report(CareCabinet(self, ctx), start, end)
