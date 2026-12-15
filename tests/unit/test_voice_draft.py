"""6.1 · Черновик протокола по расшифровке: краткая сводка с проверкой по своим отрывкам."""

import pytest
from pydantic import ValidationError

from app.ai.guardrails import check_grounded
from app.domain import voice as v
from app.integrations.mydoc.fake.doctor import templates

THERAPIST = next(t for t in templates() if t["id"] == "therapist")
SEGMENTS = [
    v.Segment(start=42, end=46, text="Голова болит уже дня три"),
    v.Segment(start=190, end=194, text="и температура по вечерам до 38"),
    v.Segment(start=300, end=305, text="Аллергия на пенициллин есть"),
    v.Segment(start=400, end=410, text="Думаю, это ОРВИ, пейте больше жидкости"),
]


def grounded(text: str, sources: list[str]) -> bool:
    return not check_grounded(text, sources)


def proposal(field_id: str, summary: str, *indexes: int, conflict: bool = False) -> v.Proposal:
    return v.Proposal(
        field_id=field_id, summary=summary, segment_indexes=list(indexes), conflict=conflict
    )


def draft(*proposals: v.Proposal, segments=SEGMENTS) -> dict[str, v.DraftField]:
    made = v.make_draft(THERAPIST, segments, "a-1", list(proposals), grounded)
    return {f.id: f for f in made.fields}


def test_grounded_summary_keeps_sources_with_time():
    f = draft(proposal("complaints", "Головная боль три дня, температура по вечерам", 0, 1))
    assert f["complaints"].origin == "summary"
    assert f["complaints"].value == "Головная боль три дня, температура по вечерам"
    assert [s.start for s in f["complaints"].sources] == [42, 190]


def test_field_without_data_stays_empty_and_marked():
    f = draft(proposal("complaints", "Головная боль", 0))
    assert f["examination"].origin == "missing" and f["examination"].value is None
    assert f["examination"].sources == []


def test_number_from_another_segment_falls_back_to_quotes():
    # 38 есть в расшифровке, но не в отрывке-источнике поля.
    f = draft(proposal("complaints", "Головная боль, температура 38", 0))
    assert f["complaints"].origin == "transcript"
    assert f["complaints"].value == "Голова болит уже дня три"


def test_new_diagnosis_word_falls_back_to_quotes():
    f = draft(proposal("complaints", "Головная боль, пневмония", 0))
    assert f["complaints"].origin == "transcript"


def test_summary_only_for_complaints_and_duration():
    f = draft(proposal("allergies", "Аллергия на пенициллин", 2))
    assert f["allergies"].origin == "transcript"
    assert f["allergies"].value == "Аллергия на пенициллин есть"


def segment(text: str) -> list[v.Segment]:
    return [v.Segment(start=1, end=5, text=text)]


@pytest.mark.parametrize(
    ("source", "summary"),
    [
        # Отрицание и сторона переставлены — все слова есть в источнике.
        ("справа хрипов нет, слева хрипы", "слева хрипов нет, справа хрипы"),
        ("не принимает аспирин, болит голова", "принимает аспирин, болит голова"),
        ("болит правое колено, левое без изменений", "болит левое колено"),
        # Числа переставлены.
        ("температура 38, кашель 3 дня", "температура 3, кашель 38 дня"),
        # Диагноз через короткое слово источника и новые короткие слова.
        ("боль под коленом", "подагра"),
        ("кашель и слабость", "кашель, рак"),
        ("кашель и слабость", "кашель, ВИЧ"),
    ],
)
def test_meaning_changes_fall_back_to_source_text(source, summary):
    f = draft(proposal("complaints", summary, 0), segments=segment(source))
    assert f["complaints"].origin == "transcript" and f["complaints"].value == source


def test_doctor_decision_fields_are_never_filled_by_model():
    f = draft(proposal("conclusion", "ОРВИ", 3), proposal("recommendations", "Пить жидкость", 3))
    assert f["conclusion"].origin == "missing" and f["conclusion"].value is None
    assert f["recommendations"].origin == "missing"


@pytest.mark.parametrize("indexes", [[], [9]])
def test_bad_sources_leave_field_empty(indexes):
    f = draft(proposal("complaints", "Головная боль", *indexes))
    assert f["complaints"].origin == "missing" and f["complaints"].value is None


def test_model_conflict_shows_all_sources_without_value():
    f = draft(proposal("allergies", "Аллергия", 2, 3, conflict=True))
    assert f["allergies"].origin == "conflict" and f["allergies"].value is None
    assert len(f["allergies"].sources) == 2


def test_unknown_field_is_ignored():
    f = draft(proposal("diagnosis_icd", "J06", 3))
    assert "diagnosis_icd" not in f


def test_explicit_dictation_label_beats_model():
    segments = [*SEGMENTS, v.Segment(start=500, end=505, text="Жалобы: кашель")]
    f = draft(proposal("complaints", "Головная боль", 0), segments=segments)
    assert f["complaints"].value == "кашель" and f["complaints"].origin == "transcript"


def test_kazakh_summary_is_checked_the_same_way():
    kk = [v.Segment(start=5, end=9, text="Үш күннен бері басым ауырады")]
    f = draft(proposal("complaints", "Басым ауырады, үш күннен бері", 0), segments=kk)
    assert f["complaints"].origin == "summary"


def test_dictation_fills_only_target_field():
    made = v.make_dictation(THERAPIST, SEGMENTS[:2], "a-2", "conclusion")
    f = {x.id: x for x in made.fields}
    assert f["conclusion"].origin == "doctor"
    assert f["conclusion"].value == "Голова болит уже дня три и температура по вечерам до 38"
    assert all(x.value is None for k, x in f.items() if k != "conclusion")


def test_dictation_does_not_use_ai():
    with pytest.raises(ValidationError):
        v.DraftRequest(audio_id="a-1", field_id="conclusion", use_ai=True)


def test_labels_after_full_stop_and_several_in_one_segment():
    # Так Whisper вернул живую диктовку: метка с точкой, несколько меток в одном отрывке.
    segments = [
        v.Segment(start=0, end=4.8, text="Жалобы. Кашель и слабость. Продолжительность 5 дней."),
        v.Segment(start=5, end=9, text=" Заключение. ОРВИ, лёгкое течение."),
        v.Segment(start=9, end=13, text="Рекомендации. Обильное питье. Контроль через неделю."),
    ]
    f = draft(segments=segments)
    assert (f["complaints"].value, f["complaints"].origin) == ("Кашель и слабость", "transcript")
    assert f["duration"].value == "5 дней" and f["duration"].sources == segments[:1]
    assert f["conclusion"].value == "ОРВИ, лёгкое течение"
    assert f["recommendations"].value == "Обильное питье. Контроль через неделю"
    assert f["follow_up"].origin == "missing"


def test_label_word_inside_sentence_is_not_a_label():
    text = "Жалобы: боль после заключения, продолжительность не помнит"
    f = draft(segments=[v.Segment(start=1, end=5, text=text)])
    assert f["complaints"].value == "боль после заключения, продолжительность не помнит"
    assert f["duration"].origin == "missing" and f["conclusion"].origin == "missing"


@pytest.mark.parametrize("sep", [":", ",", " —", " -"])
def test_spoken_label_after_whisper_punctuation(sep):
    text = f"Заключение{sep} острая респираторная вирусная инфекция"
    f = draft(segments=[v.Segment(start=22, end=26, text=text)])
    assert f["conclusion"].origin == "transcript"
    assert f["conclusion"].value == "острая респираторная вирусная инфекция"
