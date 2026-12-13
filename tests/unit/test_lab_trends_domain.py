"""6.5: сопоставимость рядов и объяснение по правилам (ТЗ стр. 9)."""

from datetime import date

import pytest

from app.ai.guardrails import assessment_claims
from app.domain.lab_trends import (
    LabSeries,
    LabValue,
    amount,
    build_series,
    explain_rules,
    number,
    series_id,
)


def row(
    i,
    day,
    value="12",
    low="6",
    high="10",
    *,
    name="Показатель X",
    method="Метод A",
    unit="усл. ед.",
    clinic="arai",
):
    return LabValue(
        analysis_id=f"a{i}",
        date=date.fromisoformat(day),
        clinic_id=clinic,
        branch_id=f"{clinic}-center",
        name=name,
        method=method,
        unit=unit,
        value=value,
        low=low,
        high=high,
        document_id=f"doc-{i}",
    )


# Набор ТЗ: метод A — 14, 18, 15, 12; метод B — отдельно.
TZ = [
    row(1, "2026-08-10", "14", "6", "11"),
    row(2, "2026-10-20", "18", "6", "11"),
    row(3, "2026-11-20", "15", "6", "10"),
    row(4, "2026-12-22", "12", "6", "10"),
    row(5, "2026-12-08", "8", "5", "9", method="Метод B"),
]


def one(result):
    (series,) = result.series
    return series


def test_same_name_method_unit_after_normalization_is_one_series():
    rows = [row(1, "2026-11-01"), row(2, "2026-12-01", name="  показатель   x ", unit="УСЛ. ЕД.")]
    series = one(build_series(rows, "arai"))
    assert [p.analysis_id for p in series.points] == ["a1", "a2"]
    assert (series.name, series.method, series.unit) == ("Показатель X", "Метод A", "усл. ед.")


@pytest.mark.parametrize("change", [{"method": "Метод B"}, {"unit": "г/дл"}, {"name": "Y"}])
def test_other_method_or_unit_is_a_separate_series(change):
    result = build_series([row(1, "2026-11-01"), row(2, "2026-12-01", **change)], "arai")
    assert len(result.series) == 2 and not result.incomparable


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"method": " "}, "no_method"),
        ({"method": None}, "no_method"),
        ({"unit": ""}, "no_unit"),
        ({"value": "<5"}, "no_value"),
        ({"value": "отр."}, "no_value"),
        ({"low": None}, "no_range"),
        ({"high": "—"}, "no_range"),
        ({"low": "10", "high": "6"}, "bad_range"),
    ],
)
def test_unconfirmed_comparability_goes_separately(change, reason):
    result = build_series([row(1, "2026-11-01", **change)], "arai")
    assert result.series == []
    (item,) = result.incomparable
    assert item.reason == reason and item.document_id == "doc-1"


@pytest.mark.parametrize(
    ("value", "position"),
    [("6", "within"), ("10", "within"), ("10,0", "within"), ("10.1", "above"), ("5,9", "below")],
)
def test_position_uses_own_report_range_inclusive(value, position):
    (point,) = one(build_series([row(1, "2026-11-01", value)], "arai")).points
    assert point.position == position and point.value == value


def test_period_clinic_and_order():
    rows = [*TZ, row(9, "2026-12-01", clinic="samal")]
    result = build_series(rows, "arai", start=date(2026, 10, 1), end=date(2026, 12, 31))
    a, b = result.series
    assert [p.value for p in a.points] == ["18", "15", "12"]
    assert [p.value for p in b.points] == ["8"]
    assert build_series(rows, "arai", start=date(2027, 1, 1)).series == []
    assert [p.analysis_id for p in one(build_series(rows, "samal")).points] == ["a9"]


def test_series_id_is_stable_and_per_clinic():
    assert series_id("arai", "X", "A", "ед") == series_id("arai", " x ", "a", "ЕД")
    assert series_id("arai", "X", "A", "ед") != series_id("samal", "X", "A", "ед")
    assert len(series_id("arai", "X", "A", "ед")) == 16


def test_number_and_amount():
    assert number("0,8") == number("0.8")
    assert number("") is None and number(None) is None and number("1e3") is None
    assert amount(number("2.50"), "12.5") == "2.5"
    assert amount(number("3"), "12") == "3"
    assert amount(number("0.3"), "1,2") == "0,3"


def period(start="2026-10-01"):
    return one(build_series(TZ[:4], "arai", start=date.fromisoformat(start)))


def texts(series, language="ru"):
    return {s.kind: s.text for s in explain_rules(series, language)}


