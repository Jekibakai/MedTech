"""Этап 6. Подготовка к визиту, вопросы врачу, самооценка и пересказ назначения."""

from tests.unit import test_follow_up as follow_up
from tests.unit.test_follow_up import TASK, VISIT, send

# Общие фикстуры сопровождения: отдельная демо-МИС и сессии пациента и врача.
api, doctor, mis = follow_up.api, follow_up.doctor, follow_up.mis

UPCOMING = "visit-s-arai-1219-1000"


def support(api, visit=UPCOMING, headers=None, prefix="patient"):
    response = api.get(f"{prefix}/visits/{visit}/support", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_preparation_checklist(api):
    view = support(api)
    assert [i["id"] for i in view["instructions"]] == ["reports"] and view["ready"] is False
    assert view["delay_minutes"] is None  # визит не сегодня — оценку не придумываем
    path = f"patient/visits/{UPCOMING}/support"
    send(api, path, {"action": "preparation", "checked": ["unknown"]}, status=422)
    assert send(api, path, {"action": "preparation", "checked": ["reports"]})["ready"] is True


def test_question_once_and_answer_by_doctor_only(api, doctor):
    path = f"visits/{UPCOMING}/support"
    ask = {"action": "ask", "text": "Нужно ли приходить натощак?"}
    first = send(api, "patient/" + path, ask, token="ask")
    assert send(api, "patient/" + path, ask, token="ask") == first
    send(api, "patient/" + path, ask | {"text": "Другой вопрос"}, token="ask", status=422)
    (question,) = first["questions"]
    assert not question["answered"]

    answer = {"action": "answer", "question_id": question["id"], "text": "Да, утром натощак."}
    send(api, "patient/" + path, answer, status=403)
    send(api, "doctor/" + path, ask, doctor, status=403)
    view = send(api, "doctor/" + path, answer, doctor)
    assert view["questions"][0]["answer"] == "Да, утром натощак."
    send(api, "doctor/" + path, answer, doctor, status=409)
    assert support(api)["questions"][0]["answered"] is True


def test_wellness_survey_and_closed_visit(api):
    path = f"patient/visits/{UPCOMING}/support"
    view = send(api, path, {"action": "wellness", "wellbeing": 6, "activity": 4})
    assert (view["survey"]["wellbeing"], view["survey"]["activity"]) == (6, 4)
    assert view["previous_visit_id"] == "visit-past-s-arai-1216-1500"
    send(api, path, {"action": "wellness", "wellbeing": 11, "activity": 4}, status=422)
    send(api, f"patient/visits/{VISIT}/support", {"action": "ask", "text": "?"}, status=409)


def test_teach_back_waits_for_doctor(api, doctor):
    path = f"visits/{VISIT}/support"
    explain = {"action": "explain", "task_id": TASK, "text": "Сдать анализ крови до 22 декабря."}
    view = send(api, "patient/" + path, explain)
    (item,) = view["explanations"]
    assert item["needs_review"] and item["prescription"] == "Контрольный анализ крови."
    send(api, "patient/" + path, explain, status=409)
    reply = {"action": "clarify", "explanation_id": item["id"], "text": "Верно, натощак."}
    send(api, "patient/" + path, reply, status=403)
    done = send(api, "doctor/" + path, reply, doctor)
    assert done["explanations"][0]["reply"] == "Верно, натощак."
    assert not support(api, VISIT)["explanations"][0]["needs_review"]


def test_only_participants_of_the_visit(api, doctor, mis):
    assert api.get("patient/visits/visit-unknown/support").status_code == 404
    assert api.get(f"patient/visits/{UPCOMING}/support", headers=doctor).status_code == 403
    mis.grants["dana"]["doctor"]["arai-center"] = ("schedule",)
    assert api.get(f"doctor/visits/{UPCOMING}/support", headers=doctor).status_code == 403
