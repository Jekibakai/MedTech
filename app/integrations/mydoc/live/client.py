"""Настоящая МИС MyDoc (REST API v1.1) поверх демо-МИС.

Клиника ``md`` — тестовый подписчик MyDoc «MD» с его настоящими филиалами. Запросы в контексте
этой клиники идут в API MyDoc. Клиники «Арай» и «Самал» и функции, для которых в API пока нет
методов (вход, бонусы, оплата, чат, протокол врача, смена статуса приёма), остаются в локальной
реализации демо-МИС и помечены в приложении как «Демо» (эксперт MyDoc: «если нужных методов
нет в API — можно реализовать локально»).

Что берём из MyDoc:
- филиалы ``/branches``, услуги ``/bookingservices``, врачи ``/bookingstaff``, свободные окна
  ``/bookingavailability`` (окна режем на начала приёма по длительности услуги у врача);
- запись ``POST /appointments`` (источник из ``/patientsources``, страна из ``/countries``),
  отмена ``DELETE /appointments/{id}``, перенос ``PATCH /appointments/{id}``;
- визиты пациента и расписание врача ``/journal``, карточка ``/patients``;
- заключения ``/patientseeing`` — только ``status = 1`` (готовые).

Шлюз не хранит медданные: визиты из ``/journal`` копируются в память процесса только чтобы
переиспользовать проверки прав и правила демо-кабинетов, и перечитываются при каждом запросе.
Протоколы, сохранённые врачом в приложении, живут в памяти шлюза («не отправлено в MyDoc»):
метода записи протокола в API нет. Так же — согласия, запись приёма и черновик (6.1).
"""

import asyncio
import logging
import re
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from hashlib import sha256

from app.domain import identity as ident
from app.domain import intake as it
from app.domain import voice as v
from app.domain.identity import Profile
from app.domain.lab_trends import LabValues
from app.domain.planner import DuplicateCheck, DuplicateResult
from app.integrations.mydoc.client import (
    AccessDeniedError,
    InvalidCredentialsError,
    MyDocValidationError,
    NotFoundError,
    SlotTakenError,
    UnavailableError,
)
from app.integrations.mydoc.fake import FakeMyDocClient
from app.integrations.mydoc.fake import doctor as demo_doctor
from app.integrations.mydoc.fake.identity import Card
from app.integrations.mydoc.fake.patient import check_access, in_branch
from app.integrations.mydoc.fake.store import ALMATY
from app.integrations.mydoc.models import (
    Access,
    Booking,
    Branch,
    Clinic,
    ContextOverview,
    Doctor,
    RequestContext,
    Role,
    Service,
    SignatureImages,
    Slot,
    VisitSummary,
)

from . import seeing as exams
from .http import MyDocApiError, MyDocHttp

log = logging.getLogger(__name__)

CLINIC = "md"
# "chat" — Angime (7.2): чат только читает расписание; запись создаёт кнопка через "booking".
PATIENT_FEATURES = ("booking", "visits", "history", "documents", "chat", "voice_angime", "payments")
DOCTOR_FEATURES = ("schedule", "visit_status", "chart", "protocols")
# Статусы /journal → статусы визита шлюза.
STATUSES = {1: "created", 2: "arrived", 3: "no_show", 4: "confirmed", 5: "confirmed"}
SLOT_ID = re.compile(r"^md-slot-(\d+)-(\d+)-(\d+)-(\d{8})(\d{2})(\d{2})$")
# Справочники меняются редко, окна — часто. Сроки кэша в секундах.
CATALOG_TTL = 600
STAFF_TTL = 120
WINDOWS_TTL = 20
JOURNAL_TTL = 10
MIN_LEAD = timedelta(minutes=15)  # не предлагать окно, которое начинается прямо сейчас
DEFAULT_SOURCE_NAMES = ("интернет", "повторные")


@dataclass(frozen=True, slots=True)
class LiveAccount:
    """Тестовая учётная запись шлюза (метода входа в API MyDoc пока нет)."""

    role: Role
    phone: str  # +77001234567
    password: str
    mydoc_id: int | None = None  # ID пациента или сотрудника; нет — ищем по телефону
    branches: tuple[int, ...] = ()  # врач: филиалы; пусто — все филиалы подписчика


def _branch(branch: int) -> str:
    return f"{CLINIC}-{branch}"


def _branch_id(branch_key: str) -> int:
    return int(branch_key.removeprefix(f"{CLINIC}-"))


def _num(value: str, prefix: str) -> int:
    if not value.startswith(prefix) or not value.removeprefix(prefix).isdigit():
        raise NotFoundError(value)
    return int(value.removeprefix(prefix))


def _digits(phone: str) -> str:
    return re.sub(r"\D", "", phone)


def _day_start(value: int | str) -> datetime:
    if isinstance(value, str) and not value.isdigit():
        return datetime.combine(date.fromisoformat(value[:10]), time(), ALMATY)
    return datetime.fromtimestamp(int(value), ALMATY)


def _visit_start(row: dict) -> datetime:
    day = _day_start(row.get("day") or 0)
    start = int(row.get("timefrom") or 0)
    # В документации timefrom — timestamp, в тестовом контуре — секунды от начала суток.
    if start >= 86400:
        return datetime.fromtimestamp(start, ALMATY)
    return day + timedelta(seconds=start)


