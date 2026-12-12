"""Передача диалога администратору без участия модели (из Angime, C-02 §10).

Безусловный повод — пациент просит человека. Не отключается настройками.
"""

import re
from dataclasses import dataclass

HUMAN_REQUEST = re.compile(
    r"\b(администратор\w*|регистратур\w*|регистратор\w*|оператор\w*|менеджер\w*"
    r"|жив\w*\s+(?:человек|сотрудник)\w*|позов\w* (?:человека|сотрудника|администратора)"
    r"|соедини\w* с (?:человеком|сотрудником|администратором)"
    r"|адам\w*мен сөйлес\w*|әкімші\w*|менеджерге|operator|human agent)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class ForcedHandoff:
    reason: str
    detail: str | None = None


def forced_handoff(
    patient_text: str | None, keywords: tuple[str, ...] = ()
) -> ForcedHandoff | None:
    """Просьба человека или ключевые слова клиники → сразу администратору."""
    if not patient_text:
        return None
    if HUMAN_REQUEST.search(patient_text):
        return ForcedHandoff("patient_request")
    lowered = patient_text.casefold()
    for keyword in keywords:
        if keyword.casefold() in lowered:
            return ForcedHandoff("rule", keyword)
    return None
