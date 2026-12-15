"""Клиент настоящего API MyDoc (клиника «MD») на поддельном сервере MyDoc, без сети.

Сервер отвечает в формате API v1.1: ``{"IsSuccess", "Error", "Data", "Pagination"}``.
Проверяем путь «филиал → услуга → врач → окно → запись», идемпотентность, отмену, перенос,
заключения только со ``status = 1`` и раздельность с демо-клиниками.
"""

import json
from datetime import datetime, timedelta
from itertools import pairwise
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient
from starlette.datastructures import State

from app.domain.lab_trends import LabValues
from app.integrations.mydoc.fake.store import ALMATY
from app.integrations.mydoc.live import LiveAccount, LiveMyDocClient, MyDocHttp, seeing
from app.integrations.mydoc.models import RequestContext
from app.main import app
from app.services.auth import Sessions

PATIENT = {"phone": "+77000000099", "password": "live-demo"}
DOCTOR = {"phone": "+77000000098", "password": "doctor-demo"}
MD = {"X-Role": "patient", "X-Clinic-Id": "md", "X-Branch-Id": "md-2"}
DAY = (datetime.now(ALMATY) + timedelta(days=2)).date()
DAY_TS = int(datetime.combine(DAY, datetime.min.time(), ALMATY).timestamp())


def php(value) -> str:
    """PHP serialize для тестов: длина строки — в байтах UTF-8."""
    if isinstance(value, str):
        return f's:{len(value.encode())}:"{value}";'
    if isinstance(value, int):
        return f"i:{value};"
    items = "".join(php(i) + php(v) for i, v in enumerate(value))
    return f"a:{len(value)}:{{{items}}}"


EXAM = php([
    ["Жалобы", "textarea", "", "1", "1", "<p>нет</p>"],
    ["Пусто", "textarea", "", "2", "1", ""],
])  # fmt: skip


def ok(data, pagination=None):
    return {"IsSuccess": True, "Error": None, "Data": data, "Pagination": pagination}


def fail(message):
    return {"IsSuccess": False, "Error": message, "Data": None, "Pagination": None}


