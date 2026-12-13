"""Контракт генерации ответа ИИ-помощника (из Angime, C-01 D3).

Вызывающий код (чат пациента, веб-панель администратора) не знает, как устроен агент:
он передаёт контекст и получает текст с отчётом о ходе.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Any


class GenerationError(Exception):
    """Ответ не получен (ошибка провайдера, превышение времени, отказ).

    `retryable=False` — повтор не поможет (ключ, схема запроса): диалог сразу к человеку.
    `partial` — расход шагов, сделанных до сбоя.
    """

    retryable: bool = True
    partial: "GeneratedReply | None" = None


@dataclass(frozen=True, slots=True)
class ContextMessage:
    sender_type: str  # patient | ai | admin
    text: str | None
    message_type: str = "text"  # text | image | audio | file | …


@dataclass(frozen=True, slots=True)
class GeneratedReply:
    text: str
    provider: str | None = None
    model: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cached_input_tokens: int | None = None
    reasoning_tokens: int | None = None
    cost_usd: Decimal | None = None
    prompt_version: str | None = None
    steps: int | None = None
    tool_calls: tuple[dict[str, Any], ...] = ()
    violations: tuple[dict[str, Any], ...] = ()
    # Режим «С проверкой»: ответ не отправляется, а показывается администратору черновиком.
    dry_run: bool = False
    # Варианты записи, подготовленные в этом ходе (`prepare_booking`): приложение
    # показывает их карточками с кнопкой «Подтвердить запись». Саму запись ИИ не создаёт —
    # её создаёт MyDoc по нажатию пациента (ТЗ стр. 14).
    offers: tuple[dict[str, Any], ...] = ()
    # Свободное время без цены в МИС: показывается без кнопки, цену уточняет администратор.
    unpriced: tuple[dict[str, Any], ...] = ()
    # Передать диалог администратору после ответа (режим «Ручной»).
    handoff_reason: str | None = None
    force_draft: bool = False
