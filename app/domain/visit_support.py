"""Подготовка к визиту, вопросы, самооценка и обратная связь."""

import re
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.domain.follow_up import Identifier, Input, Text

MONTHS = "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split()
KK_MONTHS = (
    "қаңтар ақпан наурыз сәуір мамыр маусым шілде тамыз қыркүйек қазан қараша желтоқсан".split()
)
DeadlineCheck = Literal["matches", "different", "unclear"]


def check_deadline(text: str, due: date) -> DeadlineCheck:
    """Сравниваем только явно написанную дату. Не выводим срок из свободного текста."""
    text = text.casefold()
    if re.search(r"\d+\s*(?:или|либо|немесе|–|—|-)\s*\d+\s+[а-яәғқңөұүі]", text):
        return "unclear"
    dates = []
    try:
        for y, m, d in re.findall(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)", text):
            dates.append(date(int(y), int(m), int(d)))
        for d, m, y in re.findall(
            r"(?<![\d.])(\d{1,2})[./](\d{1,2})(?:[./](\d{4}))?(?![\d./])", text
        ):
            dates.append(date(int(y or due.year), int(m), int(d)))
        for month, word in enumerate(MONTHS + KK_MONTHS):
            for d, y in re.findall(
                rf"(?<!\d)(\d{{1,2}})\s+{word}(?:ға|ге|да|де|ға дейін)?\b(?:\s+(\d{{4}}))?", text
            ):
                dates.append(date(int(y or due.year), month % 12 + 1, int(d)))
    except ValueError:
        return "unclear"
    if len(set(dates)) != 1:
        return "unclear"
    return "matches" if due == dates[0] else "different"


class Estimate(Input):
    action: Literal["estimate"]
    minutes_until_free: int = Field(ge=1, le=180, strict=True)


class Organize(Input):
    action: Literal["organize"]
    question_id: Identifier
    operation: Literal["primary", "up", "down", "delete"]
    expected_version: int = Field(ge=0)


class Preparation(Input):
    response: Literal["ready", "failed", "help"] | None = None
    revision: str | None = None
    action: Literal["preparation"]
    checked: list[Identifier] = Field(max_length=20)


class Wellness(Input):
    form_version: Literal[1, 2] = 1
    action: Literal["wellness"]
    wellbeing: int = Field(ge=0, le=10, strict=True)
    activity: int = Field(ge=0, le=10, strict=True)


class Ask(Input):
    action: Literal["ask"]
    text: Text


class Answer(Input):
    outcome: Literal["discussed", "later", "clarify"] = "discussed"
    hours: int = Field(default=24, ge=1, le=168)
    expected_version: int | None = None
    action: Literal["answer"]
    question_id: Identifier
    text: Text


class TeachBack(Input):
    expected_version: int | None = None
    action: Literal["explain"]
    task_id: Identifier
    text: Text


class Clarify(Input):
    action: Literal["clarify"]
    explanation_id: Identifier
    text: Text


SupportCommand = Annotated[
    Preparation | Wellness | Ask | Answer | TeachBack | Clarify | Estimate | Organize,
    Field(discriminator="action"),
]


class Instruction(BaseModel):
    version: int = 1
    author: str = "Арай"
    updated_at: datetime = datetime.fromisoformat("2026-12-01T10:00:00+05:00")
    id: str
    ru: str
    kk: str


class Question(BaseModel):
    primary: bool = False
    outcome: Literal["open", "discussed", "later", "clarify"] = "open"
    due_at: datetime | None = None
    responsible: str | None = None
    case_id: str | None = None
    id: str
    text: str
    answered: bool = False
    answer: str | None = None


class Survey(BaseModel):
    form_version: int = 1
    maximum: int = 10
    unit: str = "points"
    submitted_at: datetime
    wellbeing: int
    activity: int


class Explanation(BaseModel):
    case_id: str | None = None
    deadline_check: DeadlineCheck = "unclear"
    version: int = 1
    id: str
    task_id: str
    prescription: str
    due_date: str
    text: str
    needs_review: bool
    reply: str | None = None


class VisitSupport(BaseModel):
    questions_version: int
    preparation_revision: str
    preparation_response: Literal["ready", "failed", "help"] | None
    preparation_reminder: datetime | None
    delay_alert: bool
    visit_id: str
    status: str
    scheduled_at: datetime
    delay_minutes: int | None
    delay_updated_at: datetime | None
    instructions: list[Instruction]
    checked: list[str]
    ready: bool | None
    questions: list[Question]
    survey: Survey | None
    previous_survey: Survey | None
    previous_visit_id: str | None
    change: dict[str, int] | None
    explanations: list[Explanation]
