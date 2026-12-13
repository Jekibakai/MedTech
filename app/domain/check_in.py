"""Локальный разбор ответа для подбора времени и редактируемого черновика."""

import re
from typing import Literal


def preferred_time(text: str) -> Literal["morning", "afternoon"] | None:
    if re.search(r"после\s+(обеда|полудня)|во второй половине|түстен кейін", text, re.I):
        return "afternoon"
    if re.search(r"до\s+обеда|утром|с утра|таңертең|түске дейін", text, re.I):
        return "morning"
    return None


def question_draft(text: str) -> str | None:
    # Оставляем только слова пациента. При неоднозначности он может ввести вопрос сам.
    for sentence in reversed(re.split(r"(?<=[.!?])\s+|\n+", text)):
        match = re.search(
            r"\b(до какого|до какой|когда|в какой|в какие|какой срок|қандай|қай күн|қашан)\b",
            sentence,
            re.I,
        )
        if match:
            part = sentence[match.start() :].strip().rstrip(".!?")
            return (part[:1].upper() + part[1:] + "?")[:4000]
        if "?" in sentence or re.search(r"уточни|вопрос|спросить|сұра", sentence, re.I):
            return sentence.strip()
    return None
