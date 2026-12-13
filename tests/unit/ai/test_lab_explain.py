"""6.5: проверка перефраза модели — факты в том же порядке, границы слов RU/KK."""

import pytest

from app.ai.lab_explain import facts, safe
from app.domain.lab_trends import LabSection

KK_RULE = LabSection(
    kind="changed",
    text="Көрсеткіш 3 өлшемде төмендеді: алғашқысы — 18 усл. ед., соңғысы — 12 усл. ед. "
    "Соңғы нәтиже 20 қараша күнгі нәтижеден 3 усл. ед. төмен.",
)


def test_facts_keep_order_and_word_boundaries():
    assert facts("снизился с 18 до 12, ниже на 3 от 20 ноября") == [
        "down", "18", "12", "lower", "3", "20", "m11",
    ]  # fmt: skip
    assert facts("төмендеді … төмен … төменгі шек … жоғарғы шек") == ["down", "lower"]
    assert facts("0,8 и 0.8") == ["0.8", "0.8"]


def test_kazakh_rephrase_keeps_directions():
    same = KK_RULE.text.replace("Көрсеткіш 3 өлшемде", "3 өлшемде көрсеткіш")
    assert safe(same, KK_RULE)


@pytest.mark.parametrize(
    "change",
    [
        ("төмендеді", "жоғарылады"),  # тренд перевёрнут
        ("нәтижеден 3 усл. ед. төмен", "нәтижеден 3 усл. ед. жоғары"),  # «ниже» → «выше»
        ("төмендеді", "төмен болды"),  # «снизился» подменён на «ниже»
        ("18 усл. ед., соңғысы — 12", "12 усл. ед., соңғысы — 18"),  # порядок чисел
    ],
)
def test_kazakh_direction_or_order_swap_is_rejected(change):
    assert not safe(KK_RULE.text.replace(*change), KK_RULE)
