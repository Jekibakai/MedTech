"""6.5: Алия смотрит динамику анализов и просит «Объяснить изменения» (ТЗ стр. 9).

Демо-МИС живёт 12 декабря 2026. Набор ТЗ в «Арай»: показатель X методом A — 14 (10 августа),
18 (20 октября), 15 (20 ноября, Северный филиал), 12 (11 декабря, диапазон 6–10).
"""

import logging

import pytest

from app.ai.providers.base import ProviderError
from app.ai.providers.fake import ScriptedProvider
from app.api.routes import patient as routes
from app.core.config import Settings
from tests.unit import test_follow_up as follow_up
from tests.unit.test_clinics import ARAI_NORTH, SAMAL

api, doctor, mis = follow_up.api, follow_up.doctor, follow_up.mis

SERIES = "patient/analyses/series"
EXPLAIN = "patient/analyses/explain"
FROM_OCTOBER = {"date_from": "2026-10-01"}


def series_of(api, headers=None, **params):
    response = api.get(SERIES, params=params, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def find(body, name, method):
    return next(s for s in body["series"] if s["name"] == name and s["method"] == method)


def explain(api, series_id, status=200, headers=None, **extra):
    body = {"series_id": series_id, **FROM_OCTOBER, **extra}
    response = api.post(EXPLAIN, json=body, headers=headers)
    assert response.status_code == status, response.text
    return response.json()


def x_a(api, headers=None):
    return find(series_of(api, headers), "Показатель X", "Метод A")


def test_series_are_built_per_clinic_with_incomparable_apart(api):
    body = series_of(api)
    assert body["source_available"] is True
    names = [(s["name"], s["method"]) for s in body["series"]]
    assert names == [
        ("Гемоглобин", "Колориметрический"),
        ("Показатель X", "Метод A"),
        ("Показатель X", "Метод B"),
        ("Показатель Y", "Метод A"),
    ]
    points = find(body, "Показатель X", "Метод A")["points"]
    assert [p["value"] for p in points] == ["14", "18", "15", "12"]
    assert [p["date"] for p in points] == ["2026-08-10", "2026-10-20", "2026-11-20", "2026-12-11"]
    assert points[2]["branch_id"] == "arai-north"
    ranges = [("6", "11"), ("6", "11"), ("6", "10"), ("6", "10")]
    assert [(p["low"], p["high"]) for p in points] == ranges
    assert {p["position"] for p in points} == {"above"}
    assert [p["position"] for p in find(body, "Показатель Y", "Метод A")["points"]] == [
        "below",
        "within",
    ]
    (z,) = body["incomparable"]
    assert (z["name"], z["reason"], z["value_text"], z["method"]) == (
        "Показатель Z",
        "no_method",
        "3,1",
        None,
    )
    # Данные пациента — в разрезе клиники: филиал контекста не важен, «Самал» — отдельно.
    assert series_of(api, ARAI_NORTH) == body
    samal = series_of(api, SAMAL)
    assert [p["value"] for p in find(samal, "Показатель X", "Метод A")["points"]] == ["16"]
    assert {s["id"] for s in samal["series"]}.isdisjoint(s["id"] for s in body["series"])


def test_point_opens_the_lab_report(api, mis):
    last = x_a(api)["points"][-1]
    report = api.get(f"patient/documents/{last['document_id']}/download")
    assert report.status_code == 200 and "Показатель X: 12 усл. ед." in report.text
    analysis = next(a for a in api.get("patient/analyses").json() if a["id"] == last["analysis_id"])
    assert analysis["document_ids"] == [last["document_id"]]
    # Без права documents в Северном филиале точка оттуда без ссылки на отчёт.
    mis.grants["aliya"]["patient"]["arai-north"] = ("visits", "analyses")
    north = x_a(api)["points"][2]
    assert north["branch_id"] == "arai-north" and north["document_id"] is None


def test_period_filter_and_validation(api):
    points = find(series_of(api, **FROM_OCTOBER), "Показатель X", "Метод A")["points"]
    assert [p["value"] for p in points] == ["18", "15", "12"]
    assert series_of(api, date_from="2027-01-01")["series"] == []
    response = api.get(SERIES, params={"date_from": "2026-12-01", "date_to": "2026-11-01"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert api.get(SERIES, params={"date_from": "вчера"}).status_code == 422


def test_access_is_checked_on_every_request(api, doctor, mis):
    assert api.get(SERIES, headers={"Authorization": "Bearer expired"}).status_code == 401
    assert api.get(SERIES, headers=doctor).status_code == 403
    assert api.post(EXPLAIN, json={"series_id": "0" * 16}, headers=doctor).status_code == 403
    assert api.get(SERIES, headers={"X-Clinic-Id": "unknown"}).status_code == 403
    mis.grants["aliya"]["patient"]["arai-center"] = ("visits", "documents")
    assert api.get(SERIES).status_code == 403
    # В Северном филиале анализы ещё разрешены — видны только его отчёты.
    points = [p for s in series_of(api, ARAI_NORTH)["series"] for p in s["points"]]
    assert {p["branch_id"] for p in points} == {"arai-north"}


def test_explain_tz_example_by_rules(api):
    series = x_a(api)
    result = explain(api, series["id"])
    assert result["source"] == "rules" and result["language"] == "ru"
    sections = {s["kind"]: s["text"] for s in result["sections"]}
    assert list(sections) == ["changed", "report", "questions"]
    assert sections["changed"] == (
        "За 3 измерения показатель снизился с 18 до 12 усл. ед. "
        "Последний результат на 3 усл. ед. ниже результата от 20 ноября."
    )
    assert sections["report"].startswith(
        "В отчёте от 11 декабря указан диапазон от 6 до 10 усл. ед. "
        "Последний результат выше верхней границы на 2 усл. ед."
    )
    assert "Нужно ли повторить анализ и когда?" in sections["questions"]
    assert result["notice"].startswith("Это описание результатов, а не оценка.")
    assert result["point_ids"] == [p["analysis_id"] for p in series["points"][1:]]
    kk = explain(api, series["id"], language="kk")
    assert "төмендеді" in kk["sections"][0]["text"] and kk["notice"].startswith("Бұл")


def test_explain_unknown_foreign_or_empty_series_is_404(api):
    samal = find(series_of(api, SAMAL), "Показатель X", "Метод A")["id"]
    for series_id in ("0" * 16, samal):
        assert explain(api, series_id, 404)["error"]["code"] == "not_found"
    assert explain(api, x_a(api)["id"], 404, date_from="2027-01-01")
    assert explain(api, samal, headers=SAMAL)["sections"][0]["text"].startswith(
        "В выбранном периоде одно измерение"
    )


@pytest.mark.parametrize(
    "change",
    [
        {"series_id": "не-ряд"},
        {"language": "en"},
        {"date_from": "2026-12-01", "date_to": "2026-11-01"},
        {"ai_consent": "yes"},
        {"extra": 1},
    ],
)
def test_explain_validation(api, change):
    body = {"series_id": "0" * 16} | change
    response = api.post(EXPLAIN, json=body)
    assert response.status_code == 422 and response.json()["error"]["code"] == "validation_error"


# ---------- перефраз модели ----------


def rules_of(api):
    return explain(api, x_a(api)["id"])["sections"]


@pytest.fixture
def model(monkeypatch):
    monkeypatch.setattr(routes, "get_settings", lambda: Settings(allow_external_medical_ai=True))
    fake = ScriptedProvider()
    built = []

    def factory():
        built.append(1)
        return fake

    monkeypatch.setattr(routes, "lab_provider", factory)
    fake.built = built
    return fake


def answer(model, *texts):
    kinds = ("changed", "report", "questions")
    model.summary = {
        "sections": [{"kind": k, "text": t} for k, t in zip(kinds, texts, strict=True)]
    }


CLEAN = (
    "Показатель за 3 измерения снизился: было 18, стало 12 усл. ед. "
    "Последний результат на 3 усл. ед. ниже, чем 20 ноября.",
    "Отчёт от 11 декабря: диапазон от 6 до 10 усл. ед. Последний результат выше верхней "
    "границы на 2 усл. ед. Вне диапазона были и результаты 20 октября и 20 ноября.",
    "Как вы оцениваете изменение показателя с учётом моих назначений? "
    "Нужно ли повторить анализ и когда?",
)


def test_model_only_with_consent_and_flag(api, model, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    series_id = x_a(api)["id"]
    assert explain(api, series_id)["source"] == "rules"
    assert model.built == [] and model.requests == []
    answer(model, *CLEAN)
    result = explain(api, series_id, ai_consent=True)
    assert result["source"] == "ai" and [s["text"] for s in result["sections"]] == list(CLEAN)
    (request,) = model.requests
    # Модели уходит только текст правил: без имени, клиники и идентификаторов.
    sent = request["input"][0]["content"]
    assert "Алия" not in sent and "arai" not in sent and "analysis-" not in sent
    assert "Показатель X: 12" not in caplog.text
    monkeypatch.setattr(routes, "get_settings", lambda: Settings(allow_external_medical_ai=False))
    assert explain(api, series_id, ai_consent=True)["source"] == "rules"
    assert len(model.requests) == 1


@pytest.mark.parametrize(
    "bad",
    [
        # Оценка вместо описания.
        (CLEAN[0].replace("снизился", "снизился, это хорошо"), CLEAN[1], CLEAN[2]),
        ("Показатель в норме: с 18 до 12 усл. ед. за 3 измерения.", CLEAN[1], CLEAN[2]),
        # «Выше» превратилось в «ниже» — числа те же, смысл другой.
        (CLEAN[0], CLEAN[1].replace("выше верхней", "ниже верхней"), CLEAN[2]),
        # Потеряно число и появилось новое.
        (CLEAN[0].replace("на 3 усл. ед. ", ""), CLEAN[1], CLEAN[2]),
        (CLEAN[0].replace("12", "13"), CLEAN[1], CLEAN[2]),
        # Порядок фактов: «было 12, стало 18» при тех же числах.
        (CLEAN[0].replace("было 18, стало 12", "было 12, стало 18"), CLEAN[1], CLEAN[2]),
        # Подменён месяц.
        (CLEAN[0].replace("ноября", "октября"), CLEAN[1], CLEAN[2]),
        # Совет и вопрос, ставший указанием.
        (CLEAN[0], CLEAN[1], "Повторите анализ через месяц."),
        (CLEAN[0], CLEAN[1], "Спросите врача о назначениях."),
    ],
)
def test_unsafe_rephrasing_falls_back_to_rules(api, model, bad):
    rules = rules_of(api)
    answer(model, *bad)
    result = explain(api, x_a(api)["id"], ai_consent=True)
    assert result["source"] == "rules" and result["sections"] == rules


def test_broken_model_answer_falls_back_to_rules(api, model):
    rules = rules_of(api)
    for summary in ({}, {"sections": [{"kind": "changed", "text": CLEAN[0]}]}, {"sections": 1}):
        model.summary = summary
        result = explain(api, x_a(api)["id"], ai_consent=True)
        assert result["source"] == "rules" and result["sections"] == rules

    async def fail(**kwargs):
        raise ProviderError("down", retryable=True)

    model.complete_json = fail
    assert explain(api, x_a(api)["id"], ai_consent=True)["sections"] == rules
