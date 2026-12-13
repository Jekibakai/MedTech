"""6.4: анкета пациента и сводка для врача — чистая логика без МИС и сети."""

import pytest
from pydantic import ValidationError

from app.domain.intake import (
    IntakeAnswers,
    IntakeInput,
    Rephrasing,
    apply_rephrasing,
    build_summary,
    paraphrase_safe,
)

FILES = [("upload-1", "Анализ крови"), ("upload-2", "Файл пациента")]


def answers(**kw) -> IntakeAnswers:
    base = {"goal": "Обсудить анализы"}
    return IntakeAnswers(**(base | kw))


def by_section(summary):
    result = {}
    for item in summary.items:
        result.setdefault(item.section, []).append(item)
    return result


def always_safe(text: str, source: str) -> bool:
    return True


def test_empty_answers_are_marked_missing():
    summary = build_summary(answers(), [])
    assert summary.origin == "rules"
    assert summary.missing == ["complaints", "medications", "allergies"]
    assert [(i.section, i.text) for i in summary.items] == [("goal", "Обсудить анализы")]


def test_none_differs_from_not_stated():
    summary = build_summary(answers(no_allergies=True, medications="Метформин 500 мг"), [])
    sections = by_section(summary)
    assert sections["allergies"][0].stated_none and sections["allergies"][0].text == ""
    assert sections["medications"][0].text == "Метформин 500 мг"
    assert "allergies" not in summary.missing and "medications" not in summary.missing


def test_every_item_points_to_its_source():
    summary = build_summary(
        answers(
            complaints="Слабость по утрам. Головокружение\nПлохой сон. Сухость во рту",
            questions="Нужно ли пересдать анализ?\nМожно ли заниматься спортом?",
        ),
        FILES,
    )
    sections = by_section(summary)
    # Жалобы — каждая строка целиком, без обрезки и отбора.
    assert [i.text for i in sections["complaints"]] == [
        "Слабость по утрам. Головокружение",
        "Плохой сон. Сухость во рту",
    ]
    assert len(sections["questions"]) == 2
    assert [(i.document_id, i.text) for i in sections["attachments"]] == FILES
    assert all(i.document_id is None for i in summary.items if i.section != "attachments")


def test_long_complaint_is_kept_whole():
    text = "Кашель. " * 200 + "Вчера кровь в мокроте"
    summary = build_summary(answers(complaints=text[:2000]), [])
    (item,) = by_section(summary)["complaints"]
    assert item.text == text[:2000].strip()


@pytest.mark.parametrize(
    "bad",
    [
        {"goal": ""},
        {"goal": "x" * 301},
        {"complaints": "x" * 2001},
        {"no_allergies": True, "allergies": "Пенициллин"},
        {"no_medications": True, "medications": "Аспирин"},
        {"attachment_ids": ["upload-1", "upload-1"]},
        {"attachment_ids": [f"upload-{i}" for i in range(11)]},
        {"unknown": "поле"},
        {"ai_consent": "yes"},
    ],
)
def test_input_limits(bad):
    with pytest.raises(ValidationError):
        IntakeInput(**({"expected_version": 0, "goal": "Консультация"} | bad))


def test_rephrasing_replaces_only_checked_sections():
    data = answers(
        complaints="Третий день болит горло, температура 38",
        questions="Нужен ли больничный?",
        allergies="Пенициллин",
    )
    rules = build_summary(data, [])
    proposals = [
        Rephrasing(section="goal", text="Плановая консультация"),
        Rephrasing(section="complaints", text="Боль в горле"),
        Rephrasing(section="questions", text="Спрашивает о больничном и антибиотиках"),
        Rephrasing(section="allergies", text="Аллергия неизвестна"),
    ]

    def safe(text: str, source: str) -> bool:
        return "антибиотик" not in text

    summary = apply_rephrasing(rules, data, proposals, safe)
    sections = by_section(summary)
    assert summary.origin == "ai"
    assert [i.text for i in sections["goal"]] == ["Плановая консультация"]
    assert sections["goal"][0].rephrased
    # Жалобы модели не доверяем никогда — дословно.
    assert [i.text for i in sections["complaints"]] == [data.complaints]
    # Не прошло проверку — остаётся текст правил.
    assert [i.text for i in sections["questions"]] == ["Нужен ли больничный?"]
    assert not sections["questions"][0].rephrased
    # Аллергии модели не доверяем никогда.
    assert [i.text for i in sections["allergies"]] == ["Пенициллин"]
    assert summary.missing == rules.missing


def test_rephrasing_never_fills_missing_section():
    data = answers()
    rules = build_summary(data, [])
    summary = apply_rephrasing(
        rules, data, [Rephrasing(section="questions", text="Головная боль")], always_safe
    )
    assert summary == rules


def test_nothing_accepted_keeps_rules_origin():
    data = answers(complaints="Кашель")
    rules = build_summary(data, [])
    summary = apply_rephrasing(rules, data, [], always_safe)
    assert summary.origin == "rules" and summary == rules


def test_rephrasing_needs_one_line_per_source_line():
    data = answers(questions="Нужно ли пересдать анализ?\nМожно ли заниматься спортом?")
    rules = build_summary(data, [])
    one = [Rephrasing(section="questions", text="пересдать анализ")]
    assert apply_rephrasing(rules, data, one, always_safe) == rules


@pytest.mark.parametrize(
    ("text", "source", "ok"),
    [
        ("пересдать ли анализ нужно", "Нужно ли пересдать анализ?", True),
        ("пересдать анализ", "Нужно ли пересдать анализ?", False),  # потеряно «нужно»
        ("обсудить результаты анализов", "Хочу обсудить результаты анализов", True),
        ("обсудить анализы", "Хочу обсудить результаты анализов", False),  # новое слово
        ("боль голова", "болит голова", False),  # другая форма слова
        ("можно ли спортом", "Нельзя ли заниматься спортом?", False),  # отрицание
        ("басым ауыр", "басым ауырмайды", False),  # отрицание в казахском глаголе
        ("спортом заниматься", "заниматься спортом 3 раза", False),  # цифры
        ("правый бок", "правый бок", False),  # сторона тела — только дословно
    ],
)
def test_paraphrase_safe(text, source, ok):
    assert paraphrase_safe(text, source) is ok
