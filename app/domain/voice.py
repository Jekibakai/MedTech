"""Разрешения на работу с голосом и черновик с проверяемыми источниками."""

import re
from collections.abc import Callable, Sequence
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
    # Диктовка в одно поле (итог врача): расшифровка целиком в поле, без ИИ.
    field_id: Identifier | None = None

    @model_validator(mode="after")
    def source(self) -> Self:
        if bool(self.audio_id) == bool(self.segments):
            raise ValueError("Один источник расшифровки")
        if self.field_id and self.use_ai:
            raise ValueError("Диктовка в поле не обрабатывается ИИ")
        return self


class DraftField(BaseModel):
    id: str
    label: str
    required: bool
    value: str | None = None
    origin: Literal["missing", "transcript", "summary", "conflict", "doctor"] = "missing"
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


class Proposal(Input):
    """Предложение модели для поля: краткая формулировка и номера отрывков-источников."""

    field_id: str = Field(max_length=160)
    summary: str = Field(default="", max_length=4000)
    segment_indexes: list[int] = Field(default_factory=list, max_length=100)
    conflict: StrictBool = False


class Proposals(Input):
    fields: list[Proposal] = Field(max_length=100)


ALIASES = {
    "complaints": ("жалобы", "шағымдар"),
    "duration": ("длительность", "продолжительность", "ұзақтығы"),
    "allergies": ("аллергии", "аллергия"),
    "follow_up": ("повторный приём", "повторный прием", "қайта қабылдау"),
    "conclusion": ("заключение", "қорытынды"),
    "recommendations": ("рекомендации", "ұсыныстар"),
    "prescriptions": ("назначения", "тағайындаулар"),
}
# Краткую формулировку ИИ принимаем только для описательных полей со слов пациента.
SUMMARY_FIELDS = frozenset({"complaints", "duration"})
# Решения врача ИИ не заполняет вовсе: только метка «Заключение: …» или диктовка врача.
DOCTOR_ONLY = frozenset({"conclusion", "prescriptions", "recommendations", "study"})
NEGATIONS = frozenset(
    {"не", "нет", "нету", "без", "ни", "нельзя", "жоқ", "емес", "отрицает", "отрицаю"}
    | {"никаких", "ничего", "никогда", "нигде"}
)
# Сторона тела: перестановку слов проверкой по словам не поймать — только дословно.
_SIDE = re.compile(r"\b(?:лев|прав|сол\b|сол[ғд]|оң)", re.IGNORECASE)
# Служебные слова, которые модель может добавить для связности.
_GLUE = frozenset(
    {"и", "а", "с", "со", "в", "во", "на", "по", "до", "у", "к", "о", "за", "от", "из"}
)
_WORD = re.compile(r"[^\W\d_]+")
# Метка — одно-два слова в начале предложения, после неё знак («Жалобы:», «Заключение.»)
# или число («Продолжительность 5 дней»). Пробелы после знака не съедаем: по ним
# `(?<=[.!?])\s+` находит начало следующего предложения.
_LABEL = re.compile(r"(?:^\s*|(?<=[.!?])\s+)([^\W\d_]+(?: [^\W\d_]+)?)(?:\s*[:,—–.-]|(?=\s+\d))")

Grounded = Callable[[str, Sequence[str]], bool]


def _common(a: str, b: str) -> int:
    n = 0
    for x, y in zip(a, b, strict=False):
        if x != y:
            break
        n += 1
    return n


def summary_safe(text: str, sources: Sequence[str]) -> bool:
    """Сводка — перестановка слов своих отрывков без новых слов, чисел, отрицаний и сторон.

    Отрицание, сторона тела или цифры меняют смысл при перестановке слов, поэтому такие
    поля получают дословный текст. Короткие слова сверяются точно, длинные — по основе.
    """
    joined = " ".join(sources)
    if any(ch.isdigit() for ch in text) or _SIDE.search(text) or _SIDE.search(joined):
        return False
    known = _WORD.findall(joined.casefold())
    words = _WORD.findall(text.casefold())
    if NEGATIONS.intersection(known) or NEGATIONS.intersection(words):
        return False
    for word in words:
        if len(word) <= 3:
            if word not in known and word not in _GLUE:
                return False
            continue
        need = min(5, len(word) - 1)
        if not any(len(k) >= need and _common(word, k) >= need for k in known):
            return False
    return True


