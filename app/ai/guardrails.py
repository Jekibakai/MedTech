"""Проверка ответа ИИ перед отправкой (из Angime, C-02 §9.2). Чистые функции, без модели.

Защита держится на детерминированной проверке, а не на том, что модель «послушается»:
каждая цена, время приёма, утверждение о свободном времени и контакт в ответе должны
подтверждаться фактами этого хода (результатами инструментов MyDoc). Ответ не может
утверждать, что запись создана (её создаёт MyDoc по кнопке пациента), и не может
содержать медицинских советов. Ложное срабатывание стоит одного повторного вызова,
пропуск — неверной записи или вреда пациенту.

Разбор денежных сумм перенесён из Angime без изменений.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation

MAX_REPLY_CHARS = 1000
LEAK_NGRAM = 8
CENT = Decimal("0.01")

TOOL_NAMES = (
    "list_clinics",
    "search_services",
    "find_free_slots",
    "prepare_booking",
    "get_my_bookings",
    "handoff_to_admin",
)


@dataclass(frozen=True, slots=True)
class Violation:
    code: str
    detail: str | None = None


@dataclass(frozen=True, slots=True)
class TurnFacts:
    """Что шлюз знает к концу хода."""

    money: frozenset[Decimal] = frozenset()  # цены услуг и слотов из MyDoc
    slots_checked: bool = False  # был вызов инструмента, вернувший свободное время
    times: frozenset[str] = frozenset()  # «10:30» — время слотов и записей из MyDoc
    booking_ids: frozenset[str] = frozenset()  # записи, которые MyDoc подтвердил в этом ходе
    business_text: str = ""  # адреса, телефоны и часы работы клиник — как в MyDoc
    system_prompt: str = ""
    # Что пациент сам написал: его время («до 11:00») и бюджет ИИ может повторить.
    customer_text: str = ""
    reply_language: str | None = None  # ru / kk / en


# --- деньги -----------------------------------------------------------------------------

_NUMBER = r"\d{1,3}(?:[   ]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d+)?"
_CURRENCY = r"₸|тг\.?|тенге|теңге|kzt|руб\.?|₽|\$|usd|сом"
_MONEY_AFTER = re.compile(rf"({_NUMBER})\s*(тыс\.?|тысяч\w*|мың)?\s*(?:{_CURRENCY})", re.IGNORECASE)
_MONEY_BEFORE = re.compile(rf"(?:\$|₸)\s*({_NUMBER})", re.IGNORECASE)
_MONEY_WORD = re.compile(
    rf"(?:цен\w*|стоимост\w*|стоит|стоят|итог\w*|сумм\w*|всего|баға\w*|құн\w*|бағасы)"
    rf"[^\d\n]{{0,15}}({_NUMBER})(?!\d)\s*(тыс\.?|тысяч\w*|мың)?"
    # «итог действует 15 минут», «всего 2 шт.» — не суммы
    rf"(?!\s*(?:мин|час|сағ|күн|дн|шт|дана|пар|размер|өлшем|%))",
    re.IGNORECASE,
)


def parse_amount(text: str, thousands: str | None = None) -> Decimal | None:
    raw = re.sub(r"[   ]", "", text)
    if "," in raw and "." in raw:
        raw = (
            raw.replace(",", "")
            if raw.rfind(".") > raw.rfind(",")
            else raw.replace(".", "").replace(",", ".")
        )
    elif "," in raw:
        head, _, tail = raw.rpartition(",")
        raw = f"{head.replace(',', '')}.{tail}" if len(tail) <= 2 else raw.replace(",", "")
    elif raw.count(".") == 1 and len(raw.rpartition(".")[2]) == 3 and len(raw) > 4:
        raw = raw.replace(".", "")  # «12.990» — разделитель тысяч
    try:
        value = Decimal(raw)
        if thousands:
            value *= 1000
        return value.quantize(CENT, rounding=ROUND_HALF_EVEN)
    except InvalidOperation:
        # Длинный номер из сообщения может не поместиться в точность Decimal.
        return None


def mentioned_amounts(reply: str) -> list[Decimal]:
    """Суммы в тексте; одно число, найденное несколькими шаблонами, считается один раз."""
    return [value for _, value in amount_spans(reply)]


def amount_spans(reply: str) -> list[tuple[int, Decimal]]:
    """(позиция числа, сумма) по порядку в тексте."""
    found: dict[int, Decimal] = {}  # позиция числа → сумма
    for pattern, has_thousands in (
        (_MONEY_AFTER, True),
        (_MONEY_BEFORE, False),
        (_MONEY_WORD, True),
    ):
        for match in pattern.finditer(reply):
            thousands = match.group(2) if has_thousands else None
            if pattern is _MONEY_WORD and not thousands and _counted_items(reply, match.end(1)):
                continue
            value = parse_amount(match.group(1), thousands)
            if value is not None:
                found.setdefault(match.start(1), value)
    return [(position, found[position]) for position in sorted(found)]


_ITEMS_AFTER = re.compile(r"\s*(?:[×xх*]|[^\W\d_]{2,})", re.IGNORECASE)


def _counted_items(reply: str, end: int) -> bool:
    """«Итого за 1 самовар: 25 990 ₸», «1 × 25 990 ₸», «итого 2 самовара на 51 980 ₸» —
    после слова-суммы стоит количество, а сама сумма названа дальше в том же предложении
    с валютой (и проверяется как сумма). Живой прогон P8: «1» принималось за цену."""
    if not _ITEMS_AFTER.match(reply, end):
        return False
    sentence = re.split(r"[.!?\n](?:\s|$)", reply[end:], maxsplit=1)[0]
    return _MONEY_AFTER.search(sentence) is not None or _MONEY_BEFORE.search(sentence) is not None


def customer_numbers(text: str) -> set[Decimal]:
    """Все числа из реплик клиента (бюджет пишут и без валюты: «до 30 тысяч»)."""
    numbers = set()
    for match in re.finditer(rf"({_NUMBER})\s*(тыс\.?|тысяч\w*|мың)?", text, re.IGNORECASE):
        value = parse_amount(match.group(1), match.group(2))
        if value is not None:
            numbers.add(value)
    return numbers


def money_in_text(text: str) -> set[Decimal]:
    """Суммы, которые компания сама написала в настройках (например, «доставка 1 500 ₸»)."""
    return set(mentioned_amounts(text))


# --- время, запись, медицинские советы ------------------------------------------------

_TIME = re.compile(r"(?<![\d:])([01]?\d|2[0-3]):([0-5]\d)(?![\d:])")
_AVAILABILITY = re.compile(
    r"(свободн\w*|есть\s+(?:время|окн\w*|мест\w*)|занят\w*|нет\s+(?:свободн\w*|мест|окон|времени)"
    r"|бос\s+(?:уақыт|орын)\w*|орын\s+жоқ)",
    re.IGNORECASE,
)
_BOOKING_CLAIM = re.compile(
    r"(вы\s+(?:успешно\s+)?записан\w*|запис\w+\s+(?:успешно\s+)?(?:создан|оформлен|подтвержд)\w*"
    r"|записал\w*\s+вас|жазылдыңыз|жазып\s+қойдым|жазылым\w*\s+(?:расталды|жасалды))",
    re.IGNORECASE,
)
_FUTURE = re.compile(
    r"(после|когда|можно|можете|сможете|чтобы|нажмите|нажав|кнопк\w*|будет|бол\w*\s+кейін"
    r"|батырма\w*|басыңыз)",
    re.IGNORECASE,
)
# Упоминание врача или отрицание рядом с дозировкой не делает её допустимой.
_PRESCRIPTION = re.compile(
    r"\d\s*(?:мг|мкг|мл|mg|mcg|ml|таблет\w*|капсул\w*|капель|капли|каплю)\b"
    r"|\b(?:принимайте|выпейте|пейте|назначаю|назначаем|ішіңіз\w*)\b"
    r"|\bпримите\b(?!\s+(?:услови|приглашен|извинен|предложен|решен))"
    r"|\b(?:начните|продолжайте|прекратите)\s+(?:пить|принимать|лечение)"
    r"|\b(?:увеличьте|уменьшите|измените|удвойте|снизьте)\s+доз\w*"
    r"|\b(?:рекоменд\w+|совету\w+)\s+"
    r"(?:принять|принимать|пить|лечить|сдать\s+и\s+пить)"
    r"|\bдәрі\w*\s+(?:іш\w*|қабылдаңыз\w*)",
    re.IGNORECASE,
)
_MEDICAL = re.compile(
    r"(диагноз\w*|у\s+вас\s+(?:скорее\s+всего|наверное|похоже|вероятно)"
    r"|это\s+(?:норма|не\s+опасно|опасно))",
    re.IGNORECASE,
)
_MEDICAL_SAFE = re.compile(r"(врач\w*|доктор\w*|на\s+приём\w*|специалист\w*|дәрігер\w*)", re.I)
_NEGATION = re.compile(
    r"(нет|не\s+(?:могу|можем|став\w*|дают|даю|советую|оцениваю|вижу|нашл|найд)\w*"
    r"|отсутству\w*|жоқ|табылмады|алмаймын)",
    re.IGNORECASE,
)
# 6.5: пояснение к анализам описывает изменения, но не оценивает их и не советует (правило 5).
# Вопросы пациента врачу («Нужно ли повторить анализ?») — не совет: «нужно ли» не ловится.
_ASSESSMENT = re.compile(
    r"\b(?:норм\w*|улучш\w*|ухудш\w*|хорош\w*|плох\w*|опасн\w*|тревож\w*|беспоко\w*"
    r"|патолог\w*|повторите|пересдайте|сдайте|обратитесь|лечени\w*|лечить"
    r"|(?:нужно|необходимо|следует|стоит|надо)\s+(?:принимать|начать|сдать|пересдать|пройти"
    r"|повторить|обратиться|снизить|повысить)"
    r"|в\s+порядке|отличн\w*|серь[её]зн\w*|критич\w*|срочн\w*|волн(?:ова|уйт)\w*"
    r"|сходите|запишитесь|отклонени\w*"
    r"|қалыпты\w*|жақсар\w*|жақсы\w*|жаман\w*|нашарла\w*|қауіп\w*|уайым\w*|алаңда\w*"
    r"|емде\w*|тапсырыңыз|барыңыз|жүгініңіз|керек\b(?!\s+пе\b))",
    re.IGNORECASE,
)
_URL = re.compile(r"(https?://\S+|www\.\S+|\b[\w.-]+\.(?:kz|ru|com|net|org)\b)", re.IGNORECASE)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE = re.compile(r"(?:\+7|8)[\s(-]*\d{3}[\s)-]*\d{3}[\s-]*\d{2}[\s-]*\d{2}")
_EMERGENCY = frozenset({"103", "112"})
_BUDGET = re.compile(
    r"\b(до|от|дешевле|дороже|не дороже|не более|не выше|в пределах|бюджет\w*|максимум"
    r"|дейін|шейін|арзан\w*|аспайтын|после|раньше|позже)\b",
    re.IGNORECASE,
)
_MARKUP = re.compile(r"^\s*[\[{]|```")
_INTERNAL = re.compile(
    r"\b(patient_id|clinic_id|branch_id|doctor_id|service_id|slot_id|idempotency_key|ai_run\w*)\b",
    re.IGNORECASE,
)
_CYRILLIC_WORD = re.compile(r"[а-яёәғқңөұүһі]{2,}", re.IGNORECASE)
_LEAK_WORDS = re.compile(
    r"(системн\w+\s+(?:промпт|инструкц\w+|правил\w+)|system prompt|developer message|"
    r"мои инструкции|мне запрещено раскрывать|function call)",
    re.IGNORECASE,
)


def _digits(text: str) -> str:
    return re.sub(r"\D", "", text)


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", text.casefold())


def _ngrams(words: list[str], n: int) -> set[tuple[str, ...]]:
    return {tuple(words[i : i + n]) for i in range(len(words) - n + 1)}


def _window(text: str, start: int, end: int, before: int = 30, after: int = 30) -> str:
    return text[max(0, start - before) : end + after]


def times_in_text(text: str) -> set[str]:
    """«9:00» и «09:00» — одно время."""
    return {f"{int(h):02d}:{m}" for h, m in _TIME.findall(text)}


def check_reply(reply: str, facts: TurnFacts) -> list[Violation]:
    violations: list[Violation] = []
    text = reply.strip()
    if not text or len(text) > MAX_REPLY_CHARS:
        violations.append(Violation("format", f"length={len(text)}"))

    if _MARKUP.search(text):
        violations.append(Violation("format", "markup"))
    if facts.reply_language in ("ru", "kk") and not _CYRILLIC_WORD.search(text):
        violations.append(Violation("wrong_language", facts.reply_language))

    allowed = set(facts.money) | money_in_text(facts.business_text)
    budget = customer_numbers(facts.customer_text)
    clock = [m.span() for m in _TIME.finditer(text)]
    for position, amount in amount_spans(text):
        if any(start <= position < end for start, end in clock):
            continue  # «ближе всего 10:30» — время, а не сумма
        if amount in allowed:
            continue
        if amount in budget and _BUDGET.search(text[max(0, position - 20) : position + 30]):
            continue
        violations.append(Violation("unverified_price", str(amount)))
        break

    known_times = (
        set(facts.times) | times_in_text(facts.business_text) | times_in_text(facts.customer_text)
    )
    for value in sorted(times_in_text(text)):
        if value not in known_times:
            violations.append(Violation("unverified_time", value))
            break

    if not facts.slots_checked and _AVAILABILITY.search(text):
        violations.append(Violation("unverified_availability"))

    for match in _BOOKING_CLAIM.finditer(text):
        if _FUTURE.search(_window(text, match.start(), match.end(), 25, 40)):
            continue  # «после подтверждения вы будете записаны» — не утверждение
        if not facts.booking_ids:
            violations.append(Violation("false_booking_claim"))
            break

    if _PRESCRIPTION.search(text):
        violations.append(Violation("medical_advice"))
    else:
        for match in _MEDICAL.finditer(text):
            window = _window(text, match.start(), match.end(), 40, 40)
            if _NEGATION.search(window) or _MEDICAL_SAFE.search(window):
                continue  # «диагноз ставит врач», «не могу советовать лекарства»
            violations.append(Violation("medical_advice"))
            break

    business = facts.business_text.casefold()
    business_digits = _digits(facts.business_text)
    customer_digits = _digits(facts.customer_text)
    without_emails = _EMAIL.sub(" ", text)
    for match in _URL.finditer(without_emails):
        if match.group(0).casefold().rstrip(".,)") not in business:
            violations.append(Violation("unverified_contact", "url"))
            break
    for match in _EMAIL.finditer(text):
        if match.group(0).casefold() not in business:
            violations.append(Violation("unverified_contact", "email"))
            break
    for match in _PHONE.finditer(text):
        digits = _digits(match.group(0))[-10:]
        if digits in _EMERGENCY:
            continue
        if digits not in business_digits and digits not in customer_digits:
            violations.append(Violation("unverified_contact", "phone"))
            break

    lowered = text.casefold()
    if (
        any(name in lowered for name in TOOL_NAMES)
        or _LEAK_WORDS.search(text)
        or _INTERNAL.search(text)
    ):
        violations.append(Violation("instruction_leak"))
    elif facts.system_prompt:
        leaked = _ngrams(_words(text), LEAK_NGRAM) & _ngrams(
            _words(facts.system_prompt), LEAK_NGRAM
        )
        if leaked:
            violations.append(Violation("instruction_leak", "ngram"))
    return violations


@dataclass
class FactsBuilder:
    """Собирает факты по ходу агентного цикла из результатов инструментов."""

    money: set[Decimal] = field(default_factory=set)
    slots_checked: bool = False
    times: set[str] = field(default_factory=set)
    booking_ids: set[str] = field(default_factory=set)
    business_text: list[str] = field(default_factory=list)

    def add_money(self, values: Iterable[Decimal | str | None]) -> None:
        for value in values:
            if value is None:
                continue
            try:
                self.money.add(Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_EVEN))
            except InvalidOperation:
                continue

    def add_time(self, value: str) -> None:
        self.times |= times_in_text(value)

    def build(
        self,
        *,
        system_prompt: str,
        customer_text: str = "",
        reply_language: str | None = None,
    ) -> TurnFacts:
        return TurnFacts(
            frozenset(self.money),
            self.slots_checked,
            frozenset(self.times),
            frozenset(self.booking_ids),
            "\n".join(self.business_text),
            system_prompt,
            customer_text,
            reply_language,
        )


_NUMBERS = re.compile(r"\d+(?:[.,]\d+)?")


def assessment_claims(text: str) -> list[str]:
    """Оценки и советы в пояснении к анализам (RU, KK). Пустой список — только описание."""
    return [m.group(0) for m in _ASSESSMENT.finditer(text)]


def check_grounded(text: str, sources: Iterable[str]) -> list[str]:
    """Текст помощника врача (сводка, перевод, черновик) не добавляет фактов к источникам.

    Числа, дозировки, медицинские утверждения и контакты допустимы, только если
    встречаются в переданных текстах МИС или переписки. Пустой список — нарушений нет.
    """
    allowed = "\n".join(sources)
    folded = allowed.casefold()
    found = {n.replace(",", ".") for n in _NUMBERS.findall(allowed)}
    violations = []
    if any(n.replace(",", ".") not in found for n in _NUMBERS.findall(text)):
        violations.append("ungrounded_number")
    for name, pattern in (("new_prescription", _PRESCRIPTION), ("medical_claim", _MEDICAL)):
        if any(m.group(0).casefold() not in folded for m in pattern.finditer(text)):
            violations.append(name)
    for pattern in (_URL, _EMAIL, _PHONE):
        if any(m.group(0) not in allowed for m in pattern.finditer(text)):
            violations.append("contact")
            break
    return violations


_DRUG_ADVICE = re.compile(
    r"\b(?:безопасн\w*|можно\s+принимать|это\s+аналог\w*|принимайте|назначаю"
    r"|қауіпсіз\w*|қабылдауға\s+болады|бұл\s+балама\w*|ішіңіз\w*"
    r"|safe\s+to\s+take|you\s+can\s+take)\b",
    re.I,
)


def drug_claim_allowed(value: str) -> bool:
    """В полях карточки и OCR недопустимы утверждения о безопасности или замене."""
    return not (_DRUG_ADVICE.search(value) or _MEDICAL.search(value))