class FakeMyDocServer:
    """Минимальный MyDoc: два филиала, одна услуга с окнами, журнал записей пациента."""

    def __init__(self) -> None:
        self.requests: list[tuple[str, str, dict]] = []
        self.journal: list[dict] = []
        self.taken: set[str] = set()
        self.lose_next_post = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "token-123"  # без префикса Bearer
        url = urlparse(str(request.url))
        path = url.path.removeprefix("/api/")
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        body = json.loads(request.content) if request.content else {}
        self.requests.append((request.method, path, body or query))
        return httpx.Response(200, json=self.route(request.method, path, query, body))

    def route(self, method: str, path: str, q: dict, body: dict):
        if path == "branches":
            return ok([
                {"id": 2, "name": "MD", "short_name": "Первый филиал"},
                {"id": 19, "name": "MD - 2", "short_name": "Второй Филиал"},
            ])  # fmt: skip
        if path == "countries":
            return ok([{"id": 1, "code": "KZ", "prefix": "7"}])
        if path == "patientsources":
            return ok([{"id": 53, "name": "Instagramm"}, {"id": 54, "name": "Интернет"}])
        if path == "patients":
            return ok([{"id": 777, "phone": "77000000099", "online_access": 1, "fio": "Тест Т",
                        "iin": "000101500123", "dob": "01.01.2000"}])  # fmt: skip
        if path == "users":
            # Как настоящий MyDoc: филиал у /users — `branche_id`, лишние параметры → ошибка.
            allowed = {"id", "branche_id", "username", "fullname", "page", "limit"}
            if unknown := set(q) - allowed:
                return fail(f"Неизвестные параметры запроса: {', '.join(sorted(unknown))}")
            return ok([{"id": 435, "fullname": "Врач Тестовый"}, {"id": 366, "fullname": "Админ"}])
        if path == "bookingservices":
            if q["branch_id"] == "19":
                return ok({"categories": [], "services": [
                    {"id": 11, "cat_id": 1, "name": "УЗИ почек (MD-2)", "cost": 10000,
                     "duration": 900, "status": 1}]})  # fmt: skip
            return ok({"categories": [{"id": 5, "name": "УЗИ"}], "services": [
                {"id": 9369, "cat_id": 5, "name": "УЗИ почек", "cost": 8000, "minCost": 8000,
                 "duration": 1200, "status": 1}]})  # fmt: skip
        if path == "bookingstaff":
            return ok([{"id": 435, "fullname": "Врач Тестовый", "position": "Врач УЗД"}])
        if path == "bookingavailability":
            # 10:00–11:00, по 20 минут; занятые начала убираем.
            starts = [36000, 37200, 38400]
            free = [s for s in starts if f"{DAY}-{s}" not in self.taken]
            return ok({
                "date": DAY.isoformat(), "min_duration": 1200, "master_id": 435,
                "slots": [{"from": s, "to": s + 1200} for s in free],
                "available_dates": [DAY.isoformat()],
            })  # fmt: skip
        if path == "appointments" and method == "POST":
            start = int(body["time_from"][:2]) * 3600 + int(body["time_from"][3:]) * 60
            key = f"{body['day']}-{start}"
            if key in self.taken:
                return fail("Выбранное время уже занято. Выберите другое.")
            self.taken.add(key)
            row = {"id": 5000 + len(self.journal), "patient_id": body["cl_id"],
                   "day": DAY_TS, "timefrom": start, "timeto": start + 1200,
                   "master_id": body["master_id"], "status": 1, "rec_status": 1,
                   "branch_id": body["branch_id"],
                   "details": [{"service_id": int(body["service_ids"]), "cost": 8000,
                                "duration": 1200, "detail_status": 1}]}  # fmt: skip
            self.journal.append(row)
            if self.lose_next_post:
                self.lose_next_post = False
                raise httpx.ReadTimeout("ответ потерян")
            return ok({"id": row["id"], "patient_id": body["cl_id"]})
        if path.startswith("appointments/") and method == "DELETE":
            row = next(r for r in self.journal if r["id"] == int(path.split("/")[1]))
            row["rec_status"] = 0
            return ok({"id": row["id"], "status": 0})
        if path.startswith("appointments/") and method == "PATCH":
            row = next(r for r in self.journal if r["id"] == int(path.split("/")[1]))
            start = int(body["time_from"][:2]) * 3600 + int(body["time_from"][3:]) * 60
            row.update(timefrom=start, timeto=start + 1200)
            return ok({"id": row["id"]})
        if path == "journal":
            rows = [r for r in self.journal if str(r["patient_id"]) == q.get("patient_id",
                    str(r["patient_id"]))]  # fmt: skip
            return ok(rows, {"HasMore": False, "NextCursor": None})
        if path == "patientseeing":
            yesterday = DAY_TS - 3 * 86400
            return ok([
                {"id": 1, "patient_id": 777, "user_id": 435, "status": 1, "branch_id": 2,
                 "create_date": yesterday, "details": [
                     {"group_num": 1, "group_name": "Приём врача", "data": EXAM}]},
                {"id": 2, "patient_id": 777, "user_id": 435, "status": 0, "branch_id": 2,
                 "create_date": yesterday, "details": []},
            ], {"HasMore": False})  # fmt: skip
        if path == "services":
            return ok([{"id": 9369, "branch_id": 2, "name": "УЗИ почек", "cost": "8000",
                        "duration": 20}])  # fmt: skip
        return {"IsSuccess": False, "Error": f"Ресурс [/api/{path}] не найден.", "Data": None}


@pytest.fixture
def server():
    return FakeMyDocServer()


@pytest.fixture
def mis(server, monkeypatch):
    http = MyDocHttp("https://mydoc.test/api/", "token-123", min_interval=0,
                     transport=httpx.MockTransport(server))  # fmt: skip
    client = LiveMyDocClient.connect(
        http,
        accounts=[
            LiveAccount("patient", PATIENT["phone"], PATIENT["password"]),
            LiveAccount("doctor", DOCTOR["phone"], DOCTOR["password"], 435, (2,)),
        ],
    )
    monkeypatch.setattr(app, "state", State({"mydoc": client, "sessions": Sessions()}))
    return client


def login(client: TestClient, role: str, account: dict) -> None:
    tokens = client.post(f"auth/{role}/login", json=account).json()["tokens"]
    client.headers["Authorization"] = f"Bearer {tokens['access_token']}"


