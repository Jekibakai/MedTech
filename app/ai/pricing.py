"""Стоимость вызовов модели по таблице цен конфигурации (C-02 §8)."""

from collections.abc import Mapping
from decimal import ROUND_HALF_UP, Decimal

from app.ai.providers.base import Usage

MILLION = Decimal(1_000_000)
MICRO = Decimal("0.000001")


def price_for(
    model: str | None, table: Mapping[str, Mapping[str, Decimal]]
) -> Mapping[str, Decimal] | None:
    """Цена модели; провайдер может вернуть имя со снимком даты (`gpt-5.4-mini-2026-03-17`)."""
    if not model:
        return None
    if model in table:
        return table[model]
    candidates = [name for name in table if model.startswith(f"{name}-")]
    return table[max(candidates, key=len)] if candidates else None


def cost_usd(usage: Usage, price: Mapping[str, Decimal] | None) -> Decimal | None:
    """None — цена модели неизвестна (расход тогда виден только в токенах)."""
    if price is None:
        return None
    cached = min(usage.cached_input_tokens, usage.input_tokens)
    total = (
        Decimal(usage.input_tokens - cached) * Decimal(price["input"])
        + Decimal(cached) * Decimal(price.get("cached_input", price["input"]))
        + Decimal(usage.output_tokens) * Decimal(price["output"])  # рассуждение входит в выход
    ) / MILLION
    return total.quantize(MICRO, rounding=ROUND_HALF_UP)


def micro_usd(amount: Decimal | None) -> int:
    return int((amount or Decimal(0)) * MILLION)
