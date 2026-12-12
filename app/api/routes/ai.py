"""Маршруты ИИ (поток C): POST /chat (7.2), позже — запись приёма и черновик протокола (6.1).

Роутер уже подключён в app/main.py с префиксом /api/v1; маршруты добавляет поток C.
Контракт — docs/api/openapi.yaml (`/api/v1/chat`); при реализации снять с операции `x-planned`.
"""

from fastapi import APIRouter

router = APIRouter(tags=["ИИ"])
