"""Локальный разбор пожеланий для «За один приезд». История записей не уходит в LLM."""

import re
from dataclasses import dataclass
from datetime import date, time, timedelta

from pydantic import ValidationError

from app.domain.planner import PlanQuery, PlanSearch
from app.integrations.mydoc.client import MyDocClient
from app.integrations.mydoc.models import RequestContext

# Адаптер демонстрационного каталога. Передаём только существующие ID услуг филиала.
ALIASES = {
    "экг": r"\b(?:экг|электрокардиограмм\w*|ecg)\b",
    "терапевт": r"\bтерапевт\w*",
    "контрольный анализ крови": r"\b(?:анализ\w*\s+крови|қан\s+(?:талдау\w*|анализ\w*))",
}
MONTHS = (
    "января|қаңтар",
    "февраля|ақпан",
    "марта|наурыз",
    "апреля|сәуір",
    "мая|мамыр",
    "июня|маусым",
    "июля|шілде",
    "августа|тамыз",
    "сентября|қыркүйек",
    "октября|қазан",
    "ноября|қараша",
    "декабря|желтоқсан",
)
GROUP = re.compile(r"за (?:один|1) приезд|бір келгенде|бір күнде|бір сапар")
UNTIL = re.compile(
    r"(?:\bдо\s*(\d{1,2})(?::(\d{2}))?|\b(\d{1,2})(?::(\d{2}))?(?:-[ғгқк][ае])?\s+дейін)\b"
)


@dataclass(frozen=True)
class PlannerSuggestion:
    reply: str
    planner: PlanSearch | None = None


def _dates(text: str, today: date) -> tuple[date, date] | None:
    explicit = re.findall(r"\b\d{4}-\d{2}-\d{2}\b", text)
    if explicit:
        return date.fromisoformat(explicit[0]), date.fromisoformat(explicit[-1])
    if re.search(r"\b(?:сегодня|бүгін)\b", text):
        return today, today
    if re.search(r"\b(?:завтра|ертең)\b", text):
        return today + timedelta(days=1), today + timedelta(days=1)
    numeric = re.search(r"\b(\d{1,2})\.(\d{1,2})(?:\.(\d{4}))?\b", text)
    if numeric:
        d = date(int(numeric[3] or today.year), int(numeric[2]), int(numeric[1]))
        return d, d
    for month, labels in enumerate(MONTHS, 1):
        match = re.search(
            r"\b(?:(\d{1,2})\s*(?:по|–|-)\s*)?(\d{1,2})\s+(?:" + labels + r")\w*(?:\s+(\d{4}))?",
            text,
        )
        if match:
            year = int(match[3] or today.year)
            return date(year, month, int(match[1] or match[2])), date(year, month, int(match[2]))
    return None


def _intents(text: str) -> list[str]:
    return [name for name, pattern in ALIASES.items() if re.search(pattern, text)]


async def planner_intent(
    client: MyDocClient,
    ctx: RequestContext,
    text: str,
    language: str,
    *,
    previous: str | None = None,
) -> PlannerSuggestion | None:
    """Возвращает варианты только для просмотра. Собственно запись — отдельный POST пациента."""
    kk = language == "kk"
    text = text.casefold()
    if (
        previous
        and (GROUP.search(previous.casefold()) or len(_intents(previous.casefold())) >= 2)
        and not _intents(text)
        and re.match(r"^(?:на |с )?(?:\d|завтра|сегодня|ертең|бүгін)", text)
    ):
        text = previous.casefold() + " " + text
    selected = _intents(text)
    if len(selected) < 2 and not GROUP.search(text):
        return None
    if len(selected) < 2:
        return PlannerSuggestion(
            "Бір күнде қандай қызметтер қажет? Толық атауын жазыңыз."
            if kk
            else "Какие процедуры нужны за один приезд? Уточните названия услуг."
        )
    if not {"visits", "booking"}.issubset(ctx.features):
        return PlannerSuggestion(
            "Клиникаға хабарласыңыз."
            if kk
            else "Для планирования нужен доступ к визитам и записи. Обратитесь в клинику."
        )
    now = await client.planner_now(ctx)
    try:
        period = _dates(text, now.date())
        if not period or period[0] < now.date():
            raise ValueError
        deadline = UNTIL.search(text)
        finish = (
            time(int(deadline[1] or deadline[3]), int(deadline[2] or deadline[4] or 0))
            if deadline
            else None
        )
        earliest = re.search(r"\b(?:после|начиная с)\s+(\d{1,2})(?::(\d\d))?\b", text)
        start = time(int(earliest[1]), int(earliest[2] or 0)) if earliest else None
    except ValueError:
        return PlannerSuggestion(
            "Бір күнде қай күні келуге ыңғайлы? Күнін нақтылаңыз."
            if kk
            else "На какую дату подобрать все процедуры? Например, 22 декабря."
        )
    services = await client.patient_services(ctx, "")
    ids = []
    for wanted in selected:
        matches = [
            s.id
            for s in services
            if s.name.casefold() == wanted
            or (wanted == "терапевт" and s.specialty.casefold() == wanted)
        ]
        if len(matches) != 1:
            return PlannerSuggestion(
                "Қызметтерді нақтылаңыз немесе басқа филиалды таңдаңыз."
                if kk
                else "Уточните услуги в выбранном филиале или выберите другой филиал."
            )
        ids.append(matches[0])
    soft = bool(re.search(r"желательно|по возможности|мүмкін болса|болса жақсы", text))
    try:
        query = PlanQuery(
            service_ids=tuple(ids),
            date_from=period[0],
            date_to=period[1],
            morning_only=bool(re.search(r"утр(?:о|ом|а)|до обеда|таңертең|түске дейін", text)),
            earliest_start=start,
            preferred_end=finish if soft else None,
            latest_end=None if soft else finish,
            priority="price" if re.search(r"дешевле|арзан|бюджет", text) else "duration",
        )
    except ValidationError:
        return PlannerSuggestion(
            "Күні мен уақытын нақтылаңыз."
            if kk
            else "Уточните даты и границы времени. Поиск доступен на период до 31 дня."
        )
    result = await client.planner_search(ctx, query)
    if not result.plans:
        reply = (
            "Бір күнге ыңғайлы уақыт табылмады. Басқа күнді таңдаңыз."
            if kk
            else "Подходящего маршрута за один день нет. Измените даты или время."
        )
    else:
        reply = (
            "Қызметтер мен уақытты тексеріп, жоспарды растаңыз."
            if kk
            else "Проверьте названия услуг и время. Запись состоится после вашего подтверждения."
        )
    return PlannerSuggestion(reply, result)
