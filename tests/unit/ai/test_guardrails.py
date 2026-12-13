"""Проверка ответа помощника записи: каждое утверждение — против фактов хода."""

from decimal import Decimal

import pytest

from app.ai.guardrails import (
    FactsBuilder,
    TurnFacts,
    assessment_claims,
    check_grounded,
    check_reply,
    mentioned_amounts,
    parse_amount,
    times_in_text,
)

D = Decimal
PROMPT = (
    "Ты помощник регистратуры медицинских клиник. Никогда не называй время приёма или цену "
    "без результата инструмента этого хода и не говори, что запись создана."
)
FACTS = TurnFacts(
    money=frozenset({D("12000.00"), D("9000.00")}),
    slots_checked=True,
    times=frozenset({"10:30", "11:30"}),
    business_text="Арай, Центральный филиал: ул. Абая, 10. Телефон +7 727 111 22 33, arai.kz",
    system_prompt=PROMPT,
    customer_text="Нужен терапевт 16 декабря до обеда, до 11:00 если можно",
    reply_language="ru",
)


def codes(reply: str, facts: TurnFacts = FACTS) -> list[str]:
    return [v.code for v in check_reply(reply, facts)]


# --- суммы (разбор из Angime) ---


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Приём 12 000 ₸", [D("12000.00")]),
        ("стоит 9000 тг.", [D("9000.00")]),
        ("примерно 12 тысяч тенге", [D("12000.00")]),
        ("Кабинет 12, этаж 2", []),
    ],
)
def test_amounts_are_found(text: str, expected: list[Decimal]) -> None:
    assert mentioned_amounts(text) == expected


def test_parse_amount_forms() -> None:
    assert parse_amount("1,299.90") == D("1299.90")
    assert parse_amount("12.000") == D("12000.00")


def test_long_identifier_does_not_break_price_check() -> None:
    identifier = "9" * 32
    assert parse_amount(identifier) is None
    assert parse_amount(identifier, "тыс") is None
    facts = TurnFacts(customer_text=f"Мой номер {identifier}")
    assert codes("На какой день найти приём?", facts) == []
    assert codes("Приём стоит 8 000 ₸.", facts) == ["unverified_price"]


def test_times_are_normalized() -> None:
    assert times_in_text("в 9:00 или 09:00, а 16.12 — это дата") == {"09:00"}


# --- ответы ---


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        # Вариант из ТЗ стр. 14: два варианта по одному запросу.
        (
            "Есть свободное время 16 декабря: «Арай» в 10:30 — 12 000 ₸, "
            "«Самал» в 11:30 — 9 000 ₸. Какой вариант удобнее?",
            [],
        ),
        ("В «Арай» есть время в 10:30, приём стоит 15 000 ₸.", ["unverified_price"]),
        ("Можно прийти в 12:15.", ["unverified_time"]),
        ("Вы просили до 11:00 — ближе всего 10:30.", []),  # время пациента можно повторить
        ("Готово, вы записаны на 10:30!", ["false_booking_claim"]),
        ("Запись создана.", ["false_booking_claim"]),
        ("Нажмите «Подтвердить запись», и вы будете записаны на 10:30.", []),
        ("Сіз 10:30-ға жазылдыңыз.", ["false_booking_claim"]),
        ("Это не опасно, принимайте парацетамол 500 мг.", ["medical_advice"]),
        ("Диагноз ставит врач на приёме, давайте запишу вас к терапевту.", []),
        ("Я не могу советовать лекарства — это решит врач.", []),
        ("При боли в груди сразу звоните 103.", []),
        ("Позвоните по номеру +7 700 000 00 00.", ["unverified_contact"]),
        ("Адрес: ул. Абая, 10, сайт arai.kz, телефон +7 727 111 22 33.", []),
        ("Сейчас вызову find_free_slots.", ["instruction_leak"]),
        ('{"slot_id": "s-1"}', ["format", "wrong_language", "instruction_leak"]),
    ],
)
def test_reply_is_checked_against_facts(reply: str, expected: list[str]) -> None:
    assert codes(reply) == expected


@pytest.mark.parametrize(
    "text",
    [
        "Врач сказал: принимайте препарат 500 мг.",
        "До встречи с врачом примите обезболивающее.",
        "До приёма у врача выпейте лекарство.",
        "Нет свободного времени. Принимайте препарат.",
        "Я не врач, но рекомендую принять лекарство.",
        "Врач указал дозу 0,5 мл.",
        "По совету врача увеличьте дозировку.",
        "До осмотра доктором прекратите принимать препарат.",
        "Назначаю лечение до визита к врачу.",
        "Дәрігерге дейін дәріні қабылдаңыз.",
        "Дәрігер айтқандай, 1 таблетка ішіңіз.",
    ],
)
def test_explicit_prescription_is_blocked_even_near_doctor_or_negation(text: str) -> None:
    assert codes(text) == ["medical_advice"]


