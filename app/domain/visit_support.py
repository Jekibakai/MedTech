"""Подготовка к визиту, вопросы, самооценка и обратная связь."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.domain.follow_up import Identifier, Input, Text


class Preparation(Input):
    action: Literal["preparation"]
    checked: list[Identifier] = Field(max_length=20)


class Wellness(Input):
    action: Literal["wellness"]
    wellbeing: int = Field(ge=0, le=10, strict=True)
    activity: int = Field(ge=0, le=10, strict=True)


class Ask(Input):
    action: Literal["ask"]
    text: Text


class Answer(Input):
    action: Literal["answer"]
    question_id: Identifier
    text: Text


class TeachBack(Input):
    action: Literal["explain"]
    task_id: Identifier
    text: Text


class Clarify(Input):
    action: Literal["clarify"]
    explanation_id: Identifier
    text: Text


SupportCommand = Annotated[
    Preparation | Wellness | Ask | Answer | TeachBack | Clarify, Field(discriminator="action")
]


class Instruction(BaseModel):
    id: str
    ru: str
    kk: str


class Question(BaseModel):
    id: str
    text: str
    answered: bool = False
    answer: str | None = None


class Survey(BaseModel):
    submitted_at: datetime
    wellbeing: int
    activity: int


class Explanation(BaseModel):
    id: str
    task_id: str
    prescription: str
    due_date: str
    text: str
    needs_review: bool
    reply: str | None = None


class VisitSupport(BaseModel):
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
