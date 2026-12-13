"""W02. Вымышленные данные источника и расчёт корзины в одном филиале.

В журнале проверок остаются ссылки на версии, без файлов и их содержимого.
В пилоте чтение этих данных и пересчёт корзины потребуют методов МИС.
"""

from dataclasses import dataclass, replace
from datetime import datetime


@dataclass(frozen=True)
class Line:
    id: str
    code: str
    method: str
    material: str
    price: int | None
    paid: int = 0
    new_only: bool = False
    after: str | None = None
    lab: str = "Арай"


@dataclass(frozen=True)
class Result:
    id: str
    code: str | None
    method: str
    material: str
    collected: str
    result: str
    lab: str = "Арай"
    version: int = 1
    published: bool = True
    owner: str = "aliya"
    branch: str = "arai-center"


LINES = (
    Line("blood", "CBC", "HMX", "EDTA", 4500),
    Line("glucose", "GLU", "HK", "PLASMA", 5000),
    Line("panel", "BIO", "IFCC", "SERUM", 15500, new_only=True),
)

CBC = Result("lab-1", "CBC", "HMX", "EDTA", "2026-12-08T09:15:00+05:00", "132 г/л")
GLU = Result("lab-2", "GLU", "HK", "PLASMA", "2026-12-08T09:15:00+05:00", "5,2 ммоль/л")
RESULTS = (
    CBC,
    GLU,
    replace(GLU, id="lab-3", method="GOD", result="5,3 ммоль/л"),
    replace(CBC, id="lab-4", code=None),
)


def compare(line: Line, result: Result) -> str:
    """Сопоставимость метаданных не означает пригодность результата."""
    if line.new_only:
        return "new_only"
    if line.after and datetime.fromisoformat(result.collected) <= datetime.fromisoformat(
        line.after
    ):
        return "too_early"
    if not result.code:
        return "manual"
    for field in ("code", "material", "method", "lab"):
        if getattr(result, field) != getattr(line, field):
            return field
    return "candidate"


def quote(lines: tuple[Line, ...], accepted: set[str]) -> int | None:
    """Демо-прайс без скидок. Оплаченную строку автоматически не отменяем."""
    total = 0
    for line in lines:
        if line.price is None:
            return None
        if line.id not in accepted or line.paid:
            total += max(0, line.price - line.paid)
    return total