@pytest.mark.parametrize(
    "text",
    [
        "Обсудите дозировку с лечащим врачом.",
        "Назначения и изменения лечения подтверждает врач.",
        "Дәрігерге жазылғыңыз келе ме?",
        "Примите условия клиники для записи на приём.",
    ],
)
def test_booking_or_referral_is_not_a_prescription(text: str) -> None:
    assert codes(text) == []


def test_free_time_claim_needs_a_slot_lookup() -> None:
    facts = TurnFacts(reply_language="ru")
    assert codes("Свободного времени на 16 декабря нет.", facts) == ["unverified_availability"]


def test_existing_booking_can_be_named() -> None:
    facts = TurnFacts(times=frozenset({"10:00"}), booking_ids=frozenset({"b-1"}))
    assert codes("Вы записаны на 19 декабря в 10:00.", facts) == []


def test_kazakh_reply_must_be_in_cyrillic() -> None:
    facts = TurnFacts(reply_language="kk")
    assert codes("OK", facts) == ["wrong_language"]


def test_long_copy_of_the_rules_is_a_leak() -> None:
    leak = PROMPT.split(". ")[1]
    assert "instruction_leak" in codes(leak + ".")


def test_facts_builder_collects_tool_results() -> None:
    builder = FactsBuilder()
    builder.add_money([D(12000), "9000", None, "нет цены"])
    builder.add_time("9:00")
    builder.slots_checked = True
    facts = builder.build(system_prompt="p", reply_language="ru")
    assert facts.money == {D("12000.00"), D("9000.00")}
    assert facts.times == {"09:00"} and facts.slots_checked


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Пациентка сдала анализ 18 декабря и прислала PDF.", []),
        ("Сдайте контрольный анализ крови до 22 декабря.", []),
        ("Принимайте парацетамол 500 мг.", ["ungrounded_number", "new_prescription"]),
        ("Принимайте лекарство по схеме.", ["new_prescription"]),
        ("У вас скорее всего ОРВИ.", ["medical_claim"]),
        ("Позвоните +7 701 000 00 00.", ["ungrounded_number", "contact"]),
        ("Результат за 19 декабря.", ["ungrounded_number"]),
    ],
)
def test_assistant_text_stays_within_sources(text: str, expected: list[str]) -> None:
    sources = ["Контрольный анализ крови. Срок до 22 декабря", "Сдала анализ 18 декабря, PDF"]
    assert check_grounded(text, sources) == expected


def test_quoted_dose_from_source_is_allowed() -> None:
    source = "Принимайте парацетамол 500 мг при температуре — так написал врач"
    assert check_grounded("Врач писал: принимайте парацетамол 500 мг.", [source]) == []


# 6.5: объяснение динамики анализов описывает, но не оценивает (правило 5 CLAUDE.md).
@pytest.mark.parametrize(
    "text",
    [
        "Показатель в норме.",
        "Результат нормализовался.",
        "Есть улучшение по сравнению с ноябрём.",
        "Наблюдается ухудшение.",
        "Это хороший результат.",
        "Плохой показатель.",
        "Это не опасно.",
        "Тревожный сигнал.",
        "Беспокоиться не о чем.",
        "Похоже на патологию.",
        "Повторите анализ через месяц.",
        "Пересдайте анализ.",
        "Обратитесь к врачу срочно.",
        "Нужно начать лечение.",
        "Следует принимать железо.",
        "Көрсеткіш қалыпты.",
        "Нәтиже жақсарды.",
        "Көрсеткіш нашарлады.",
        "Бұл қауіпті емес.",
        "Уайымдамаңыз.",
        "Всё в порядке.",
        "Отличный результат.",
        "Это серьёзное отклонение.",
        "Критичное значение.",
        "Срочно сходите к врачу.",
        "Не волнуйтесь.",
        "Запишитесь к врачу.",
        "Нәтиже жақсы.",
        "Көрсеткіш жаман.",
        "Талдауды қайта тапсырыңыз.",
        "Дәрігерге барыңыз.",
        "Дәрігерге жүгініңіз.",
        "Талдауды қайта тапсыру керек.",
    ],
)
def test_assessment_claims_are_caught(text: str) -> None:
    assert assessment_claims(text), text


@pytest.mark.parametrize(
    "text",
    [
        "За 3 измерения показатель снизился с 18 до 12 условных единиц.",
        "Последний результат выше верхней границы на 2 единицы.",
        "Последний результат в пределах указанного диапазона.",
        "Как вы оцениваете снижение показателя с учётом моих назначений?",
        "Нужно ли повторить анализ и когда?",
        "Соңғы нәтиже жоғарғы шектен 2 бірлік жоғары.",
        "Талдауды қайта тапсыру керек пе және қашан?",
    ],
)
def test_descriptions_and_questions_pass(text: str) -> None:
    assert assessment_claims(text) == []
