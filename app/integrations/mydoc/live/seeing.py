"""Осмотры MyDoc (``GET /patientseeing``) → текст заключения для пациента и врача.

Поле ``details[].data`` приходит в формате PHP ``serialize``. Каждый пункт группы —
массив ``[подпись, тип поля, варианты, id, флаги, значение]``; значение у ``textarea`` — HTML,
у ``numbers`` единица измерения лежит в «вариантах». Пустые пункты пропускаем: врач их
не заполнял, и придумывать значения нельзя (CLAUDE.md, правило 5).
"""

import html
import re
from typing import Any

_TAGS = re.compile(r"<[^>]+>")
_SPACES = re.compile(r"[ \t\xa0]+")


class PhpFormatError(ValueError):
    pass


def unserialize(text: str) -> Any:
    """Минимальный разбор PHP ``serialize``: ``a``, ``s``, ``i``, ``d``, ``b``, ``N``.

    Длина строки ``s:N`` указана в байтах UTF-8, поэтому разбираем байты.
    """
    data = text.encode()
    value, end = _parse(data, 0)
    if end != len(data):
        raise PhpFormatError("лишние данные после значения")
    return value


def _parse(data: bytes, pos: int) -> tuple[Any, int]:
    kind = data[pos : pos + 1]
    if kind == b"N":
        return None, pos + 2
    if kind in (b"i", b"d", b"b"):
        end = data.index(b";", pos)
        raw = data[pos + 2 : end].decode()
        if kind == b"i":
            return int(raw), end + 1
        if kind == b"d":
            return float(raw), end + 1
        return raw == "1", end + 1
    if kind == b"s":
        colon = data.index(b":", pos + 2)
        size = int(data[pos + 2 : colon])
        start = colon + 2  # после `:"`
        value = data[start : start + size].decode(errors="replace")
        return value, start + size + 2  # после `";`
    if kind == b"a":
        colon = data.index(b":", pos + 2)
        count = int(data[pos + 2 : colon])
        pos = colon + 2  # после `:{`
        items: dict[Any, Any] = {}
        for _ in range(count):
            key, pos = _parse(data, pos)
            items[key], pos = _parse(data, pos)
        return items, pos + 1  # после `}`
    raise PhpFormatError(f"неизвестный тип {kind!r}")


def clean(value: str) -> str:
    text = html.unescape(_TAGS.sub(" ", value))
    lines = (_SPACES.sub(" ", line).strip() for line in text.splitlines())
    return " ".join(line for line in lines if line)


def group_lines(raw: str) -> list[str]:
    """Пункты одной группы осмотра: «Подпись: значение»."""
    try:
        items = unserialize(raw)
    except (PhpFormatError, ValueError, IndexError):
        return []
    if not isinstance(items, dict):
        return []
    lines = []
    for item in items.values():
        if not isinstance(item, dict):
            continue
        label = clean(str(item.get(0) or ""))
        kind = str(item.get(1) or "")
        value = clean(str(item.get(5) or item.get(2) or ""))
        if kind == "numbers":
            unit = clean(str(item.get(2) or ""))
            value = f"{value} {unit}".strip() if value else ""
        if not value:
            continue
        lines.append(f"{label}: {value}" if label else value)
    return lines


def render(seeing: dict) -> list[tuple[str, list[str]]]:
    """Группы осмотра по порядку: (название группы, пункты)."""
    groups = sorted(seeing.get("details") or [], key=lambda d: d.get("group_num") or 0)
    result = []
    for group in groups:
        name = clean(str(group.get("group_name") or ""))
        lines = group_lines(str(group.get("data") or ""))
        if name or lines:
            result.append((name, lines))
    return result


def summary(seeing: dict) -> tuple[str | None, list[str]]:
    """Заключение и рекомендации, если в осмотре есть такие группы.

    Без группы «Заключение» берём название исследования и первые пункты — без выдумывания.
    """
    groups = render(seeing)
    conclusion: str | None = None
    recommendations: list[str] = []
    for name, lines in groups:
        low = name.casefold()
        if "заключ" in low and lines:
            conclusion = "; ".join(lines)
        elif "рекоменд" in low:
            recommendations.extend(lines)
    if conclusion is None and groups:
        title = groups[0][0]
        first = [line for _, lines in groups for line in lines][:3]
        text = "; ".join(first)
        conclusion = f"{title}. {text}".strip(". ") if title else text or None
    return conclusion, recommendations


def title(seeing: dict) -> str:
    groups = render(seeing)
    return groups[0][0] if groups and groups[0][0] else "Осмотр"


def document_text(seeing: dict, clinic: str, doctor: str, day: str) -> str:
    lines = [title(seeing), f"{clinic}, {day}", f"Врач: {doctor}", ""]
    for name, items in render(seeing):
        if not items:
            continue
        lines.append(name)
        lines.extend(f"  {item}" for item in items)
        lines.append("")
    lines.append("Источник: МИС MyDoc, осмотр в статусе «готов».")
    return "\n".join(lines).rstrip() + "\n"