@pytest.fixture
def api(mis):
    with TestClient(app, base_url="http://testserver/api/v1/") as client:
        login(client, "patient", PATIENT)
        client.headers.update(MD)
        yield client


def first_slot(api) -> dict:
    (service,) = api.get("patient/services").json()
    (doctor,) = api.get("patient/doctors", params={"service_id": service["id"]}).json()
    dates = api.get(
        "patient/dates",
        params={"service_id": service["id"], "doctor_id": doctor["id"],
                "date_from": DAY.isoformat(), "date_to": (DAY + timedelta(days=30)).isoformat()},
    ).json()  # fmt: skip
    assert dates == [DAY.isoformat()]
    slots = api.get(
        "patient/slots",
        params={"service_id": service["id"], "doctor_id": doctor["id"], "date": DAY.isoformat()},
    ).json()
    assert [s["start"][11:16] for s in slots] == ["10:00", "10:20", "10:40"]
    return slots[0]


def test_login_gives_md_clinic_with_branches_from_mydoc(api, server):
    role = api.get("context").json()["roles"][0]
    (clinic,) = role["clinics"]
    assert clinic["id"] == "md"
    assert [b["name"] for b in clinic["branches"]] == ["Первый филиал", "Второй Филиал"]
    # Пациента нашли по телефону, ID в МИС — 777.
    assert ("GET", "patients", {"phone": "77000000099"}) in server.requests


def test_branches_have_their_own_services(api):
    assert [s["name"] for s in api.get("patient/services").json()] == ["УЗИ почек"]
    other = api.get("patient/services", headers={"X-Branch-Id": "md-19"}).json()
    assert [s["name"] for s in other] == ["УЗИ почек (MD-2)"]


def test_booking_goes_to_mydoc_once_per_key(api, server):
    slot = first_slot(api)
    key = {"Idempotency-Key": "live-1"}
    booked = api.post("patient/bookings/confirm", json={"slot_id": slot["id"]}, headers=key)
    assert booked.status_code == 200, booked.text
    assert booked.json()["doctor"] == "Врач Тестовый"
    again = api.post("patient/bookings/confirm", json={"slot_id": slot["id"]}, headers=key)
    assert again.json()["id"] == booked.json()["id"]
    posts = [r for r in server.requests if r[:2] == ("POST", "appointments")]
    assert len(posts) == 1
    body = posts[0][2]
    # Источник взят из /patientsources по названию, а не захардкожен.
    assert body["source"] == 54 and body["cl_id"] == 777 and body["country_id"] == 1
    assert body["time_from"] == "10:00" and body["service_ids"] == "9369"
    visits = api.get("patient/visits", params={"status": "upcoming"}).json()
    assert [v["id"] for v in visits] == [booked.json()["id"]]


def test_taken_slot_returns_alternatives(api, server):
    slot = first_slot(api)
    server.taken.add(f"{DAY}-36000")
    response = api.post(
        "patient/bookings/confirm", json={"slot_id": slot["id"]},
        headers={"Idempotency-Key": "live-2"},
    )  # fmt: skip
    assert response.status_code == 409
    starts = [s["start"][11:16] for s in response.json()["error"]["alternatives"]]
    assert starts == ["10:20", "10:40"]


def test_lost_response_is_found_in_journal(api, server):
    slot = first_slot(api)
    server.lose_next_post = True
    key = {"Idempotency-Key": "live-3"}
    lost = api.post("patient/bookings/confirm", json={"slot_id": slot["id"]}, headers=key)
    assert lost.status_code == 200, lost.text  # шлюз спросил журнал МИС и нашёл запись
    assert api.get("patient/bookings/status", headers=key).json()["id"] == lost.json()["id"]
    assert len([r for r in server.requests if r[:2] == ("POST", "appointments")]) == 1


def test_cancel_and_reschedule_call_mydoc(api, server):
    slot = first_slot(api)
    visit = api.post(
        "patient/bookings/confirm", json={"slot_id": slot["id"]},
        headers={"Idempotency-Key": "live-4"},
    ).json()  # fmt: skip
    new_slot = slot["id"][:-4] + "1040"
    moved = api.post(
        f"patient/visits/{visit['id']}/reschedule", json={"slot_id": new_slot},
        headers={"Idempotency-Key": "live-5"},
    )  # fmt: skip
    assert moved.status_code == 200, moved.text
    assert moved.json()["slot"]["start"][11:16] == "10:40"
    patch = next(r for r in server.requests if r[0] == "PATCH")
    assert patch[2]["time_from"] == "10:40"
    cancelled = api.post(f"patient/visits/{visit['id']}/cancel",
                         headers={"Idempotency-Key": "live-6"})  # fmt: skip
    assert cancelled.json()["status"] == "cancelled"
    assert any(r[0] == "DELETE" for r in server.requests)