class LiveMyDocClient(FakeMyDocClient):
    """Контракт ``MyDocClient``: клиника ``md`` — API MyDoc, остальное — демо-МИС."""

    http: MyDocHttp

    @classmethod
    def connect(
        cls,
        http: MyDocHttp,
        *,
        accounts: list[LiveAccount],
        branch_ids: list[int] | None = None,
        clinic_name: str = "MD",
        source_id: int | None = None,
    ) -> "LiveMyDocClient":
        client = cls.with_visits()
        client.http = http
        client.live_accounts = list(accounts)
        # Пациенты, получившие пароль первым входом (2.6) на номер из своей карты MyDoc.
        client.live_registered: set[str] = set()
        client.live_branch_filter = set(branch_ids or ())
        client.live_clinic_name = clinic_name
        client.live_source = source_id
        client.live_country: int | None = None
        client.live_branches: dict[int, str] = {}
        client.live_ready = False
        client.green = None
        client.code_requests = {}
        client.live_lock = asyncio.Lock()
        client.live_doctors: dict[str, Doctor] = {}
        client.live_services: dict[str, Service] = {}
        client.live_names: dict[str, str] = {}
        # Ключ идемпотентности записи → визит; «в пути» — запрос ушёл, ответа нет.
        client.live_keys: dict[tuple[str, str], Booking] = {}
        client.live_pending: dict[tuple[str, str], Slot] = {}
        client.now = datetime.now(ALMATY)
        return client

    # ---------- подготовка ----------

    def _tick(self) -> None:
        # Демо-МИС живёт по времени сценария, настоящая клиника — по реальному времени.
        self.now = datetime.now(ALMATY)

    @staticmethod
    def is_live(ctx: RequestContext | None) -> bool:
        return ctx is not None and ctx.clinic_id == CLINIC

    async def _ensure(self) -> None:
        self._tick()
        if self.live_ready:
            return
        async with self.live_lock:
            if self.live_ready:
                return
            try:
                await self._bootstrap()
            except (UnavailableError, MyDocApiError, NotFoundError, AccessDeniedError):
                log.warning("mydoc: подготовка клиники MD не удалась, повторим позже")
                return
            self.live_ready = True

    async def _bootstrap(self) -> None:
        rows = await self.http.get("branches", ttl=CATALOG_TTL) or []
        branches = {
            int(b["id"]): str(b.get("short_name") or b.get("name") or f"Филиал {b['id']}")
            for b in rows
            if not self.live_branch_filter or int(b["id"]) in self.live_branch_filter
        }
        if not branches:
            raise AccessDeniedError
        self.live_branches = branches
        clinic = Clinic(
            CLINIC,
            self.live_clinic_name,
            tuple(
                Branch(
                    _branch(i),
                    CLINIC,
                    name,
                    str(next((r.get("address") for r in rows if int(r["id"]) == i), None) or ""),
                )
                for i, name in branches.items()
            ),
            cancel_notice_hours=2,
            reschedule_notice_hours=4,
        )
        self.clinics = [c for c in self.clinics if c.id != CLINIC] + [clinic]
        countries = await self.http.get("countries", {"code": "KZ"}, ttl=CATALOG_TTL) or []
        self.live_country = int(countries[0]["id"]) if countries else 1
        if self.live_source is None:
            sources = await self.http.get("patientsources", ttl=CATALOG_TTL) or []
            # ID берём из ответа, не хардкодим (чат хакатона).
            named = [
                s for s in sources if str(s.get("name", "")).casefold() in DEFAULT_SOURCE_NAMES
            ]
            chosen = named[0] if named else (sources[0] if sources else None)
            if chosen is None:
                raise MyDocApiError("нет источников пациента", 200)
            self.live_source = int(chosen["id"])
        for account in self.live_accounts:
            try:
                await self._register(account)
            except (NotFoundError, MyDocApiError):
                log.warning("mydoc: тестовая учётная запись (%s) не найдена в МИС", account.role)

    async def _register(self, account: LiveAccount) -> None:
        mydoc_id = account.mydoc_id
        allowed = [b for b in self.live_branches if not account.branches or b in account.branches]
        if not allowed:
            raise NotFoundError
        if account.role == "patient":
            if mydoc_id is None:
                found = await self.http.get("patients", {"phone": _digits(account.phone)}) or []
                found = [
                    p for p in found if _digits(str(p.get("phone") or "")) == _digits(account.phone)
                ]
                if len(found) != 1 or found[0].get("online_access") != 1:
                    raise NotFoundError
                mydoc_id = int(found[0]["id"])
            user_id = f"md-p-{mydoc_id}"
            grants = dict.fromkeys((_branch(b) for b in allowed), PATIENT_FEATURES)
        else:
            if mydoc_id is None:
                users = await self.http.get("users", {"username": _digits(account.phone)}) or []
                users = [
                    u
                    for u in users
                    if _digits(str(u.get("username") or "")) == _digits(account.phone)
                ]
                if len(users) != 1:
                    raise NotFoundError
                mydoc_id = int(users[0]["id"])
            user_id = f"md-u-{mydoc_id}"
            grants = dict.fromkeys((_branch(b) for b in allowed), DOCTOR_FEATURES)
            name = await self._user_name(mydoc_id)
            self.live_doctors[user_id] = Doctor(
                user_id, CLINIC, name, "", tuple(_branch(b) for b in allowed)
            )
            self._remember_doctor(self.live_doctors[user_id])
        self.accounts[account.phone] = (user_id, account.password)
        self.grants.setdefault(user_id, {})[account.role] = grants

    def _remember_doctor(self, doctor: Doctor) -> None:
        self.live_doctors[doctor.id] = doctor
        # Кабинет врача демо-МИС ищет врачей и услуги в общих списках.
        self.doctors = [d for d in self.doctors if d.id != doctor.id] + [doctor]

    def _remember_service(self, service: Service) -> None:
        self.live_services[service.id] = service
        self.services = [s for s in self.services if s.id != service.id] + [service]

    async def _user_name(self, user_id: int) -> str:
        users = await self.http.get("users", {"limit": 200}, ttl=CATALOG_TTL) or []
        for user in users:
            if int(user["id"]) == user_id:
                return str(user.get("fullname") or "Врач")
        return "Врач"

    # ---------- вход и права ----------

    async def authenticate(self, role: Role, phone: str, password: str) -> str:
        await self._ensure()
        return await super().authenticate(role, phone, password)

    async def request_doctor_code(self, phone: str) -> int:
        await self._ensure()
        user = self.accounts.get(phone, ("",))[0]
        if not user.startswith("md-u-"):
            return await super().request_doctor_code(phone)
        import secrets
        from time import monotonic

        from app.integrations.mydoc.fake.client import CODE_TTL

        if not self.green or not self.green.green:
            return CODE_TTL
        now = monotonic()
        if self.code_requests.get(phone, 0) > now:
            return CODE_TTL
        self.code_requests[phone] = now + 60
        staff = await self.http.get("users", {"id": _num(user, "md-u-")}) or []
        if not any(
            f"md-u-{r.get('id')}" == user
            and _digits(str(r.get("username") or "")) == _digits(phone)
            for r in staff
        ):
            return CODE_TTL
        code = f"{secrets.randbelow(1000000):06d}"
        await self.green.whatsapp(
            phone, f"MyDoc · Код: {code}. Никому не сообщайте код. Кодты ешкімге айтпаңыз."
        )
        self.codes[phone] = (code, monotonic() + CODE_TTL, 5)
        return CODE_TTL

    # ---------- первый вход пациента (2.6) ----------

    async def first_login(self, cmd: ident.FirstLogin, key: str) -> ident.FirstLoginResult:
        """Карту ищем в MyDoc по ИИН и телефону; нет карты и похожих — создаём её в MyDoc.

        Пароль уходит только в WhatsApp. Без Green API шлюз ничего не создаёт (503).
        Повтор с тем же ключом возвращает прежний ответ, в МИС второй раз не идём.
        """
        if cmd.no_iin or not ident.valid_iin(cmd.iin or ""):
            return await super().first_login(cmd, key)
        digest = sha256(cmd.model_dump_json().encode()).hexdigest()
        if previous := self.identity.operations.get(key):
            if previous[0] != digest:
                raise MyDocValidationError
            return previous[1].model_copy()
        self._limit(cmd.phone)
        if not self.green or not self.green.green:
            raise UnavailableError
        await self._ensure()
        await self._live_cards(cmd)
        result = self._first_login(cmd)
        if result.status == "sent":
            await self.green.whatsapp(
                cmd.phone,
                f"MyDoc · Пароль для входа: {self.accounts[cmd.phone][1]}. "
                "Никому не сообщайте. Құпиясөзді ешкімге айтпаңыз.",
            )
        self.identity.operations[key] = (digest, result)
        return result.model_copy()

    def _card_from(self, row: dict) -> Card:
        mis_id = int(row["id"])
        user = f"md-p-{mis_id}"
        born = None
        try:
            born = date.fromisoformat(str(row.get("dob") or "")[:10])
        except ValueError:
            born = None
        return Card(
            f"md-card-{mis_id}",
            str(row.get("fio") or ""),
            str(row.get("iin") or "") or None,
            "+" + _digits(str(row.get("phone") or "")),
            born,
            user_id=user if any(u == user for u, _ in self.accounts.values()) else None,
        )

    async def _live_cards(self, cmd: ident.FirstLogin) -> None:
        rows: dict[int, dict] = {}
        for params in ({"iin": cmd.iin}, {"phone": _digits(cmd.phone)}):
            for row in await self.http.get("patients", params) or []:
                rows[int(row["id"])] = row
        if not rows and cmd.phone not in self.accounts:
            rows[await self._create_card(cmd)] = {}
            for row in await self.http.get("patients", {"iin": cmd.iin}) or []:
                rows[int(row["id"])] = row
        for row in rows.values():
            if row:
                card = self._card_from(row)
                self.identity.cards[card.id] = card

    async def _create_card(self, cmd: ident.FirstLogin) -> int:
        iin = cmd.iin or ""
        born = ident.iin_birth_date(iin)
        if born is None or not self.live_branches:
            raise MyDocValidationError
        data = await self.http.post(
            "patients",
            {
                "branch_id": next(iter(self.live_branches)),
                "source": self.live_source,
                "country_id": self.live_country or 1,
                "cl_name": cmd.full_name,
                "cl_dob": f"{born:%d.%m.%Y}",
                # 7-я цифра ИИН: нечётная — мужской пол (в MyDoc 1), чётная — женский (0).
                "cl_sex": "1" if int(iin[6]) % 2 else "0",
                "cl_phone": _digits(cmd.phone),
                "cl_resident": 1,
                "cl_iin": iin,
            },
        )
        return int(data["id"])

    def _open_account(self, card: Card) -> ident.FirstLoginResult:
        if not card.id.startswith("md-card-"):
            return super()._open_account(card)
        card.user_id = "md-p-" + card.id.removeprefix("md-card-")
        result = super()._open_account(card)
        self.live_registered.add(card.user_id)
        self.grants[card.user_id] = {
            "patient": dict.fromkeys((_branch(b) for b in self.live_branches), PATIENT_FEATURES)
        }
        return result

    async def verify_doctor_code(self, phone: str, code: str) -> str:
        await self._ensure()
        return await super().verify_doctor_code(phone, code)

    async def access(self, user_id: str) -> Access:
        await self._ensure()
        if user_id.startswith("md-p-"):
            await self._patient_identity(user_id)
        elif user_id.startswith("md-u-"):
            uid = _num(user_id, "md-u-")
            # /users filters by branch, so a revoked membership takes effect immediately.
            # MyDoc spells this one parameter `branche_id` and rejects `branch_id` with 400.
            access = await super().access(user_id)
            valid = set()
            for branch in self.grants.get(user_id, {}).get("doctor", {}):
                users = (
                    await self.http.get("users", {"id": uid, "branche_id": _branch_id(branch)})
                    or []
                )
                if any(u.get("id") == uid for u in users):
                    valid.add(branch)
            if not valid:
                raise AccessDeniedError
            return replace(
                access,
                roles=tuple(
                    replace(
                        r,
                        clinics=tuple(
                            replace(c, branches=tuple(b for b in c.branches if b.id in valid))
                            for c in r.clinics
                        ),
                    )
                    for r in access.roles
                ),
            )
        return await super().access(user_id)

    async def _patient_identity(self, user_id: str) -> dict:
        uid = _num(user_id, "md-p-")
        rows = await self.http.get("patients", {"id": uid}) or []
        matches = [p for p in rows if p.get("id") == uid and p.get("online_access") == 1]
        if len(matches) != 1:
            raise AccessDeniedError
        phone = _digits(str(matches[0].get("phone") or ""))
        allowed = {a.phone for a in self.live_accounts if a.role == "patient"}
        if user_id in self.live_registered:
            allowed.update(p for p, (u, _) in self.accounts.items() if u == user_id)
        if not any(
            _digits(p) == phone and self.accounts.get(p, (None,))[0] == user_id for p in allowed
        ):
            raise AccessDeniedError
        return matches[0]

    async def patient_clinics(self, patient_id: str) -> list[Clinic]:
        await self._ensure()
        return await super().patient_clinics(patient_id)

    async def context_overview(self, context: RequestContext) -> ContextOverview:
        if not self.is_live(context):
            return await super().context_overview(context)
        await self._ensure()
        services = []
        if context.role == "patient" and "booking" in context.features:
            services = await self.patient_services(context, "")
        visits = []
        if context.role == "patient" and "visits" in context.features:
            visits = [
                VisitSummary(b.id, b.slot, b.status) for b in await self.patient_visits(context)
            ]
        elif context.role == "doctor" and "schedule" in context.features:
            rows = await self.doctor_schedule(context, self.now.date())
            visits = [
                VisitSummary(r["visit_id"], r["slot"], r["status"]) for r in rows if r["visit_id"]
            ]
        return ContextOverview(context, services, visits)

    # ---------- справочники ----------

    def _service_from(self, row: dict, branch: int, specialty: str = "") -> Service:
        cost = row.get("minCost") or row.get("cost")
        duration = int(row.get("duration") or 1800)
        # В /bookingservices длительность в секундах, в /services — в минутах.
        minutes = duration // 60 if duration >= 300 else duration
        return Service(
            f"md-s-{row['id']}",
            CLINIC,
            str(row.get("name") or "Услуга"),
            specialty,
            Decimal(str(cost)) if cost not in (None, "") else None,
            max(minutes, 5),
        )

    async def _branch_services(self, branch: int) -> list[Service]:
        data = await self.http.get("bookingservices", {"branch_id": branch}, ttl=STAFF_TTL) or {}
        categories = {int(c["id"]): str(c.get("name") or "") for c in data.get("categories", [])}
        result = []
        for row in data.get("services", []):
            if row.get("status", 1) != 1:
                continue
            service = self._service_from(
                row, branch, categories.get(int(row.get("cat_id") or 0), "")
            )
            self._remember_service(service)
            result.append(service)
        return result

    async def _staff(self, branch: int, service: int) -> list[Doctor]:
        rows = await self.http.get(
            "bookingstaff", {"branch_id": branch, "service_ids": str(service)}, ttl=STAFF_TTL
        )
        doctors = []
        for row in rows or []:
            uid = f"md-u-{row['id']}"
            known = self.live_doctors.get(uid)
            branches = tuple(sorted({*(known.branch_ids if known else ()), _branch(branch)}))
            doctor = Doctor(
                uid,
                CLINIC,
                str(row.get("fullname") or "Врач"),
                str(row.get("position") or ""),
                branches,
            )
            self._remember_doctor(doctor)
            doctors.append(doctor)
        return doctors

    async def get_doctor(self, doctor_id: str) -> Doctor:
        if not doctor_id.startswith("md-u-"):
            return await super().get_doctor(doctor_id)
        if doctor_id in self.live_doctors:
            return self.live_doctors[doctor_id]
        name = await self._user_name(_num(doctor_id, "md-u-"))
        doctor = Doctor(doctor_id, CLINIC, name, "", tuple(_branch(b) for b in self.live_branches))
        self._remember_doctor(doctor)
        return doctor

    async def _branch_service(self, branch: int, service_num: int) -> Service:
        """Услуга с ценой своего филиала: в филиалах MD цена одной услуги может отличаться."""
        service_id = f"md-s-{service_num}"
        for service in await self._branch_services(branch):
            if service.id == service_id:
                return service
        return await self.get_service(service_id)

    async def get_service(self, service_id: str) -> Service:
        if not service_id.startswith("md-s-"):
            return await super().get_service(service_id)
        if service_id in self.live_services:
            return self.live_services[service_id]
        rows = (
            await self.http.get("services", {"id": _num(service_id, "md-s-")}, ttl=CATALOG_TTL)
            or []
        )
        if not rows:
            raise NotFoundError(service_id)
        service = self._service_from(rows[0], int(rows[0].get("branch_id") or 0))
        self._remember_service(service)
        return service

    # ---------- запись ----------

    async def patient_services(self, ctx: RequestContext, query: str) -> list[Service]:
        if not self.is_live(ctx):
            return await super().patient_services(ctx, query)
        await self._ensure()
        check_access(self, ctx, "booking")
        words = query.casefold().split()
        return [
            s
            for s in await self._branch_services(_branch_id(ctx.branch_id))
            if not words
            or any(w in s.name.casefold() or w in s.specialty.casefold() for w in words)
        ]

    async def search_services(self, clinic_id: str | None, query: str) -> list[Service]:
        """Поиск Angime: услуги MD читаем из API по филиалам, демо-клиники — как раньше."""
        if clinic_id in (None, CLINIC):
            try:
                await self._ensure()
                for branch in self.live_branches:
                    await self._branch_services(branch)
            except (UnavailableError, MyDocApiError):
                if clinic_id == CLINIC:
                    raise
        return await super().search_services(clinic_id, query)

    async def patient_doctors(self, ctx: RequestContext, service_id: str) -> list[Doctor]:
        if not self.is_live(ctx):
            return await super().patient_doctors(ctx, service_id)
        await self._ensure()
        check_access(self, ctx, "booking")
        return await self._staff(_branch_id(ctx.branch_id), _num(service_id, "md-s-"))

    async def _windows(
        self, branch: int, service: int, staff: int, day: date | None, *, fresh: bool = False
    ) -> dict:
        params: dict[str, str | int] = {
            "branch_id": branch,
            "service_ids": str(service),
            "staff_id": staff,
        }
        if day is not None:
            params["datetime"] = day.isoformat()
        return (
            await self.http.get("bookingavailability", params, ttl=0 if fresh else WINDOWS_TTL)
            or {}
        )

    def _cut(self, data: dict, branch: int, service: Service, staff: int) -> list[Slot]:
        """Свободные окна дня → начала приёма с шагом в длительность услуги у врача."""
        if not data.get("date"):
            return []
        day = _day_start(str(data["date"]))
        minutes = max(int(data.get("min_duration") or service.duration_minutes * 60) // 60, 5)
        step = timedelta(minutes=minutes)
        slots = []
        for window in data.get("slots") or []:
            start = day + timedelta(seconds=int(window["from"]))
            end = day + timedelta(seconds=int(window["to"]))
            while start + step <= end:
                if start >= self.now + MIN_LEAD:
                    slot_id = (
                        f"md-slot-{branch}-{staff}-{_num(service.id, 'md-s-')}-{start:%Y%m%d%H%M}"
                    )
                    slots.append(
                        Slot(
                            slot_id,
                            CLINIC,
                            _branch(branch),
                            f"md-u-{staff}",
                            service.id,
                            start,
                            minutes,
                            service.price,
                        )
                    )
                start += step
        return slots

    async def service_slots(
        self, ctx: RequestContext, service_id: str, doctor_id: str, start: date, end: date
    ) -> list[Slot]:
        """Окна врача по услуге за период (вызывает ``PatientService.slots``)."""
        await self._ensure()
        check_access(self, ctx, "booking")
        branch = _branch_id(ctx.branch_id)
        service = await self.get_service(service_id)
        staff = _num(doctor_id, "md-u-")
        days = await self.available_dates(ctx, service_id, doctor_id, start, end)
        slots: list[Slot] = []
        for day in days[:3]:  # больше трёх дней за раз не нужно ни экрану, ни альтернативам
            slots += self._cut(
                await self._windows(branch, _num(service_id, "md-s-"), staff, day),
                branch,
                service,
                staff,
            )
        return slots

    async def available_dates(
        self, ctx: RequestContext, service_id: str, doctor_id: str, start: date, end: date
    ) -> list[date]:
        """Дни с окнами — одним запросом: ``available_dates`` приходит в ответе МИС."""
        await self._ensure()
        check_access(self, ctx, "booking")
        data = await self._windows(
            _branch_id(ctx.branch_id), _num(service_id, "md-s-"), _num(doctor_id, "md-u-"), None
        )
        days = sorted(date.fromisoformat(d) for d in data.get("available_dates") or [])
        return [d for d in days if start <= d <= end and d >= self.now.date()]

    async def free_slots(
        self,
        *,
        query: str,
        day_from: date,
        day_to: date,
        time_from: time | None = None,
        time_to: time | None = None,
        clinic_id: str | None = None,
        branch_id: str | None = None,
        doctor_id: str | None = None,
    ) -> list[Slot]:
        demo: list[Slot] = []
        if clinic_id != CLINIC:
            demo = await super().free_slots(
                query=query, day_from=day_from, day_to=day_to, time_from=time_from,
                time_to=time_to, clinic_id=clinic_id, branch_id=branch_id, doctor_id=doctor_id,
            )  # fmt: skip
            if clinic_id is not None:
                return demo
        # Без клиники (поиск Angime, 7.2) — демо-клиники и MD вместе.
        try:
            live = await self._live_free_slots(
                query, day_from, day_to, time_from, time_to, branch_id, doctor_id
            )
        except (UnavailableError, MyDocApiError):
            if clinic_id == CLINIC:
                raise
            log.warning("mydoc: поиск окон MD недоступен, показаны только демо-клиники")
            live = []
        return sorted(demo + live, key=lambda s: s.start)

    async def _live_free_slots(
        self,
        query: str,
        day_from: date,
        day_to: date,
        time_from: time | None,
        time_to: time | None,
        branch_id: str | None,
        doctor_id: str | None,
    ) -> list[Slot]:
        # Альтернативы при занятом слоте и поиск Angime: ближайшие окна, до пяти вариантов.
        await self._ensure()
        words = query.casefold().split()
        branches = [_branch_id(branch_id)] if branch_id else list(self.live_branches)
        found: list[Slot] = []
        for branch in branches:
            for service in await self._branch_services(branch):
                # Как в демо-МИС: подходит услуга, где есть хоть одно слово запроса.
                if words and not any(w in service.name.casefold() for w in words):
                    continue
                staff = await self._staff(branch, _num(service.id, "md-s-"))
                for doctor in staff:
                    if doctor_id and doctor.id != doctor_id:
                        continue
                    data = await self._windows(
                        branch, _num(service.id, "md-s-"), _num(doctor.id, "md-u-"), day_from
                    )
                    for slot in self._cut(data, branch, service, _num(doctor.id, "md-u-")):
                        local = slot.start.time()
                        if day_from <= slot.start.date() <= day_to and (
                            (time_from is None or local >= time_from)
                            and (time_to is None or local <= time_to)
                        ):
                            found.append(slot)
                    if len(found) >= 5:
                        return sorted(found, key=lambda s: s.start)
        return sorted(found, key=lambda s: s.start)

    async def _parse_slot(self, slot_id: str) -> tuple[int, int, int, datetime, Slot]:
        match = SLOT_ID.match(slot_id)
        if not match:
            raise NotFoundError(slot_id)
        branch, staff, service_num = int(match[1]), int(match[2]), int(match[3])
        start = datetime.strptime(f"{match[4]}{match[5]}{match[6]}", "%Y%m%d%H%M").replace(
            tzinfo=ALMATY
        )
        if branch not in self.live_branches:
            raise NotFoundError(slot_id)
        service = await self._branch_service(branch, service_num)
        slot = Slot(slot_id, CLINIC, _branch(branch), f"md-u-{staff}", service.id, start,
                    service.duration_minutes, service.price)  # fmt: skip
        return branch, staff, service_num, start, slot

    async def get_slot(self, slot_id: str) -> Slot | None:
        if not slot_id.startswith("md-slot-"):
            return await super().get_slot(slot_id)
        await self._ensure()
        branch, staff, service_num, start, _ = await self._parse_slot(slot_id)
        # Перед подтверждением — свежие окна МИС, без кэша (CLAUDE.md, правило 4).
        data = await self._windows(branch, service_num, staff, start.date(), fresh=True)
        service = await self._branch_service(branch, service_num)
        return next((s for s in self._cut(data, branch, service, staff) if s.id == slot_id), None)

    async def patient_slot(self, ctx: RequestContext, slot_id: str) -> Slot:
        if not slot_id.startswith("md-slot-"):
            return await super().patient_slot(ctx, slot_id)
        await self._ensure()
        check_access(self, ctx, "booking")
        *_, slot = await self._parse_slot(slot_id)
        if not in_branch(ctx, slot):
            raise AccessDeniedError
        return slot

    async def create_booking(
        self, *, patient_id: str, slot_id: str, idempotency_key: str
    ) -> Booking:
        if not slot_id.startswith("md-slot-"):
            return await super().create_booking(
                patient_id=patient_id, slot_id=slot_id, idempotency_key=idempotency_key
            )
        await self._ensure()
        existing = await self.find_booking(patient_id=patient_id, idempotency_key=idempotency_key)
        if existing is not None:
            if existing.slot.start != (await self._parse_slot(slot_id))[3]:
                raise MyDocValidationError
            return existing
        branch, staff, service_num, start, slot = await self._parse_slot(slot_id)
        if not self._patient_can(patient_id, slot, "booking"):
            raise AccessDeniedError
        self.live_pending[(patient_id, idempotency_key)] = slot
        try:
            data = await self.http.post(
                "appointments",
                {
                    "branch_id": branch,
                    "master_id": staff,
                    "service_ids": str(service_num),
                    "day": start.date().isoformat(),
                    "time_from": f"{start:%H:%M}",
                    "country_id": self.live_country or 1,
                    "source": self.live_source,
                    "cl_id": _num(patient_id, "md-p-"),
                },
            )
        except MyDocApiError as exc:
            self.live_pending.pop((patient_id, idempotency_key), None)
            text = exc.message.casefold()
            if "занято" in text or "недоступно" in text or "окна" in text:
                raise SlotTakenError(slot_id) from exc
            if "доступа" in text or "чёрном" in text or "черном" in text:
                raise AccessDeniedError from exc
            raise
        self.live_pending.pop((patient_id, idempotency_key), None)
        self.http.forget("journal")
        self.http.forget("bookingavailability")
        booking = Booking(f"md-v-{data['id']}", slot, patient_id, "created", idempotency_key)
        self.live_keys[(patient_id, idempotency_key)] = booking
        self._upsert(booking)
        if callback := getattr(self, "on_booking", None):
            callback(slot.branch_id)
        return booking

    async def find_booking(self, *, patient_id: str, idempotency_key: str) -> Booking | None:
        key = (patient_id, idempotency_key)
        if key in self.live_keys:
            return self.live_keys[key]
        pending = self.live_pending.get(key)
        if pending is None:
            return await super().find_booking(
                patient_id=patient_id, idempotency_key=idempotency_key
            )
        # Ответ на POST потерян: ищем запись в журнале МИС по пациенту, врачу и времени.
        for booking in await self._journal_bookings({"patient_id": _num(patient_id, "md-p-")},
                                                    fresh=True):  # fmt: skip
            if (
                booking.status != "cancelled"
                and booking.slot.start == pending.start
                and booking.slot.doctor_id == pending.doctor_id
                and booking.slot.branch_id == pending.branch_id
            ):
                # Слот — тот, что подтверждал пациент: повтор с тем же ключом сверяет slot_id.
                found = replace(booking, slot=pending, idempotency_key=idempotency_key)
                self.live_keys[key] = found
                self.live_pending.pop(key, None)
                if callback := getattr(self, "on_booking", None):
                    callback(found.slot.branch_id)
                return found
        return None

    # ---------- визиты пациента ----------

    def _row_booking(self, row: dict) -> Booking | None:
        branch = int(row.get("branch_id") or 0)
        if branch not in self.live_branches:
            return None
        details = [d for d in row.get("details") or [] if d.get("detail_status", 1) == 1]
        details = details or list(row.get("details") or [])
        service = int(details[0]["service_id"]) if details else 0
        start = _visit_start(row)
        end = int(row.get("timeto") or 0)
        minutes = (end - int(row.get("timefrom") or 0)) // 60 if end else 0
        if minutes <= 0:
            minutes = sum(int(d.get("duration") or 0) for d in details) // 60 or 30
        price = sum(Decimal(str(d.get("cost") or 0)) for d in details)
        status = (
            "cancelled"
            if row.get("rec_status") == 0
            else STATUSES.get(row.get("status"), "created")
        )
        slot = Slot(f"md-visit-{row['id']}", CLINIC, _branch(branch), f"md-u-{row['master_id']}",
                    f"md-s-{service}", start, minutes, price)  # fmt: skip
        return Booking(f"md-v-{row['id']}", slot, f"md-p-{row['patient_id']}", status,
                       f"mydoc-{row['id']}")  # fmt: skip

    def _upsert(self, booking: Booking) -> None:
        for i, current in enumerate(self.bookings):
            if current.id == booking.id:
                # Статус, который врач поставил в приложении (метода в API нет), не затираем,
                # пока МИС не отменила запись.
                local = self.support.events.get(booking.id)
                if local and booking.status != "cancelled":
                    booking = replace(booking, status=current.status)
                self.bookings[i] = booking
                return
        self.bookings.append(booking)

    async def _journal_bookings(self, params: dict, *, fresh: bool = False) -> list[Booking]:
        rows = await self.http.get_all(
            "journal", {**params, "limit": 100}, ttl=0 if fresh else JOURNAL_TTL
        )
        bookings = []
        for row in rows:
            booking = self._row_booking(row)
            if booking is None:
                continue
            self._upsert(booking)
            bookings.append(booking)
        await self._names(bookings)
        return bookings

    async def _names(self, bookings: list[Booking]) -> None:
        """Подписи врачей и услуг для карточек визитов — из справочников МИС, без N запросов."""
        missing_services = {b.slot.service_id for b in bookings} - set(self.live_services)
        for branch in {_branch_id(b.slot.branch_id) for b in bookings} if missing_services else ():
            rows = (
                await self.http.get(
                    "services", {"branch_id": branch, "limit": 200}, ttl=CATALOG_TTL
                )
                or []
            )
            for row in rows:
                if f"md-s-{row['id']}" not in self.live_services:
                    self._remember_service(self._service_from(row, branch))
        for sid in {b.slot.service_id for b in bookings} - set(self.live_services):
            self._remember_service(Service(sid, CLINIC, "Услуга", "", None, 30))
        missing_doctors = {b.slot.doctor_id for b in bookings} - set(self.live_doctors)
        if missing_doctors:
            users = await self.http.get("users", {"limit": 200}, ttl=CATALOG_TTL) or []
            names = {f"md-u-{u['id']}": str(u.get("fullname") or "Врач") for u in users}
            for uid in missing_doctors:
                self._remember_doctor(
                    Doctor(uid, CLINIC, names.get(uid, "Врач"), "",
                           tuple(_branch(b) for b in self.live_branches))
                )  # fmt: skip

    async def planner_check(self, ctx: RequestContext, query: DuplicateCheck) -> DuplicateResult:
        if self.is_live(ctx):
            check_access(self, ctx, "visits")
            await self._journal_bookings({"patient_id": _num(ctx.user_id, "md-p-")}, fresh=True)
        return await super().planner_check(ctx, query)

    async def _sync_patient(self, ctx: RequestContext) -> None:
        await self._ensure()
        await self._journal_bookings({"patient_id": _num(ctx.user_id, "md-p-")})

    async def patient_bookings(self, patient_id: str) -> list[Booking]:
        if patient_id.startswith("md-p-"):
            await self._ensure()
            await self._journal_bookings({"patient_id": _num(patient_id, "md-p-")})
        return await super().patient_bookings(patient_id)

    async def patient_home(self, ctx: RequestContext) -> dict:
        if self.is_live(ctx) and ctx.role == "patient":
            await self._sync_patient(ctx)
        return await super().patient_home(ctx)

    async def patient_visits(self, ctx: RequestContext) -> list[Booking]:
        if self.is_live(ctx) and ctx.role == "patient":
            await self._sync_patient(ctx)
        return await super().patient_visits(ctx)

    async def patient_visit(self, ctx: RequestContext, visit_id: str) -> Booking:
        if self.is_live(ctx) and ctx.role == "patient":
            await self._sync_patient(ctx)
            if visit_id.startswith("md-x-"):
                await self._exam_visits(ctx)
        return await super().patient_visit(ctx, visit_id)

    async def find_visit_operation(
        self, ctx: RequestContext, visit_id: str, slot_id: str | None, idempotency_key: str
    ) -> Booking | None:
        if self.is_live(ctx):
            await self._sync_patient(ctx)
        return await super().find_visit_operation(ctx, visit_id, slot_id, idempotency_key)

    async def cancel_visit(
        self, ctx: RequestContext, visit_id: str, idempotency_key: str
    ) -> Booking:
        if not self.is_live(ctx):
            return await super().cancel_visit(ctx, visit_id, idempotency_key)
        booking = await self.patient_visit(ctx, visit_id)
        options = await self.visit_options(ctx, booking)
        if not options.can_cancel:
            raise AccessDeniedError
        await self.http.delete(
            f"appointments/{_num(visit_id, 'md-v-')}",
            {"branch_id": _branch_id(booking.slot.branch_id),
             "comment": "Отменено пациентом в приложении MyDoc"},
        )  # fmt: skip
        self.http.forget("journal")
        self.http.forget("bookingavailability")
        cancelled = replace(booking, status="cancelled")
        self._upsert(cancelled)
        self.visit_operations[(ctx.user_id, idempotency_key)] = (None, cancelled)
        return cancelled

    async def reschedule_visit(
        self, ctx: RequestContext, visit_id: str, slot_id: str, idempotency_key: str
    ) -> Booking:
        if not self.is_live(ctx):
            return await super().reschedule_visit(ctx, visit_id, slot_id, idempotency_key)
        booking = await self.patient_visit(ctx, visit_id)
        options = await self.visit_options(ctx, booking)
        _, staff, service_num, start, slot = await self._parse_slot(slot_id)
        if (
            not options.can_reschedule
            or slot.branch_id != booking.slot.branch_id
            or slot.service_id != booking.slot.service_id
        ):
            raise AccessDeniedError
        try:
            await self.http.patch(
                f"appointments/{_num(visit_id, 'md-v-')}",
                {"day": start.date().isoformat(), "time_from": f"{start:%H:%M}",
                 "master_id": staff, "service_ids": str(service_num)},
            )  # fmt: skip
        except MyDocApiError as exc:
            text = exc.message.casefold()
            if "занято" in text or "недоступно" in text or "окна" in text:
                raise SlotTakenError(slot_id) from exc
            raise
        self.http.forget("journal")
        self.http.forget("bookingavailability")
        moved = replace(booking, slot=replace(booking.slot, start=start, doctor_id=slot.doctor_id))
        self._upsert(moved)
        self.visit_operations[(ctx.user_id, idempotency_key)] = (slot_id, moved)
        return moved

    # ---------- заключения и документы ----------

    async def _exams(self, patient: int, branch: int | None = None) -> list[dict]:
        params: dict[str, str | int] = {"patient_id": patient, "status": 1}
        if branch is not None:
            params["branch_id"] = branch
        # В документации путь /patient-seeing, в API работает /patientseeing.
        rows = await self.http.get_all("patientseeing", params, ttl=JOURNAL_TTL)
        return [
            r
            for r in rows
            if r.get("status") == 1
            and str(r.get("patient_id")) == str(patient)
            and int(r.get("branch_id") or 0) in self.live_branches
            and (branch is None or str(r.get("branch_id")) == str(branch))
        ]

    def _link_exams(self, rows: list[dict], bookings: list[Booking]) -> list[tuple[dict, str]]:
        """Осмотр не ссылается на запись журнала: связываем по дню, филиалу и врачу.

        Один визит — одно заключение. Сначала визит к тому же врачу, затем любой визит того
        дня в филиале; без пары — отдельный визит ``md-x-<id осмотра>`` («Осмотр»).
        """
        used: set[str] = set()
        linked: dict[int, str] = {}
        candidates = [
            b
            for b in bookings
            if b.status != "cancelled" and b.slot.start <= self.now and b.id.startswith("md-v-")
        ]
        for own_only in (True, False):
            for exam in rows:
                if exam["id"] in linked:
                    continue
                day = _day_start(exam.get("create_date") or 0).date()
                for b in candidates:
                    if (
                        b.id not in used
                        and b.slot.branch_id == _branch(int(exam["branch_id"]))
                        and b.slot.start.date() == day
                        and (not own_only or b.slot.doctor_id == f"md-u-{exam.get('user_id')}")
                    ):
                        linked[exam["id"]] = b.id
                        used.add(b.id)
                        break
        return [(exam, linked.get(exam["id"], f"md-x-{exam['id']}")) for exam in rows]

    async def _exam_doctors(self, rows: list[dict]) -> None:
        missing = {f"md-u-{r.get('user_id')}" for r in rows} - set(self.live_doctors)
        if missing:
            users = await self.http.get("users", {"limit": 200}, ttl=CATALOG_TTL) or []
            names = {f"md-u-{u['id']}": str(u.get("fullname") or "Врач") for u in users}
            for uid in missing:
                self._remember_doctor(
                    Doctor(uid, CLINIC, names.get(uid, "Врач"), "",
                           tuple(_branch(b) for b in self.live_branches))
                )  # fmt: skip

    async def _exam_visits(self, ctx: RequestContext) -> list[tuple[dict, str]]:
        """Осмотры пациента и визиты, к которым они относятся (без записи — отдельный визит)."""
        patient = _num(ctx.user_id, "md-p-")
        if "md-s-0" not in self.live_services:
            # Осмотр без записи в журнале: услуги нет, подпись карточки — «Осмотр».
            self._remember_service(Service("md-s-0", CLINIC, "Осмотр", "", None, 0))
        rows = await self._exams(patient)
        await self._exam_doctors(rows)
        bookings = [b for b in self.bookings if b.patient_id == ctx.user_id]
        result = self._link_exams(rows, bookings)
        for exam, visit_id in result:
            if visit_id.startswith("md-x-") and not any(b.id == visit_id for b in self.bookings):
                start = _day_start(exam.get("create_date") or 0)
                doctor = f"md-u-{exam.get('user_id')}"
                slot = Slot(f"md-exam-{exam['id']}", CLINIC, _branch(int(exam["branch_id"])),
                            doctor, "md-s-0", start, 0, None)  # fmt: skip
                self._upsert(Booking(visit_id, slot, ctx.user_id, "arrived", visit_id))
        await self._names([b for b in self.bookings if b.patient_id == ctx.user_id])
        return result

    def _exam_entry(self, exam: dict, visit_id: str) -> dict:
        conclusion, recommendations = exams.summary(exam)
        if conclusion and len(conclusion) > 600:
            conclusion = conclusion[:597].rstrip() + "…"
        doctor = self.live_doctors.get(f"md-u-{exam.get('user_id')}")
        return {
            "visit_id": visit_id,
            "clinic_id": CLINIC,
            "branch_id": _branch(int(exam["branch_id"])),
            "date": _day_start(exam.get("create_date") or 0).date(),
            "doctor": doctor.name if doctor else "Врач",
            "conclusion": conclusion,
            "recommendations": recommendations,
            "prescriptions": [],
            "document_ids": [f"md-doc-{exam['id']}"],
        }

    def _exam_document(self, exam: dict, visit_id: str | None) -> dict:
        return {
            "id": f"md-doc-{exam['id']}",
            "clinic_id": CLINIC,
            "branch_id": _branch(int(exam["branch_id"])),
            "date": _day_start(exam.get("create_date") or 0).date(),
            "visit_id": visit_id,
            "name": exams.title(exam),
            "kind": "protocol",
            "media_type": "text/plain",
        }

    def _exam_body(self, exam: dict) -> bytes:
        doctor = self.live_doctors.get(f"md-u-{exam.get('user_id')}")
        branch = self.live_branches.get(int(exam["branch_id"]), "")
        day = _day_start(exam.get("create_date") or 0).date().isoformat()
        clinic = f"{self.live_clinic_name}, {branch}".strip(", ")
        return exams.document_text(exam, clinic, doctor.name if doctor else "Врач", day).encode()

    async def patient_history(self, ctx: RequestContext) -> list[dict]:
        if not (self.is_live(ctx) and ctx.role == "patient"):
            return await super().patient_history(ctx)
        await self._sync_patient(ctx)
        pairs = await self._exam_visits(ctx)
        # Протоколы, опубликованные врачом в приложении (локально), и готовые осмотры МИС.
        local = await super().patient_history(ctx)
        entries = local + [self._exam_entry(exam, visit) for exam, visit in pairs]
        return sorted(entries, key=lambda e: e["date"], reverse=True)

    async def patient_lab_values(self, ctx: RequestContext) -> LabValues:
        # API MyDoc отдаёт результат осмотра текстом, без показателей по полям (Q-25):
        # текст не разбираем, динамика для клиники md недоступна.
        if not (self.is_live(ctx) and ctx.role == "patient"):
            return await super().patient_lab_values(ctx)
        return LabValues(available=False)

    async def patient_documents(self, ctx: RequestContext) -> list[dict]:
        if not (self.is_live(ctx) and ctx.role == "patient"):
            return await super().patient_documents(ctx)
        await self._sync_patient(ctx)
        pairs = await self._exam_visits(ctx)
        local = await super().patient_documents(ctx)
        return local + [self._exam_document(exam, visit) for exam, visit in pairs]

    async def download_document(self, ctx: RequestContext, document_id: str) -> bytes:
        if not (self.is_live(ctx) and document_id.startswith("md-doc-")):
            return await super().download_document(ctx, document_id)
        check_access(self, ctx, "documents")
        await self._sync_patient(ctx)
        for exam, _ in await self._exam_visits(ctx):
            if f"md-doc-{exam['id']}" == document_id:
                return self._exam_body(exam)
        raise NotFoundError(document_id)

    async def patient_payments(self, ctx: RequestContext) -> list[dict]:
        if not self.is_live(ctx):
            return await super().patient_payments(ctx)
        check_access(self, ctx, "payments")
        patient = _num(ctx.user_id, "md-p-")
        rows = await self.http.get_all(
            "journalpayments", {"client_id": patient, "status": 1, "is_product": 0}
        )
        grants = self.grants[ctx.user_id]["patient"]
        result = {}
        for row in rows:
            branch = _branch(row.get("branch_id"))
            kind = row.get("operation_type")
            if (
                row.get("client_id") != patient
                or row.get("status") != 1
                or row.get("is_product", 0)
                or "payments" not in grants.get(branch, ())
                or kind not in ("income", "refund")
                or not row.get("record_id")
                or not row.get("id")
                or row.get("money") is None
            ):
                continue
            result[row["id"]] = dict(
                id=f"md-payment-{row['id']}",
                visit_id=f"md-v-{row['record_id']}",
                clinic_id=CLINIC,
                branch_id=branch,
                date=_day_start(row["date"]).date(),
                amount=str(row["money"]),
                prepaid="0",
                status="paid" if kind == "income" else "refunded",
                checkout_url=None,
                document_ids=[],
            )
        return sorted(result.values(), key=lambda r: r["date"], reverse=True)

    async def create_payment(
        self, ctx: RequestContext, visit_id: str, idempotency_key: str
    ) -> dict:
        if self.is_live(ctx):
            raise AccessDeniedError
        return await super().create_payment(ctx, visit_id, idempotency_key)

    async def payment_status(self, ctx: RequestContext, idempotency_key: str) -> dict:
        if self.is_live(ctx):
            raise AccessDeniedError
        return await super().payment_status(ctx, idempotency_key)

    async def patient_profile(self, ctx: RequestContext) -> Profile:
        if not self.is_live(ctx):
            return await super().patient_profile(ctx)
        await self._ensure()
        row = await self._patient_identity(ctx.user_id)
        born = None
        if dob := str(row.get("dob") or ""):
            try:
                born = (
                    datetime.strptime(dob, "%d.%m.%Y").date()
                    if "." in dob
                    else date.fromisoformat(dob[:10])
                )
            except ValueError:
                born = None
        iin = str(row.get("iin") or "")
        phone = _digits(str(row.get("phone") or ""))
        return Profile(
            full_name=str(row.get("fio") or ""),
            birth_date=born,
            iin=f"••••••••{iin[-4:]}" if len(iin) >= 4 else None,
            phone=f"+{phone}" if phone else "",
            email=None,
            address=row.get("address") or None,
            language="ru",
            version=1,
            updated_at=None,
            editable=[],  # метода изменения карты в API нет
        )

    # ---------- кабинет врача ----------

    async def _sync_doctor(self, ctx: RequestContext, params: dict) -> list[Booking]:
        await self._ensure()
        bookings = await self._journal_bookings({**params, "branch_id": _branch_id(ctx.branch_id)})
        missing = {b.patient_id for b in bookings} - set(self.live_names)
        for patient_id in missing:
            rows = (
                await self.http.get("patients", {"id": _num(patient_id, "md-p-")}, ttl=STAFF_TTL)
                or []
            )
            self.live_names[patient_id] = (
                str(rows[0].get("fio") or "Пациент") if rows else "Пациент"
            )
        # Кабинет врача демо-МИС подписывает визиты именами из этого словаря.
        demo_doctor.PATIENT_NAMES.update(self.live_names)
        return bookings

    async def _sync_visit(self, ctx: RequestContext, visit_id: str) -> None:
        if self.is_live(ctx) and ctx.role == "doctor" and visit_id.startswith("md-v-"):
            if not any(b.id == visit_id for b in self.bookings):
                await self._sync_doctor(ctx, {"id": _num(visit_id, "md-v-")})

    async def doctor_schedule(self, ctx: RequestContext, day: date) -> list[dict]:
        if self.is_live(ctx) and ctx.role == "doctor":
            await self._sync_doctor(
                ctx, {"master_id": _num(ctx.user_id, "md-u-"), "day": day.isoformat()}
            )
        return await super().doctor_schedule(ctx, day)

    async def patient_chart(self, ctx: RequestContext, patient_id: str) -> dict:
        if not (self.is_live(ctx) and ctx.role == "doctor"):
            return await super().patient_chart(ctx, patient_id)
        await self._sync_doctor(ctx, {"patient_id": _num(patient_id, "md-p-")})
        chart = await super().patient_chart(ctx, patient_id)
        bookings = [b for b in self.bookings if b.patient_id == patient_id]
        rows = await self._exams(_num(patient_id, "md-p-"), _branch_id(ctx.branch_id))
        await self._exam_doctors(rows)
        for exam, visit_id in self._link_exams(rows, bookings):
            visit = visit_id if not visit_id.startswith("md-x-") else None
            chart["history"].append({**self._exam_entry(exam, visit_id), "visit_id": visit_id})
            chart["documents"].append(self._exam_document(exam, visit))
        chart["history"].sort(key=lambda e: e["date"], reverse=True)
        return chart

    async def download_chart_document(
        self, ctx: RequestContext, patient_id: str, document_id: str
    ) -> tuple[dict, bytes]:
        if not (self.is_live(ctx) and document_id.startswith("md-doc-")):
            return await super().download_chart_document(ctx, patient_id, document_id)
        chart = await self.patient_chart(ctx, patient_id)  # проверка прав на карту
        doc = next((d for d in chart["documents"] if d["id"] == document_id), None)
        if doc is None:
            raise NotFoundError(document_id)
        for exam in await self._exams(_num(patient_id, "md-p-"), _branch_id(ctx.branch_id)):
            if f"md-doc-{exam['id']}" == document_id:
                return doc, self._exam_body(exam)
        raise NotFoundError(document_id)

    async def set_visit_status(
        self, ctx: RequestContext, visit_id: str, status: str, idempotency_key: str
    ) -> dict:
        await self._sync_visit(ctx, visit_id)
        return await super().set_visit_status(ctx, visit_id, status, idempotency_key)

    async def find_visit_status_operation(
        self, ctx: RequestContext, visit_id: str, status: str, idempotency_key: str
    ) -> dict | None:
        await self._sync_visit(ctx, visit_id)
        return await super().find_visit_status_operation(ctx, visit_id, status, idempotency_key)

    async def get_protocol(self, ctx: RequestContext, visit_id: str) -> dict:
        await self._sync_visit(ctx, visit_id)
        return await super().get_protocol(ctx, visit_id)

    async def save_protocol(
        self,
        ctx: RequestContext,
        visit_id: str,
        template_id: str,
        fields: dict[str, str],
        idempotency_key: str,
    ) -> dict:
        await self._sync_visit(ctx, visit_id)
        return await super().save_protocol(ctx, visit_id, template_id, fields, idempotency_key)

    async def publish_protocol(
        self, ctx: RequestContext, visit_id: str, idempotency_key: str
    ) -> dict:
        await self._sync_visit(ctx, visit_id)
        return await super().publish_protocol(ctx, visit_id, idempotency_key)

    async def find_protocol_operation(
        self, ctx: RequestContext, visit_id: str, action: str, idempotency_key: str
    ) -> dict | None:
        await self._sync_visit(ctx, visit_id)
        return await super().find_protocol_operation(ctx, visit_id, action, idempotency_key)

    async def sign_protocol(
        self, ctx: RequestContext, visit_id: str, images: SignatureImages, idempotency_key: str
    ) -> dict:
        await self._sync_visit(ctx, visit_id)
        return await super().sign_protocol(ctx, visit_id, images, idempotency_key)

    # Запись приёма (6.1): данные в памяти шлюза, как протокол; визит врача перечитываем.
    async def voice_consent(
        self,
        ctx: RequestContext,
        visit_id: str,
        cmd: v.Consent | None = None,
        key: str | None = None,
    ) -> v.ConsentState:
        await self._sync_visit(ctx, visit_id)
        return await super().voice_consent(ctx, visit_id, cmd, key)

    async def voice_upload(
        self,
        ctx: RequestContext,
        target: str,
        is_case: bool,
        media_type: str,
        data: bytes,
        key: str,
    ) -> v.AudioReceipt:
        if not is_case:
            await self._sync_visit(ctx, target)
        return await super().voice_upload(ctx, target, is_case, media_type, data, key)

    async def voice_download(
        self, ctx: RequestContext, target: str, is_case: bool, audio_id: str
    ) -> tuple[str, bytes]:
        if not is_case:
            await self._sync_visit(ctx, target)
        return await super().voice_download(ctx, target, is_case, audio_id)

    async def voice_draft(self, ctx: RequestContext, visit_id: str) -> v.Draft:
        await self._sync_visit(ctx, visit_id)
        return await super().voice_draft(ctx, visit_id)

    async def save_voice_draft(
        self,
        ctx: RequestContext,
        visit_id: str,
        version: int,
        key: str,
        digest: str,
        draft: v.Draft | None,
    ) -> v.Draft | None:
        await self._sync_visit(ctx, visit_id)
        return await super().save_voice_draft(ctx, visit_id, version, key, digest, draft)

    async def review_voice_draft(
        self, ctx: RequestContext, visit_id: str, cmd: v.ReviewDraft, key: str
    ) -> v.Draft:
        await self._sync_visit(ctx, visit_id)
        return await super().review_voice_draft(ctx, visit_id, cmd, key)

    # Анкета (6.4): API MyDoc анкет не хранит (Q-13) — в памяти шлюза, визит перечитываем.
    async def intake(self, ctx: RequestContext, visit_id: str) -> it.Intake:
        await self._sync_visit(ctx, visit_id)
        return await super().intake(ctx, visit_id)

    async def intake_operation(
        self, ctx: RequestContext, visit_id: str, data: it.IntakeInput, key: str, digest: str
    ) -> it.Intake | None:
        await self._sync_visit(ctx, visit_id)
        return await super().intake_operation(ctx, visit_id, data, key, digest)

    async def save_intake(
        self,
        ctx: RequestContext,
        visit_id: str,
        data: it.IntakeInput,
        key: str,
        digest: str,
        summary: it.IntakeSummary,
    ) -> it.Intake:
        await self._sync_visit(ctx, visit_id)
        return await super().save_intake(ctx, visit_id, data, key, digest, summary)


__all__ = ["CLINIC", "InvalidCredentialsError", "LiveAccount", "LiveMyDocClient"]
