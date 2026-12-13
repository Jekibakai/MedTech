"""W03. Спрос без записи: обезличенные агрегаты, модель смены, согласование и публикация."""

from tests.web_support import browser

DEMAND = "/clinic/demand"
THERAPIST = "arai-therapist"
SHIFT = {"day": "2026-12-21", "start": "18:00", "finish": "21:00", "minutes": 15, "price": 8000}


def offers(api):
    return api.get("/patient/offers").json()["offers"]


def test_repeated_searches_with_one_intent_are_one_request():
    with browser() as api:
        for _ in range(10):
            sent = api.post(
                "/patient/demand-events", json={"intent_id": "evening-1", "reason": "evening"}
            )
            assert sent.status_code == 200, sent.text
        for user in ("nurlan", "dina"):
            api.as_user(user).post(
                "/patient/demand-events", json={"intent_id": "x", "reason": "evening"}
            )
        report = api.as_user("manager").get(DEMAND, params={"period": "current"}).json()
        assert report["people"] == 3
        assert report["requests"] == 3
        assert report["reasons"]["evening"] == 3
        # Группы меньше порога клиники скрыты, а не показаны точным числом.
        assert report["reasons"]["price"] == 0
        api.as_user("arman").post(
            "/patient/demand-events", json={"intent_id": "p", "reason": "price"}
        )
        report = api.as_user("manager").get(DEMAND, params={"period": "current"}).json()
        assert report["reasons"]["price"] is None


def test_report_has_no_conversation_text_and_roles_are_checked():
    with browser() as api:
        assert api.get(DEMAND).status_code == 403
        assert api.post("/clinic/shifts/preview", json=SHIFT).status_code == 403
        bad = api.post(
            "/patient/demand-events",
            json={"intent_id": "a", "reason": "evening", "text": "у меня болит голова"},
        )
        assert bad.status_code == 422
        report = api.as_user("manager").get(DEMAND).json()
        assert report["reasons"] == {"evening": 23, "saturday": 17, "price": 12, "specialist": 8}
        assert "text" not in str(report)


def test_evening_shift_estimate_and_reapproval_before_publication():
    with browser() as api:
        manager = api.as_user("manager")
        draft = manager.post("/clinic/shifts/preview", json=SHIFT).json()
        assert (draft["available"], draft["fits"], draft["estimate"]) == (12, 12, 96000)
        assert draft["status"] == "draft"

        sid = draft["id"]
        act = manager.post(
            f"/clinic/shifts/{sid}/actions", json={"action": "submit", "expected_version": 1}
        )
        assert act.json() == {"status": "awaiting_doctor", "version": 2}
        # Руководитель не может согласовать за врача, публикация до согласования запрещена.
        assert (
            manager.post(
                f"/clinic/shifts/{sid}/actions", json={"action": "approve", "expected_version": 2}
            ).status_code
            == 403
        )
        assert (
            manager.post(
                f"/clinic/shifts/{sid}/actions", json={"action": "publish", "expected_version": 2}
            ).status_code
            == 409
        )

        doctor = api.as_user("dana")
        assert [r["id"] for r in doctor.get("/doctor/shifts").json()] == [sid]
        approved = doctor.post(
            f"/clinic/shifts/{sid}/actions", json={"action": "approve", "expected_version": 2}
        )
        assert approved.json()["status"] == "approved"

        # Изменили часы после согласования: оценка пересчитана, нужен новый круг согласования.
        manager = api.as_user("manager")
        changed = manager.post(
            "/clinic/shifts/preview",
            json=SHIFT | {"finish": "20:00", "id": sid, "expected_version": 3},
        ).json()
        assert (changed["status"], changed["available"], changed["estimate"]) == ("draft", 8, 64000)
        assert (
            manager.post(
                f"/clinic/shifts/{sid}/actions", json={"action": "publish", "expected_version": 4}
            ).status_code
            == 409
        )
        # До публикации пациентам ничего не предлагается.
        assert offers(api.as_user("aliya")) == []


def test_publication_invites_only_consented_patients_once():
    with browser() as api:
        api.post(
            "/patient/demand-events",
            json={"intent_id": "e", "reason": "evening", "consent": True, "service": THERAPIST},
        )
        for user in ("nurlan", "dina"):
            api.as_user(user).post(
                "/patient/demand-events",
                json={"intent_id": "e", "reason": "evening", "service": THERAPIST},
            )
        manager = api.as_user("manager")
        model = SHIFT | {"filters": {"period": "current"}}
        sid = manager.post("/clinic/shifts/preview", json=model).json()["id"]
        manager.post(
            f"/clinic/shifts/{sid}/actions", json={"action": "submit", "expected_version": 1}
        )
        api.as_user("dana").post(
            f"/clinic/shifts/{sid}/actions", json={"action": "approve", "expected_version": 2}
        )
        manager = api.as_user("manager")
        published = manager.post(
            f"/clinic/shifts/{sid}/actions", json={"action": "publish", "expected_version": 3}
        )
        assert published.json()["status"] == "published", published.text
        check = manager.post(
            f"/clinic/shifts/{sid}/actions", json={"action": "reconcile", "expected_version": 4}
        )
        assert check.json() == {"verified": True}
        # Предложение получает только тот, кто дал согласие на приглашение.
        assert len(offers(api.as_user("aliya"))) == 1
        assert offers(api.as_user("nurlan")) == []
        assert offers(api.as_user("dina")) == []