def test_history_shows_only_ready_exams_with_document(api):
    history = api.get("patient/history").json()
    assert len(history) == 1  # осмотр со status=0 скрыт
    (entry,) = history
    assert entry["conclusion"] == "Приём врача. Жалобы: нет"
    assert entry["doctor"] == "Врач Тестовый"
    (doc_id,) = entry["document_ids"]
    text = api.get(f"patient/documents/{doc_id}/download").text
    assert "Жалобы: нет" in text and "Пусто" not in text  # пустые пункты не выдумываем


def test_md_patient_has_no_access_to_demo_clinic(api):
    response = api.get(
        "patient/services", headers={"X-Clinic-Id": "arai", "X-Branch-Id": "arai-center"}
    )
    assert response.status_code == 403


def test_doctor_schedule_from_journal_and_local_protocol(mis, server):
    with TestClient(app, base_url="http://testserver/api/v1/") as client:
        login(client, "patient", PATIENT)
        client.headers.update(MD)
        visit = client.post(
            "patient/bookings/confirm", json={"slot_id": first_slot(client)["id"]},
            headers={"Idempotency-Key": "live-7"},
        ).json()  # fmt: skip
        login(client, "doctor", DOCTOR)
        client.headers.update({**MD, "X-Role": "doctor"})
        rows = client.get("doctor/schedule", params={"date": DAY.isoformat()}).json()
        assert [(r["visit_id"], r["patient_name"]) for r in rows] == [(visit["id"], "Тест Т")]
        other = client.get("doctor/schedule", params={"date": DAY.isoformat()},
                           headers={"X-Branch-Id": "md-19"})  # fmt: skip
        assert other.status_code == 403  # врачу дан только филиал 2


def test_rate_limit_spaces_requests():
    calls: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        import time

        calls.append(time.monotonic())
        return httpx.Response(200, json=ok([]))

    async def run():
        http = MyDocHttp("https://mydoc.test/api/", "t", min_interval=0.05,
                         transport=httpx.MockTransport(handler))  # fmt: skip
        for _ in range(3):
            await http.get("branches")
        await http.get("branches", ttl=60)
        await http.get("branches", ttl=60)  # из кэша
        await http.aclose()

    import asyncio

    asyncio.run(run())
    assert len(calls) == 4
    assert all(b - a >= 0.045 for a, b in pairwise(calls))


def test_php_unserialize_counts_utf8_bytes():
    assert seeing.unserialize('a:1:{i:0;s:4:"да";}') == {0: "да"}
    assert seeing.group_lines(EXAM) == ["Жалобы: нет"]


def chat_steps(query: str, clinic_id: str | None):
    """Сценарий модели для 7.2: поиск, затем подготовка первого найденного окна MD."""
    from app.ai.providers.fake import Call, Say, last_tool_output

    def prepare_first_md(items):
        slots = [s for s in last_tool_output(items)["data"]["slots"] if s["clinic_id"] == "md"]
        assert slots, "живой MyDoc не дал окон агенту"
        return Call("prepare_booking", {"slot_id": slots[0]["slot_id"]})

    search = {"query": query, "date_from": DAY.isoformat(), "date_to": DAY.isoformat(),
              "time_from": None, "time_to": "13:00", "clinic_id": clinic_id}  # fmt: skip
    return [Call("find_free_slots", search), prepare_first_md, Say("Выберите время.")]


