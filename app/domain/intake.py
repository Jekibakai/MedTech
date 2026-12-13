"""Анкета пациента перед визитом и сводка для врача (6.4, ТЗ стр. 4, 5, 16, 17).

Пациент сам решает, что передать врачу: на сервер попадает только отправленная анкета.
Сводку строят правила — разделы, ссылки на ответ или файл, пометки «не указано».
Жалобы, препараты и аллергии выводятся только дословно и целиком (правило 5 CLAUDE.md).
ИИ может лишь переставить слова в цели и вопросах: каждая строка сверяется с одной
строкой ответа пациента по словам, без потерь и без отрицаний (`paraphrase_safe`).
"""

import re
from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, Field, StrictBool, StringConstraints, model_validator

from app.domain.follow_up import Identifier, Input

Section = Literal["goal", "complaints", "medications", "allergies", "questions", "attachments"]
Origin = Literal["rules", "ai"]
Long = Annotated[str, StringConstraints(max_length=2000)]
Goal = Annotated[str, StringConstraints(min_length=1, max_length=300)]

MAX_ATTACHMENTS = 10
FRAGMENT_CHARS = 300
# Разделы, которые модель может пересказать. Жалобы, препараты и аллергии — только дословно:
# пропуск слова в жалобе («прошёл», «у мамы», «только ночью») меняет клиническую картину.
REPHRASABLE: tuple[Section, ...] = ("goal", "questions")
_WORD = re.compile(r"[^\W\d_]+")
# Отрицания и слова, меняющие смысл при перестановке: с ними — только дословно.
_NEGATION = re.compile(
    r"^(?:не|ни|без|отриц|отсутств|исключ|прош|раньше|жоқ|емес)"
    r"|(?:ма|ме|ба|бе|па|пе)(?:й|с|ған|ген|ды|ді|йды|йді|ймын|ймін|ңыз|ңіз)?$"
)
_SIDE = re.compile(r"^(?:лев|прав|сол|оң)")
# Служебные слова и вежливые обороты: модель может их добавить или опустить.
_GLUE = frozenset(
    {"и", "а", "с", "со", "в", "во", "на", "по", "до", "у", "к", "о", "за", "от", "из", "ли"}
)
_FILLER = frozenset({"хочу", "хотела", "хотел", "бы", "пожалуйста", "мне", "меня", "мой", "моя"})


class IntakeAnswers(Input):
    goal: Goal
    complaints: Long = ""
    medications: Long = ""
    no_medications: StrictBool = False
    allergies: Long = ""
    no_allergies: StrictBool = False
    questions: Long = ""
    attachment_ids: list[Identifier] = Field(default_factory=list, max_length=MAX_ATTACHMENTS)
    ai_consent: StrictBool = False

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if self.no_medications and self.medications:
            raise ValueError("«Не принимаю препаратов» и список препаратов одновременно")
        if self.no_allergies and self.allergies:
            raise ValueError("«Аллергий нет» и список аллергий одновременно")
        if len(set(self.attachment_ids)) != len(self.attachment_ids):
            raise ValueError("Файл приложен дважды")
        return self


class IntakeInput(IntakeAnswers):
    expected_version: int = Field(ge=0, strict=True)


class SummaryItem(BaseModel):
    section: Section
    text: str
    document_id: str | None = None
    stated_none: bool = False
    rephrased: bool = False


class IntakeSummary(BaseModel):
    origin: Origin
    items: list[SummaryItem]
    missing: list[Section]


class IntakeAttachment(BaseModel):
    document_id: str
    name: str | None
    available: bool


class Intake(BaseModel):
    visit_id: str
    version: int
    submitted_at: datetime | None
    answers: IntakeAnswers | None
    attachments: list[IntakeAttachment]
    summary: IntakeSummary | None


class Rephrasing(BaseModel):
    section: Section
    text: Annotated[str, StringConstraints(min_length=1, max_length=FRAGMENT_CHARS)]


def _lines(text: str) -> list[str]:
    """Строки ответа целиком: без обрезки и без отбора — врач видит всё, что написал пациент."""
    return [line.strip() for line in text.splitlines() if line.strip()]


def paraphrase_safe(text: str, source: str) -> bool:
    """Строка пересказа — те же слова одной строки ответа: без новых, без потерянных
    значимых, без цифр, сторон тела и отрицаний (в тексте или в источнике)."""
    known = _WORD.findall(source.casefold())
    words = _WORD.findall(text.casefold())
    if not words or any(ch.isdigit() for ch in text + source):
        return False
    if any(_NEGATION.search(w) or _SIDE.search(w) for w in known + words):
        return False
    if any(w not in known and w not in _GLUE for w in words):
        return False
    kept = set(words)
    return all(w in kept for w in known if w not in _GLUE and w not in _FILLER)


def build_summary(answers: IntakeAnswers, files: Sequence[tuple[str, str]]) -> IntakeSummary:
    """Сводка по правилам: только слова пациента; пустое и неотмеченное — в `missing`."""
    items = [SummaryItem(section="goal", text=answers.goal.strip())]
    missing: list[Section] = []
    for text in _lines(answers.complaints):
        items.append(SummaryItem(section="complaints", text=text))
    if not answers.complaints.strip():
        missing.append("complaints")
    for section, text, none in (
        ("medications", answers.medications, answers.no_medications),
        ("allergies", answers.allergies, answers.no_allergies),
    ):
        if none:
            items.append(SummaryItem(section=section, text="", stated_none=True))
        elif text.strip():
            items.append(SummaryItem(section=section, text=text.strip()))
        else:
            missing.append(section)
    for text in _lines(answers.questions):
        items.append(SummaryItem(section="questions", text=text))
    for document_id, name in files:
        items.append(SummaryItem(section="attachments", text=name, document_id=document_id))
    return IntakeSummary(origin="rules", items=items, missing=missing)


def apply_rephrasing(
    rules: IntakeSummary,
    answers: IntakeAnswers,
    proposals: Sequence[Rephrasing],
    safe: Callable[[str, str], bool],
) -> IntakeSummary:
    """Раздел получает пересказ модели, только если строк столько же, сколько в ответе,
    и каждая прошла `safe` по своей строке ответа. Пустой раздел модель не заполняет."""
    replaced: dict[Section, list[SummaryItem]] = {}
    for section in REPHRASABLE:
        source = _lines(getattr(answers, section))
        texts = [p.text.strip() for p in proposals if p.section == section and p.text.strip()]
        if (
            source
            and len(texts) == len(source)
            and all(safe(text, line) for text, line in zip(texts, source, strict=True))
        ):
            replaced[section] = [
                SummaryItem(section=section, text=text, rephrased=True) for text in texts
            ]
    if not replaced:
        return rules
    items: list[SummaryItem] = []
    for item in rules.items:
        if item.section not in replaced:
            items.append(item)
        elif not any(i.section == item.section for i in items):
            items.extend(replaced[item.section])
    return IntakeSummary(origin="ai", items=items, missing=list(rules.missing))
