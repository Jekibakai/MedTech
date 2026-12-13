"""Живой прогон 6.1 на демо-МИС: запись приёма → Groq Whisper → черновик полей шаблона.

Только вымышленные данные (Алия, Дана Омарова, «Арай»). Внешняя обработка включается
для этого процесса; `.env` не меняется, ключи берутся из него и не печатаются.

    uv run python scripts/live_voice_demo.py путь/к/записи.wav
"""

import os
import sys
from pathlib import Path
from uuid import uuid4

os.environ["MYDOC_USE_FAKE"] = "true"
os.environ["ALLOW_EXTERNAL_MEDICAL_AI"] = "true"
# Импорты — после переменных окружения: настройки шлюза читаются при импорте.

from fastapi.testclient import TestClient

from app.main import app

VISIT = "visit-past-s-arai-1216-1500"  # прошедший визит Алии у Даны в «Арай»
ARAI = {"X-Clinic-Id": "arai", "X-Branch-Id": "arai-center"}
ACCOUNTS = {
    "patient": {"phone": "+77000000001", "password": "aliya-demo"},
    "doctor": {"phone": "+77000000002", "password": "dana-demo"},
}
CONSENT = {"recording": True, "store_audio": True, "transcript": True, "external": True}
KK = [
    {"start": 0, "end": 4, "text": "Үш күннен бері басым ауырады, кешке қызуым көтеріледі"},
    {"start": 5, "end": 8, "text": "Пенициллинге аллергиям бар"},
    {"start": 9, "end": 14, "text": "Тамағыңыз қызарған. Бір аптадан кейін қайта келіңіз"},
]


def session(api: TestClient, role: str) -> dict:
    tokens = api.post(f"auth/{role}/login", json=ACCOUNTS[role]).json()["tokens"]
    return {"Authorization": f"Bearer {tokens['access_token']}", "X-Role": role, **ARAI}


def call(api: TestClient, path: str, headers: dict, **kwargs) -> dict:
    response = api.post(path, headers=headers | {"Idempotency-Key": str(uuid4())}, **kwargs)
    if response.status_code != 200:
        sys.exit(f"{path}: {response.status_code} {response.json()['error']['code']}")
    return response.json()


def show(title: str, draft: dict) -> None:
    print(f"\n== {title} ==")
    for f in draft["fields"]:
        times = ", ".join(f"{s['start']:.0f}s" for s in f["sources"])
        print(f"{f['label']:<20} [{f['origin']}] {f['value'] or '—'}  ({times})")


def main(audio: Path) -> None:
    with TestClient(app, base_url="http://testserver/api/v1/") as api:
        patient, doctor = session(api, "patient"), session(api, "doctor")
        draft = f"doctor/visits/{VISIT}/voice/draft"
        call(api, f"patient/visits/{VISIT}/voice/consent", patient, json=CONSENT)
        receipt = call(api, f"doctor/visits/{VISIT}/voice", doctor, content=audio.read_bytes())
        body = {"audio_id": receipt["audio_id"], "use_ai": True, "language": "ru"}
        show("RU: аудио → Whisper → ИИ", call(api, draft, doctor, json=body))
        dictation = {"audio_id": receipt["audio_id"], "field_id": "recommendations"}
        show("RU: диктовка в одно поле", call(api, draft, doctor, json=dictation))
        kk = {"segments": KK, "use_ai": True, "language": "kk"}
        show("KK: отрывки → ИИ", call(api, draft, doctor, json=kk))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
