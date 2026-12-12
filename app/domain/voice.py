"""Разрешения на работу с голосом и черновик с проверяемыми источниками."""

from datetime import datetime
from typing import Literal, Self
from uuid import uuid4

from pydantic import BaseModel, Field, StrictBool, model_validator

from app.domain.follow_up import Identifier, Input, Text


class Consent(Input):
    recording: StrictBool = False
    store_audio: StrictBool = False
    transcript: StrictBool = False
    external: StrictBool = False

    @model_validator(mode="after")
    def valid(self) -> Self:
        if self.store_audio and not self.recording:
            raise ValueError("Сохранение аудио требует разрешения на запись")
        return self


class ConsentState(Consent):
    version: int = 0
    updated_at: datetime | None = None


class AudioReceipt(BaseModel):
    audio_id: str
    sequence: int | None = None
    media_type: str
    size: int


class Segment(Input):
    start: float = Field(ge=0, lt=86400, allow_inf_nan=False)
    end: float = Field(gt=0, le=86400, allow_inf_nan=False)
    text: Text

    @model_validator(mode="after")
    def interval(self) -> Self:
        if self.end <= self.start:
            raise ValueError("Проверьте конец отрывка")
        return self


class DraftRequest(Input):
    template_id: Identifier = "therapist"
    audio_id: Identifier | None = None
    segments: list[Segment] = Field(default_factory=list, max_length=500)
    use_ai: StrictBool = False
    language: Literal["ru", "kk"] = "ru"

    @model_validator(mode="after")
    def source(self) -> Self:
        if bool(self.audio_id) == bool(self.segments):
            raise ValueError("Один источник расшифровки")
        return self


class DraftField(BaseModel):
    id: str
    label: str
    required: bool
    value: str | None = None
    origin: Literal["missing", "transcript", "conflict", "doctor"] = "missing"
    sources: list[Segment] = Field(default_factory=list)


class Draft(BaseModel):
    id: str
    template_id: str
    audio_id: str | None
    fields: list[DraftField]
    reviewed: bool = False


class ReviewDraft(Input):
    draft_id: Identifier
    fields: dict[Identifier, Text] = Field(max_length=50)
    confirmed: StrictBool


class AssistRequest(Input):
    action: Literal["summary", "translate", "transcribe", "draft", "classify"]
    language: Literal["ru", "kk"] = "ru"
    sequence: int | None = Field(default=None, ge=1)
    use_ai: StrictBool = False


class Assistance(BaseModel):
    action: str
    text: str
    sources: list[int]
    machine: bool
    segments: list[Segment] = Field(default_factory=list)
    topic: str | None = None
    recipient: Literal["doctor", "admin"] | None = None


class Candidate(Input):
    field_id: str
    segment_index: int = Field(ge=0)
    quote: Text


class Extractions(Input):
    matches: list[Candidate] = Field(max_length=100)


ALIASES = {
    "complaints": ("жалобы", "шағымдар"),
    "duration": ("длительность", "продолжительность", "ұзақтығы"),
    "allergies": ("аллергии", "аллергия"),
    "follow_up": ("повторный приём", "повторный прием", "қайта қабылдау"),
    "conclusion": ("заключение", "қорытынды"),
    "recommendations": ("рекомендации", "ұсыныстар"),
    "prescriptions": ("назначения", "тағайындаулар"),
}


def make_draft(
    template: dict, segments: list[Segment], audio_id: str | None, matches: list[Candidate]
) -> Draft:
    """Модель выбирает только дословные фрагменты. Метки времени берём из источника."""
    fields = {
        f["id"]: DraftField(id=f["id"], label=f["label"], required=f["required"])
        for f in template["fields"]
    }
    quotes: dict[str, dict[int, str]] = {k: {} for k in fields}
    for item in matches:
        i = item.segment_index
        if item.field_id in fields and i < len(segments) and item.quote in segments[i].text:
            quotes[item.field_id][i] = item.quote
    # Явные метки из диктовки имеют приоритет перед предположениями модели.
    for i, segment in enumerate(segments):
        label, sep, quote = segment.text.partition(":")
        if sep and quote.strip():
            for name, f in fields.items():
                if label.strip().casefold() in (name, f.label.casefold(), *ALIASES.get(name, ())):
                    quotes[name][i] = quote.strip()
    for name, items in quotes.items():
        if items:
            f = fields[name]
            f.sources = [segments[i] for i in sorted(items)]
            if len({q.casefold() for q in items.values()}) > 1:
                f.origin = "conflict"
            else:
                f.origin = "transcript"
                f.value = next(iter(items.values()))
    return Draft(
        id=str(uuid4()), template_id=template["id"], audio_id=audio_id, fields=list(fields.values())
    )