def test_tz_example_ru():
    result = texts(period())
    assert result["changed"] == (
        "За 3 измерения показатель снизился с 18 до 12 усл. ед. "
        "Последний результат на 3 усл. ед. ниже результата от 20 ноября."
    )
    assert result["report"] == (
        "В отчёте от 22 декабря указан диапазон от 6 до 10 усл. ед. "
        "Последний результат выше верхней границы на 2 усл. ед. "
        "Вне диапазона своего отчёта были и результаты от 20 октября, 20 ноября."
    )
    assert result["questions"].startswith("Как вы оцениваете изменение показателя")
    assert "Нужно ли повторить анализ и когда?" in result["questions"]


def test_tz_example_kk():
    result = texts(period(), "kk")
    assert "Көрсеткіш 3 өлшемде төмендеді" in result["changed"]
    assert "20 қараша күнгі нәтижеден 3 усл. ед. төмен" in result["changed"]
    assert "22 желтоқсан күнгі есепте 6–10 усл. ед. аралығы" in result["report"]
    assert "жоғарғы шектен 2 усл. ед. жоғары" in result["report"]


def test_single_point_equal_and_within():
    single = texts(period("2026-12-01"))
    assert single["changed"] == "В выбранном периоде одно измерение — сравнивать не с чем."
    assert single["questions"].startswith("Как вы оцениваете этот результат")
    flat = one(build_series([row(1, "2026-11-01", "8"), row(2, "2026-12-01", "8")], "arai"))
    result = texts(flat)
    assert "не изменился: 8 усл. ед." in result["changed"]
    assert "равен результату от 1 ноября" in result["changed"]
    assert result["report"].endswith("в пределах указанного диапазона.")
    assert "өзгерген жоқ" in texts(flat, "kk")["changed"]


def test_below_and_decimal_comma():
    rows = [row(1, "2026-11-01", "5,5"), row(2, "2026-12-01", "4,8", "5", "8")]
    result = texts(one(build_series(rows, "arai")))
    assert "снизился с 5,5 до 4,8" in result["changed"]
    assert "на 0,7 усл. ед. ниже" in result["changed"]
    assert "ниже нижней границы на 0,2 усл. ед." in result["report"]


@pytest.mark.parametrize("n", [2, 5, 11, 21, 22])
def test_plural(n):
    rows = [row(i, f"2026-{1 + i // 28:02d}-{1 + i % 28:02d}", str(i)) for i in range(n)]
    changed = texts(one(build_series(rows, "arai")))["changed"]
    word = {2: "измерения", 5: "измерений", 11: "измерений", 21: "измерение", 22: "измерения"}
    assert changed.startswith(f"За {n} {word[n]} показатель повысился")


@pytest.mark.parametrize("language", ["ru", "kk"])
def test_rule_texts_have_no_assessment(language):
    for series in (period(), period("2026-12-01")):
        for section in explain_rules(series, language):
            assert assessment_claims(section.text) == [], section.text


def test_empty_series_is_not_explained():
    with pytest.raises(IndexError):
        explain_rules(LabSeries(id="x", name="X", method="A", unit="", points=[]), "ru")


def test_swing_is_not_reported_as_no_change():
    rows = [row(1, "2026-10-01", "5"), row(2, "2026-11-01", "20"), row(3, "2026-12-01", "5")]
    result = texts(one(build_series(rows, "arai")))["changed"]
    assert "не изменился" not in result
    assert "первый и последний результаты равны: 5 усл. ед." in result
    assert "значения были от 5 до 20 усл. ед." in result
    kk = texts(one(build_series(rows, "arai")), "kk")["changed"]
    assert "өзгерген жоқ" not in kk and "5 мен 20 усл. ед. аралығында" in kk


def test_year_is_shown_when_points_span_years():
    rows = [row(1, "2025-12-01", "9"), row(2, "2026-03-05", "8")]
    result = texts(one(build_series(rows, "arai")))
    assert "от 1 декабря 2025" in result["changed"]
    assert "В отчёте от 5 марта 2026" in result["report"]
    assert "2025 ж. 1 желтоқсан" in texts(one(build_series(rows, "arai")), "kk")["changed"]
    assert "2026" not in texts(period())["report"]


def test_decimal_comma_comes_from_any_number_of_the_report():
    rows = [row(1, "2026-11-01", "6", "2", "5,5")]
    assert (
        "выше верхней границы на 0,5 усл. ед." in texts(one(build_series(rows, "arai")))["report"]
    )