@pytest.mark.parametrize(
    ("query", "clinic_id"), [("УЗИ почек", "md"), ("узи", "md"), ("узи", None)]
)
def test_chat_agent_finds_and_prepares_md_slot(api, server, monkeypatch, query, clinic_id):
    from app.ai.providers.fake import ScriptedProvider
    from app.api.routes.ai import chat_provider

    provider = ScriptedProvider(chat_steps(query, clinic_id))
    monkeypatch.setitem(app.dependency_overrides, chat_provider, lambda: provider)
    result = api.post("chat", json={"language": "ru", "messages": [
        {"sender_type": "patient", "text": "Нужно УЗИ почек до обеда"}]})  # fmt: skip
    assert result.status_code == 200, result.text
    (offer,) = result.json()["offers"]
    assert (offer["clinic_id"], offer["branch_id"]) == ("md", "md-2")
    assert (offer["doctor"], offer["time"], offer["price"]) == ("Врач Тестовый", "10:00", "8000")
    assert not [r for r in server.requests if r[0] == "POST"]  # чат ничего не записывает


def test_slot_price_comes_from_its_own_branch(api, server, monkeypatch):
    """Одна услуга в двух филиалах с разной ценой: кнопка показывает цену своего филиала."""
    route = server.route

    def two_prices(method, path, q, body):
        if path == "bookingservices" and q["branch_id"] == "19":
            return ok({"categories": [], "services": [
                {"id": 9369, "cat_id": 1, "name": "УЗИ почек", "cost": 10000,
                 "duration": 1200, "status": 1}]})  # fmt: skip
        return route(method, path, q, body)

    monkeypatch.setattr(server, "route", two_prices)
    slot = first_slot(api)  # филиал md-2, 8 000 ₸
    assert api.get(f"patient/slots/{slot['id']}").json()["slot"]["price"] == "8000"
    api.get("patient/services", headers={"X-Branch-Id": "md-19"})  # кэш услуги из md-19
    assert api.get(f"patient/slots/{slot['id']}").json()["slot"]["price"] == "8000"


async def test_md_outage_keeps_demo_slots_in_search_without_clinic(mis, monkeypatch):
    from datetime import date

    from app.integrations.mydoc.client import UnavailableError

    async def down(*args, **kwargs):
        raise UnavailableError

    monkeypatch.setattr(mis, "_live_free_slots", down)
    slots = await mis.free_slots(
        query="терапевт", day_from=date(2026, 12, 16), day_to=date(2026, 12, 16)
    )
    assert {s.clinic_id for s in slots} == {"arai", "samal"}
    with pytest.raises(UnavailableError):  # явный запрос в MD — честная ошибка
        await mis.free_slots(
            query="узи", day_from=date(2026, 12, 16), day_to=date(2026, 12, 16), clinic_id="md"
        )


def test_voice_draft_on_md_visit_stays_in_gateway(mis, server):
    """6.1 для клиники md: голос и черновик — в памяти шлюза, как протокол (O-4), без 503."""
    wav = b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 28
    with TestClient(app, base_url="http://testserver/api/v1/") as client:
        login(client, "patient", PATIENT)
        client.headers.update(MD)
        visit = client.post(
            "patient/bookings/confirm", json={"slot_id": first_slot(client)["id"]},
            headers={"Idempotency-Key": "live-voice"},
        ).json()["id"]  # fmt: skip
        consent = {"recording": True, "store_audio": True, "transcript": True, "external": False}
        given = client.post(f"patient/visits/{visit}/voice/consent", json=consent,
                            headers={"Idempotency-Key": "c-1"})  # fmt: skip
        assert given.status_code == 200, given.text
        # Шлюз перезапущен: визита нет в памяти, врач первым открывает запись приёма.
        mis.bookings[:] = [b for b in mis.bookings if b.id != visit]
        login(client, "doctor", DOCTOR)
        client.headers.update({**MD, "X-Role": "doctor"})
        state = client.get(f"doctor/visits/{visit}/voice/consent")
        assert state.status_code == 200 and state.json()["recording"] is True
        audio = client.post(f"doctor/visits/{visit}/voice", content=wav,
                            headers={"Idempotency-Key": "a-1"})  # fmt: skip
        assert audio.status_code == 200, audio.text
        segments = [{"start": 1, "end": 4, "text": "Жалобы: кашель"}]
        draft = client.post(f"doctor/visits/{visit}/voice/draft", json={"segments": segments},
                            headers={"Idempotency-Key": "d-1"})  # fmt: skip
        assert draft.status_code == 200, draft.text
        (complaints,) = [f for f in draft.json()["fields"] if f["id"] == "complaints"]
        assert complaints["value"] == "кашель"


