"""Карты пациентов, первый вход и профиль в демо-МИС. Все данные вымышлены."""

import secrets
import sys
from dataclasses import dataclass, field
from datetime import date, datetime
from hashlib import sha256
from time import monotonic
from uuid import uuid4

from app.domain import identity as ident
from app.integrations.mydoc.client import (
    AccessDeniedError,
    MyDocError,
    MyDocValidationError,
    NotFoundError,
    StateConflictError,
)
from app.integrations.mydoc.models import RequestContext

from .faults import mis_call
from .patient import PATIENT_FEATURES

ATTEMPTS = 5
WINDOW = 3600.0
# Без похожих символов: пароль пациент вводит вручную из WhatsApp.
ALPHABET = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"


class TooManyAttempts(MyDocError):
    code = "too_many_attempts"


@dataclass
class Card:
    id: str
    full_name: str
    iin: str | None
    phone: str
    birth_date: date | None
    user_id: str | None = None
    email: str | None = None
    address: str | None = None
    language: ident.Language = "ru"
    version: int = 1
    updated_at: datetime | None = None


def demo_cards() -> dict[str, Card]:
    cards = [
        Card(
            "card-aliya",
            "Алия Сейтова",
            "950315400125",
            "+77000000001",
            date(1995, 3, 15),
            "aliya",
            address="Алматы, ул. Абая, 10",
        ),
        Card(
            "card-dana",
            "Дана Омарова",
            "880720300452",
            "+77000000002",
            date(1988, 7, 20),
            "dana",
            language="kk",
        ),
        # Карта есть, учётной записи ещё нет — первый вход создаёт её.
        Card("card-arman", "Арман Сапаров", "010202500786", "+77000000003", date(2001, 2, 2)),
        # Возможный дубль: та же пациентка без ИИН в другой карте — нужна проверка.
        Card("card-madina-1", "Мадина Ахметова", "921103400239", "+77000000004", date(1992, 11, 3)),
        Card("card-madina-2", "Мадина Ахметова", None, "+77000000004", None),
    ]
    return {c.id: c for c in cards}


@dataclass
class IdentityStore:
    cards: dict[str, Card] = field(default_factory=demo_cards, repr=False)
    verifications: dict[str, tuple[str, str]] = field(default_factory=dict, repr=False)
    operations: dict[str, tuple[str, ident.FirstLoginResult]] = field(
        default_factory=dict, repr=False
    )
    attempts: dict[str, list[float]] = field(default_factory=dict, repr=False)


class IdentityMixin:
    def _limit(self, phone: str) -> None:
        now = monotonic()
        recent = [t for t in self.identity.attempts.get(phone, []) if now - t < WINDOW]
        if len(recent) >= ATTEMPTS:
            raise TooManyAttempts
        self.identity.attempts[phone] = [*recent, now]

    def _verify(self, reason: str, phone: str) -> ident.FirstLoginResult:
        vid = str(uuid4())
        self.identity.verifications[vid] = (reason, phone)
        return ident.FirstLoginResult(
            status="verification_required",
            reason="no_iin" if reason == "no_iin" else "check",
            verification_id=vid,
        )

    def _open_account(self, card: Card) -> ident.FirstLoginResult:
        user_id = card.user_id or "patient-" + uuid4().hex[:12]
        password = "".join(secrets.choice(ALPHABET) for _ in range(10))
        card.user_id = user_id
        self.accounts[card.phone] = (user_id, password)
        branches = {b.id for c in self.clinics for b in c.branches}
        self.grants[user_id] = {"patient": dict.fromkeys(sorted(branches), PATIENT_FEATURES)}
        if self.show_codes:
            # Как и код врача: только в консоль локальной демо-МИС, без номера.
            print(f"[FakeMyDoc] Пароль нового пациента: {password}", file=sys.stderr, flush=True)
        return ident.FirstLoginResult(
            status="sent", delivery="whatsapp", phone_hint=ident.mask_phone(card.phone)
        )

    def _first_login(self, cmd: ident.FirstLogin) -> ident.FirstLoginResult:
        if cmd.no_iin:
            return self._verify("no_iin", cmd.phone)
        iin = cmd.iin or ""
        if not ident.valid_iin(iin):
            # Опечатку пациент исправит сам. Заявку на проверку не создаём.
            return ident.FirstLoginResult(status="verification_required", reason="invalid_iin")
        name = ident.normalize_name(cmd.full_name)
        cards = list(self.identity.cards.values())
        by_iin = [c for c in cards if c.iin == iin]
        if len(by_iin) > 1:
            return self._verify("multiple_cards", cmd.phone)
        account = self.accounts.get(cmd.phone)
        born = ident.iin_birth_date(iin)
        found = by_iin[0] if by_iin else None
        # Другая карта с тем же телефоном или ФИО и датой рождения — возможный дубль.
        similar = [
            c
            for c in cards
            if c is not found
            and (
                c.phone == cmd.phone
                or (ident.normalize_name(c.full_name) == name and c.birth_date in (None, born))
            )
        ]
        if found is None:
            if similar or account:
                return self._verify("possible_duplicate", cmd.phone)
        else:
            if found.phone != cmd.phone or ident.normalize_name(found.full_name) != name:
                return self._verify("mismatch", cmd.phone)
            if similar or (account and account[0] != found.user_id):
                return self._verify("possible_duplicate", cmd.phone)
            if found.user_id:
                return ident.FirstLoginResult(
                    status="account_exists", phone_hint=ident.mask_phone(found.phone)
                )
            return self._open_account(found)
        card = Card("card-" + uuid4().hex[:12], cmd.full_name, iin, cmd.phone, born)
        self.identity.cards[card.id] = card
        return self._open_account(card)

    @mis_call
    async def first_login(self, cmd: ident.FirstLogin, key: str) -> ident.FirstLoginResult:
        digest = sha256(cmd.model_dump_json().encode()).hexdigest()
        if previous := self.identity.operations.get(key):
            if previous[0] != digest:
                raise MyDocValidationError
            return previous[1].model_copy()
        self._limit(cmd.phone)
        result = self._first_login(cmd)
        self.identity.operations[key] = (digest, result)
        return result.model_copy()

    def _card(self, ctx: RequestContext) -> Card:
        if ctx.role != "patient":
            raise AccessDeniedError
        card = next((c for c in self.identity.cards.values() if c.user_id == ctx.user_id), None)
        if card is None:
            raise NotFoundError
        return card

    def _profile(self, card: Card) -> ident.Profile:
        return ident.Profile(
            full_name=card.full_name,
            birth_date=card.birth_date,
            iin=ident.mask_iin(card.iin),
            phone=card.phone,
            email=card.email,
            address=card.address,
            language=card.language,
            version=card.version,
            updated_at=card.updated_at,
            editable=list(ident.EDITABLE),
        )

    @mis_call
    async def patient_profile(self, ctx: RequestContext) -> ident.Profile:
        return self._profile(self._card(ctx))

    @mis_call
    async def update_profile(self, ctx: RequestContext, cmd: ident.ProfileUpdate) -> ident.Profile:
        card = self._card(ctx)
        changes = cmd.changes()
        if cmd.expected_version != card.version:
            # Повтор уже применённого изменения после обрыва не считается конфликтом.
            if all(getattr(card, k) == v for k, v in changes.items()):
                return self._profile(card)
            raise StateConflictError
        for name, value in changes.items():
            setattr(card, name, value)
        card.version += 1
        card.updated_at = self.now
        return self._profile(card)
