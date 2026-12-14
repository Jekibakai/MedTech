"""Одна команда в одном процессе демо-МИС. Все проверки до записи, без await."""

from uuid import uuid4

from app.domain import follow_up as care
from app.integrations.mydoc.client import (
    AccessDeniedError,
    MyDocValidationError,
    NotFoundError,
    StateConflictError,
)
from app.integrations.mydoc.models import Booking

from . import check_ins, patient
from .care_revisions import CareRevisions
from .care_store import Assignment, Operation, Participants, Thread
from .store import SERVICE_CODES


class CareCabinet(CareRevisions):
    def status(self, key: str, digest: str | None = None) -> care.Receipt | None:
        op = self.data.operations.get((self.ctx.role, self.ctx.user_id, key))
        if not op:
            return None
        if op.clinic_id != self.ctx.clinic_id or op.branch_id != self.ctx.branch_id:
            raise AccessDeniedError
        self.require(*op.features)
        receipt = op.receipt
        if receipt.task_id:
            task = self.task(receipt.task_id, history=True)
            if receipt.review_id:
                b = self.visit(task.visit_id, "care")
                review = next(r for r in task.reviews if r.id == receipt.review_id)
                self.document(review.document_id, b.patient_id)
        if receipt.case_id:
            thread = self.thread(receipt.case_id)
            if receipt.sequence:
                self.messages(thread.id, receipt.sequence - 1, 1)
        if receipt.linked_visit_id:
            linked = patient.visit(self.store, self.ctx, receipt.linked_visit_id)
            if not patient.in_branch(self.ctx, linked.slot):
                raise AccessDeniedError
        if receipt.options and any(
            "booking" not in self.grants.get(o.branch_id, ()) for o in receipt.options
        ):
            raise AccessDeniedError
        if digest is not None and digest != op.fingerprint:
            raise MyDocValidationError
        return receipt.model_copy(deep=True)

    def apply(self, key: str, target: str, cmd: care.Command) -> care.Receipt:
        if not key.strip():
            raise MyDocValidationError
        digest = care.fingerprint(target, cmd)
        previous = self.status(key, digest)
        if previous:
            return previous
        features = set()
        if isinstance(cmd, care.TrackPrescription) and cmd.drug:
            features.add("drug_scan")
        if isinstance(cmd, care.ReadMessages):
            thread = self.thread(target)
            if cmd.through > len(thread.messages):
                raise MyDocValidationError
            self.messages(thread.id, cmd.through - 1, 1)
            thread.read[self.ctx.role] = max(cmd.through, thread.read.get(self.ctx.role, 0))
            result = care.Receipt(case_id=target, sequence=cmd.through)
        elif isinstance(cmd, care.OpenCase) and not self.doctor:
            result = self.open_case(cmd)
            if result.payment_id:
                features.add("payments")
        elif isinstance(cmd, care.PublishPrescription) and self.doctor:
            features.add("protocols")
            result = self.publish_revision(target, cmd)
        elif isinstance(cmd, care.UpdateContactPolicy) and self.doctor:
            features.add("clinic_settings")
            result = self.set_policy(cmd)
        elif isinstance(cmd, care.ReminderPreference) and not self.doctor:
            result = self.set_preference(target, cmd)
        elif isinstance(cmd, care.ClaimReminder) and not self.doctor:
            result = self.claim(target, cmd)
        elif isinstance(cmd, care.ScheduleCheckIn) and self.doctor:
            features.add("messages")
            result = check_ins.schedule(self, target, cmd)
        elif isinstance(cmd, care.ReplyCheckIn) and not self.doctor:
            result = check_ins.reply(self, target, cmd)
        elif isinstance(cmd, care.LinkVisit) and not self.doctor:
            features.add("visits")
            result = self.link(target, cmd)
        elif isinstance(cmd, care.SendMessage) and not isinstance(cmd, care.OpenCase):
            result = self.send(target, cmd)
        elif isinstance(cmd, care.CaseAction) and self.doctor:
            result = self.action(target, cmd)
        elif isinstance(cmd, care.ReviewDecision) and self.doctor:
            result = self.decide(target, cmd)
        elif isinstance(cmd, care.TrackPrescription) and self.doctor:
            features.add("protocols")
            result = self.track(target, cmd)
        elif not self.doctor and isinstance(
            cmd, (care.CompleteTask, care.ReportBarrier, care.SubmitResult)
        ):
            task = self.task(target)
            if task.status in ("completed", "pending_review"):
                raise StateConflictError
            if isinstance(cmd, care.SubmitResult):
                result = self.submit(task, cmd)
            elif isinstance(cmd, care.ReportBarrier):
                result = self.barrier(task, cmd)
            else:
                if task.marked_at or task.status == "clarification":
                    raise StateConflictError
                task.marked_at = self.now
                task.status = (
                    "awaiting_result" if task.prescription.requires_result else "completed"
                )
                result = care.Receipt(task_id=task.id, task_status=task.status)
        else:
            raise AccessDeniedError
        self.data.operations[self.ctx.role, self.ctx.user_id, key] = Operation(
            self.ctx.branch_id,
            self.ctx.clinic_id,
            digest,
            result.model_copy(deep=True),
            features,
            self.now,
        )
        return result

    def options(self, task: Assignment) -> list[care.ServiceOption]:
        """Только подтверждённый ID услуги. Совпадение названий не даёт замену."""
        if "booking" not in self.features or not task.prescription.service_id:
            return []
        return self.service_options({task.prescription.service_id})

    def control_options(self, task_id: str) -> list[care.ServiceOption]:
        """Контрольный анализ (6.6): варианты в клинике контекста, нужны `care` и `booking`.

        Назначение может быть из другой клиники: из него берётся только услуга. Замена услуги —
        только по коду каталога МИС (`SERVICE_CODES`), не по совпадению названий.
        """
        self.require("care", "booking")
        task = self.data.tasks.get(task_id)
        if not task or task.participants.patient != self.ctx.user_id or self.doctor:
            raise NotFoundError
        protocol = self.store.protocols.get(task.visit_id)
        if not protocol or protocol["status"] != "published" or not self.current(task):
            raise StateConflictError
        service_id = task.prescription.service_id
        if not service_id or not task.prescription.requires_result or task.status != "active":
            return []
        code = SERVICE_CODES.get(service_id)
        same = {
            s.id
            for s in self.store.services
            if s.clinic_id == self.ctx.clinic_id
            and (s.id == service_id or (code is not None and SERVICE_CODES.get(s.id) == code))
        }
        return self.service_options(same)

    def service_options(self, service_ids: set[str]) -> list[care.ServiceOption]:
        options = []
        for clinic in self.store.clinics:
            if clinic.id != self.ctx.clinic_id:
                continue
            for branch in clinic.branches:
                if "booking" not in self.grants.get(branch.id, ()):
                    continue
                for service_id in sorted(service_ids):
                    slots = sorted(
                        (
                            s
                            for s in self.store.slots
                            if s.service_id == service_id
                            and s.branch_id == branch.id
                            and s.clinic_id == clinic.id
                            and s.start > self.now
                            and s.id not in self.store.taken
                        ),
                        key=lambda s: s.start,
                    )
                    for price in dict.fromkeys(s.price for s in slots):
                        options.append(
                            care.ServiceOption(
                                clinic_id=clinic.id,
                                clinic=clinic.name,
                                branch_id=branch.id,
                                branch=branch.name,
                                address=branch.address,
                                service_id=service_id,
                                price=str(price) if price is not None else None,
                                slot_ids=[s.id for s in slots if s.price == price],
                                starts=[s.start for s in slots if s.price == price],
                            )
                        )
        return options

    def barrier(self, task: Assignment, cmd: care.ReportBarrier) -> care.Receipt:
        step = care.NEXT_STEP[cmd.reason]
        options = []
        if cmd.reason in ("cost", "time", "distance"):
            options = self.options(task)
            if not options or (cmd.reason == "cost" and all(o.price is None for o in options)):
                step = "contact_clinic"
        elif cmd.reason == "external_lab":
            if not self.can_submit(task):
                step = "contact_clinic"
        elif (
            "messages" not in self.features
            or not self.contact(self.visit(task.visit_id, "care"), task=True).available
        ):
            step = "contact_clinic"
        task.barriers.append((self.now, cmd.reason))
        task.barrier = cmd.reason
        return care.Receipt(
            task_id=task.id, task_status=task.status, next_step=step, options=options
        )

    def existing(
        self, b: Booking, topic: care.Topic, task_id: str | None, analysis_id: str | None = None
    ) -> Thread | None:
        return next(
            (
                c
                for c in self.data.cases.values()
                if c.visit_id == b.id
                and c.participants == Participants.of(b)
                and c.task_id == task_id
                and c.topic == topic
                and c.analysis_id == analysis_id
                and c.status != "resolved"
            ),
            None,
        )

    def check_files(self, b: Booking, ids: tuple[str, ...]) -> None:
        if ids and (self.doctor or not self.recipient(b, "chart")):
            raise AccessDeniedError
        for doc_id in ids:
            self.document(doc_id, b.patient_id)

    def append(self, thread: Thread, status: care.CaseStatus, **kwargs) -> care.Receipt:
        sequence = len(thread.messages) + 1
        msg = care.Message(sequence=sequence, author=self.ctx.role, sent_at=self.now, **kwargs)
        if self.doctor:
            if msg.event != "take" or msg.text:
                thread.expected_reply_at = None
        elif thread.expected_reply_at is None:
            thread.expected_reply_at = self.policy.expected_at(self.now)
        thread.status = status
        thread.messages.append(msg)
        self.data.cases[thread.id] = thread
        return care.Receipt(
            case_id=thread.id, case_status=status, sequence=sequence, version=sequence
        )

    def open_case(self, cmd: care.OpenCase) -> care.Receipt:
        b = self.visit(cmd.visit_id, "messages")
        if cmd.task_id and self.task(cmd.task_id).visit_id != b.id:
            raise AccessDeniedError
        if cmd.analysis_id:
            self.analysis(cmd.analysis_id, b.patient_id)
        if not self.contact(b, task=bool(cmd.task_id), analysis=bool(cmd.analysis_id)).available:
            raise AccessDeniedError
        if self.existing(b, cmd.topic, cmd.task_id, cmd.analysis_id):
            raise StateConflictError
        self.check_files(b, cmd.document_ids)
        thread = Thread(
            str(uuid4()), b.id, Participants.of(b), cmd.topic, cmd.task_id, cmd.analysis_id
        )
        payment = self.checkout(thread, cmd.payment)
        result = self.append(thread, "new", text=cmd.text, document_ids=cmd.document_ids)
        if payment:
            self.data.payments[payment.id] = payment
            result.payment_id = payment.id
            result.payment_status = payment.status
        return result

    def send(self, case_id: str, cmd: care.SendMessage) -> care.Receipt:
        thread = self.thread(case_id)
        if thread.status == "resolved":
            raise StateConflictError
        if not self.can_reply(thread) and not (cmd.document_ids and self.requested_file(thread)):
            raise AccessDeniedError
        self.check_files(self.visit(thread.visit_id, "messages"), cmd.document_ids)
        status = "new" if not self.doctor and thread.status == "new" else "in_progress"
        if not self.doctor and len(thread.messages) == 1 and thread.messages[0].event == "check_in":
            status = "new"
        return self.append(thread, status, text=cmd.text, document_ids=cmd.document_ids)

    def action(self, case_id: str, cmd: care.CaseAction) -> care.Receipt:
        thread = self.thread(case_id)
        if thread.status == "resolved" or cmd.version != len(thread.messages):
            raise StateConflictError
        if cmd.action == "take" and thread.status != "new":
            raise StateConflictError
        if cmd.service_id:
            self.validate_service(cmd.service_id)
        status = {"resolve": "resolved", "request_documents": "waiting_patient"}.get(
            cmd.action, "in_progress"
        )
        return self.append(
            thread, status, event=cmd.action, text=cmd.text, service_id=cmd.service_id
        )

    def submit(self, task: Assignment, cmd: care.SubmitResult) -> care.Receipt:
        if not self.can_submit(task):
            raise AccessDeniedError
        b = self.visit(task.visit_id, "care")
        self.check_files(b, (cmd.document_id,))
        if any(r.document_id == cmd.document_id for r in task.reviews):
            raise StateConflictError
        # Даже при закрытом чате МИС может принимать результат в срок назначения.
        thread = None
        if "messages" in self.features:
            previous = self.existing(b, "result", task.id)
            if previous:
                correction = (
                    task.status == "clarification"
                    and self.policy.allow_requested_files_after_expiry
                    and self.can_deliver(previous, b)
                )
                if self.can_reply(previous) or self.requested_file(previous) or correction:
                    thread = previous
            elif self.policy.fee == "0" and self.contact(b, task=True).available:
                thread = Thread(str(uuid4()), b.id, Participants.of(b), "result", task.id)
        review = care.Review(
            id=str(uuid4()),
            task_id=task.id,
            version=task.version,
            document_id=cmd.document_id,
            submitted_at=self.now,
            text=cmd.text,
            case_id=thread.id if thread else None,
        )
        result = care.Receipt()
        if thread:
            result = self.append(
                thread,
                "in_progress" if thread.status != "new" else "new",
                text=cmd.text,
                document_ids=(cmd.document_id,),
                event="submission",
                review_id=review.id,
            )
        task.reviews.append(review)
        task.status = "pending_review"
        result.review_id = review.id
        result.task_id = task.id
        result.task_status = task.status
        return result

    def decide(self, review_id: str, cmd: care.ReviewDecision) -> care.Receipt:
        self.require("care", "chart")
        for assignment in self.data.tasks.values():
            review = next((r for r in assignment.reviews if r.id == review_id), None)
            if review:
                break
        else:
            raise NotFoundError
        task = self.task(assignment.id, history=True)
        b = self.visit(task.visit_id, "care")
        self.document(review.document_id, b.patient_id)
        if review.decision or task.status != "pending_review" or review.version != task.version:
            raise StateConflictError
        result = care.Receipt()
        if review.case_id and "messages" in self.features:
            thread = self.thread(review.case_id)
            if thread.status != "resolved":
                result = self.append(
                    thread,
                    "waiting_patient" if cmd.decision == "clarification" else "in_progress",
                    text=cmd.comment,
                    event="decision",
                    review_id=review.id,
                    decision=cmd.decision,
                )
        review.decision = cmd.decision
        review.comment = cmd.comment
        review.reviewer_id = self.ctx.user_id
        review.reviewed_at = self.now
        task.status = "completed" if cmd.decision == "accepted" else "clarification"
        result.review_id = review.id
        result.task_id = task.id
        result.task_status = task.status
        return result