async def test_md_has_no_lab_values_until_mydoc_gives_them(api, mis):
    # У пациентов MD нет функции analyses — маршрут закрыт правами.
    assert api.get("patient/analyses/series").status_code == 403
    # Q-25: API MyDoc отдаёт осмотр текстом — показатели не разбираем и не выдумываем.
    ctx = RequestContext("md-1", "patient", "md", "md-2", ("analyses",))
    assert await mis.patient_lab_values(ctx) == LabValues(available=False)


@pytest.mark.parametrize("online", [[1, 1], [0]])
def test_ambiguous_or_closed_card_rejected(server, mis, online, monkeypatch):
    original = server.route

    def route(method, path, q, body):
        if path == "patients":
            return ok(
                [
                    dict(id=777 + i, phone="77000000099", online_access=v)
                    for i, v in enumerate(online)
                ]
            )
        return original(method, path, q, body)

    monkeypatch.setattr(server, "route", route)
    with TestClient(app, base_url="http://testserver/api/v1/") as client:
        assert client.post("auth/patient/login", json=PATIENT).status_code == 401


def test_live_rights_revoked_between_requests(api, server, monkeypatch):
    original = server.route

    def route(method, path, q, body):
        if path == "patients":
            return ok([dict(id=777, online_access=0)])
        return original(method, path, q, body)

    monkeypatch.setattr(server, "route", route)
    assert api.get("patient/visits").status_code == 403


def test_read_only_finance(api, server, monkeypatch):
    original = server.route

    def route(method, path, q, body):
        if path == "journalpayments":
            assert method == "GET" and q["client_id"] == "777"
            row = dict(
                id=9,
                record_id=55,
                client_id=777,
                branch_id=2,
                date=DAY_TS,
                operation_type="income",
                status=1,
                money="123.45",
            )
            return ok(
                [
                    row,
                    dict(row, id=10, client_id=1),
                    dict(row, id=11, branch_id=3),
                    dict(row, id=12, status=0),
                    dict(row, id=13, operation_type="refund"),
                ]
            )
        return original(method, path, q, body)

    monkeypatch.setattr(server, "route", route)
    result = api.get("patient/payments")
    assert result.status_code == 200
    assert sorted((r["amount"], r["status"]) for r in result.json()) == [
        ("123.45", "paid"),
        ("123.45", "refunded"),
    ]
    assert (
        api.post(
            "patient/payments", json={"visit_id": "md-v-55"}, headers={"Idempotency-Key": "pay"}
        ).status_code
        == 403
    )
    assert all(method == "GET" for method, _, _ in server.requests)


async def test_angime_service_search_reads_md_services_from_api(mis):
    # Поиск Angime без клиники: услуги MD приходят из bookingservices, демо-клиники остаются.
    found = await mis.search_services(None, "узи")
    assert {s.name for s in found if s.clinic_id == "md"} == {"УЗИ почек", "УЗИ почек (MD-2)"}
    assert all(s.clinic_id == "md" for s in await mis.search_services("md", "почек"))


class StubWhatsApp:
    def __init__(self) -> None:
        self.green = True
        self.sent: list[tuple[str, str]] = []

    async def whatsapp(self, phone: str, text: str) -> None:
        self.sent.append((phone, text))


DANA_IIN = "900515400004"  # вымышленный, дата 15.05.1990, женский пол


def mis_patients(server, monkeypatch, cards: list[dict]):
    route = server.route

    def patched(method, path, q, body):
        if path == "patients" and method == "GET":
            return ok([
                c for c in cards
                if q.get("iin") == c["iin"] or q.get("phone") == c["phone"] or q.get("id")
            ])  # fmt: skip
        if path == "patients" and method == "POST":
            card = {"id": 900 + len(cards), "phone": body["cl_phone"], "fio": body["cl_name"]}
            cards.append(card | {"iin": body["cl_iin"], "dob": "1990-05-15", "online_access": 1})
            return ok({"id": cards[-1]["id"]})
        return route(method, path, q, body)

    monkeypatch.setattr(server, "route", patched)