def _blank(template: dict) -> dict[str, DraftField]:
    return {
        f["id"]: DraftField(id=f["id"], label=f["label"], required=f["required"])
        for f in template["fields"]
    }


def _labelled(fields: dict[str, DraftField], segments: list[Segment]) -> dict[str, dict[int, str]]:
    """Явные метки диктовки «Жалобы: …» по номеру отрывка.

    Whisper ставит после произнесённой метки двоеточие, запятую, тире или точку и может
    склеить несколько меток в один отрывок: значение метки длится до следующей метки.
    """
    quotes: dict[str, dict[int, str]] = {k: {} for k in fields}
    for i, segment in enumerate(segments):
        found = [
            (name, m)
            for m in _LABEL.finditer(segment.text)
            if (name := _field_for(fields, m.group(1))) is not None
        ]
        for k, (name, m) in enumerate(found):
            end = found[k + 1][1].start() if k + 1 < len(found) else len(segment.text)
            quote = segment.text[m.end() : end].strip().rstrip(".").strip()
            if quote:
                quotes[name][i] = quote
    return quotes


def _field_for(fields: dict[str, DraftField], label: str) -> str | None:
    label = label.casefold()
    for name, f in fields.items():
        if label in (name, f.label.casefold(), *ALIASES.get(name, ())):
            return name
    return None


def _verbatim(segments: list[Segment], indexes: list[int]) -> str:
    return " ".join(segments[i].text for i in indexes)[:4000]


def make_draft(
    template: dict,
    segments: list[Segment],
    audio_id: str | None,
    proposals: list[Proposal],
    grounded: Grounded,
) -> Draft:
    """Черновик по полям шаблона. Значение без проверяемого источника не попадает в поле.

    Сводка модели принимается только для `SUMMARY_FIELDS` и только если `grounded` и
    `summary_safe` проходят по её собственным отрывкам; иначе поле получает дословные
    отрывки. Поля `DOCTOR_ONLY` модель не заполняет. Метки диктовки важнее модели.
    """
    fields = _blank(template)
    labelled = _labelled(fields, segments)
    for name, items in labelled.items():
        if items:
            f = fields[name]
            f.sources = [segments[i] for i in sorted(items)]
            if len({q.casefold() for q in items.values()}) > 1:
                f.origin = "conflict"
            else:
                f.origin = "transcript"
                f.value = next(iter(items.values()))
    for p in proposals:
        f = fields.get(p.field_id)
        if f is None or f.origin != "missing" or p.field_id in DOCTOR_ONLY:
            continue
        indexes = sorted(set(p.segment_indexes))
        if not indexes or indexes[0] < 0 or indexes[-1] >= len(segments):
            continue
        f.sources = [segments[i] for i in indexes]
        if p.conflict:
            f.origin = "conflict"
            continue
        texts = [segments[i].text for i in indexes]
        summary = p.summary.strip()
        if (
            p.field_id in SUMMARY_FIELDS
            and summary
            and grounded(summary, texts)
            and summary_safe(summary, texts)
        ):
            f.origin, f.value = "summary", summary
        else:
            f.origin, f.value = "transcript", _verbatim(segments, indexes)
    return Draft(
        id=str(uuid4()), template_id=template["id"], audio_id=audio_id, fields=list(fields.values())
    )


def make_dictation(
    template: dict, segments: list[Segment], audio_id: str | None, field_id: str
) -> Draft:
    """Диктовка врача в одно поле: его слова целиком, без модели."""
    fields = _blank(template)
    f = fields[field_id]
    f.origin, f.sources = "doctor", list(segments)
    f.value = _verbatim(segments, list(range(len(segments))))
    return Draft(
        id=str(uuid4()), template_id=template["id"], audio_id=audio_id, fields=list(fields.values())
    )
