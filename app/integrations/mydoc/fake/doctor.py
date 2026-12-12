"""Дана может работать врачом только в «Арай»."""

from app.integrations.mydoc.models import Doctor

DOCTOR_PHONE = "+77000000002"
DOCTOR_FEATURES = ("schedule", "visit_status", "chart", "protocols")


def demo_doctors() -> list[Doctor]:
    return [
        Doctor("dana", "arai", "Дана Омарова", "терапевт", ("arai-center",)),
        Doctor("aidos", "samal", "Айдос Серикбаев", "терапевт", ("samal-main",)),
        Doctor("lab-arai", "arai", "Процедурный кабинет", "анализ", ("arai-center",)),
        Doctor("lab-samal", "samal", "Процедурный кабинет", "анализ", ("samal-main",)),
    ]