async def test_first_login_creates_card_in_mydoc_and_sends_password(mis, server, monkeypatch):
    from app.domain.identity import FirstLogin

    cards: list[dict] = []
    mis_patients(server, monkeypatch, cards)
    mis.green = StubWhatsApp()
    cmd = FirstLogin(iin=DANA_IIN, phone="+77000000055", full_name="Дана Омарова")
    result = await mis.first_login(cmd, "k-1")
    assert result.status == "sent"
    created = [b for m, p, b in server.requests if m == "POST" and p == "patients"]
    assert len(created) == 1
    assert created[0]["cl_sex"] == "0" and created[0]["cl_dob"] == "15.05.1990"
    assert created[0]["cl_phone"] == "77000000055"
    # Повтор с тем же ключом — тот же ответ, второй карты и второго пароля нет.
    assert await mis.first_login(cmd, "k-1") == result
    assert len([1 for m, p, _ in server.requests if m == "POST" and p == "patients"]) == 1
    ((phone, text),) = mis.green.sent
    user, password = mis.accounts["+77000000055"]
    assert phone == "+77000000055" and password in text and user == "md-p-900"
    assert set(mis.grants[user]["patient"]) == {"md-2", "md-19"}


async def test_first_login_patient_can_sign_in_to_md(mis, server, monkeypatch):
    from app.domain.identity import FirstLogin

    cards: list[dict] = []
    mis_patients(server, monkeypatch, cards)
    mis.green = StubWhatsApp()
    cmd = FirstLogin(iin=DANA_IIN, phone="+77000000055", full_name="Дана Омарова")
    assert (await mis.first_login(cmd, "k-5")).status == "sent"
    password = mis.accounts["+77000000055"][1]
    user = await mis.authenticate("patient", "+77000000055", password)
    access = await mis.access(user)
    assert [c.id for r in access.roles for c in r.clinics] == ["md"]


async def test_first_login_patient_loses_access_when_mis_revokes_it(mis, server, monkeypatch):
    from app.domain.identity import FirstLogin
    from app.integrations.mydoc.client import AccessDeniedError

    cards: list[dict] = []
    mis_patients(server, monkeypatch, cards)
    mis.green = StubWhatsApp()
    cmd = FirstLogin(iin=DANA_IIN, phone="+77000000055", full_name="Дана Омарова")
    assert (await mis.first_login(cmd, "k-6")).status == "sent"
    user = mis.accounts["+77000000055"][0]
    cards[-1]["online_access"] = 0
    with pytest.raises(AccessDeniedError):
        await mis.access(user)


async def test_first_login_finds_existing_card_and_checks_name(mis, server, monkeypatch):
    from app.domain.identity import FirstLogin

    cards = [{"id": 42, "phone": "77000000055", "fio": "Дана Омарова", "iin": DANA_IIN,
              "dob": "1990-05-15", "online_access": 1}]  # fmt: skip
    mis_patients(server, monkeypatch, cards)
    mis.green = StubWhatsApp()
    wrong = FirstLogin(iin=DANA_IIN, phone="+77000000055", full_name="Алия Омарова")
    assert (await mis.first_login(wrong, "k-2")).status == "verification_required"
    assert not mis.green.sent
    ok_cmd = FirstLogin(iin=DANA_IIN, phone="+77000000055", full_name="Дана Омарова")
    assert (await mis.first_login(ok_cmd, "k-3")).status == "sent"
    assert mis.accounts["+77000000055"][0] == "md-p-42"
    assert not [1 for m, p, _ in server.requests if m == "POST" and p == "patients"]


async def test_first_login_without_whatsapp_creates_nothing(mis, server, monkeypatch):
    from app.domain.identity import FirstLogin
    from app.integrations.mydoc.client import UnavailableError

    cards: list[dict] = []
    mis_patients(server, monkeypatch, cards)
    mis.green = None
    cmd = FirstLogin(iin=DANA_IIN, phone="+77000000055", full_name="Дана Омарова")
    with pytest.raises(UnavailableError):
        await mis.first_login(cmd, "k-4")
    assert not cards


@pytest.mark.asyncio
async def test_ready_exams_recheck_patient_and_branch(mis, monkeypatch):
    mis.live_branches = {2: "MD", 19: "MD-2"}

    async def exams(*args, **kwargs):
        row = {"id": 1, "status": 1, "patient_id": 777, "branch_id": 2}
        return [row, row | {"patient_id": 778}, row | {"branch_id": 19}, row | {"status": 0}]

    monkeypatch.setattr(mis.http, "get_all", exams)
    assert len(await mis._exams(777, 2)) == 1
