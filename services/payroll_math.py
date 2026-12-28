"""Exact payroll arithmetic for B2B manager KPI.

Reference: the accepted October workbook (sheet «Расчетка»). Excel keeps every
cell unrounded and rounds only the displayed value, so this module works in
``Decimal`` and rounds half-up only when a value is shown or paid.
Per-KPI results are stored twice: ``bonus`` (rounded, for display) and
``bonus_exact`` (unrounded, used for totals).
"""

from decimal import Decimal

from directions.b2b.config import (
    CYCLE_MAX_RATIO,
    CYCLE_MIN_RATIO,
    LUKOIL_MAX_BONUS,
    OTHER_KPI_MAX_RATIO,
    OTHER_KPI_MIN_RATIO,
)
from services.rounding import round_half_up

ZERO = Decimal(0)


def dec(value) -> Decimal:
    """Decimal from a number the way Excel reads it (shortest decimal form)."""
    if value is None:
        return ZERO
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def clamp(value: Decimal, low, high) -> Decimal:
    return max(dec(low), min(dec(high), value))


def profit_bonus(income, percent) -> Decimal:
    return dec(income) * dec(percent)


def plan_fact_bonus(plan, fact, base) -> Decimal:
    """ZIC: fact / plan * base, no cap. An empty plan gives no bonus."""
    plan = dec(plan)
    if plan == 0:
        return ZERO
    return dec(fact) / plan * dec(base)


def lukoil_rate(kg) -> int:
    """Rate per kg: 0–499 → 0; 500–1999 → 5; 2000–4999 → 8; from 5000 → 10.

    Ranges are half-open (``от … до …``), so fractional volumes such as 4999.5
    belong to the 8 ₽/kg tier. The October workbook has a hole at
    4999 < kg < 5000 (its formula pays 0 there); the owner confirmed that this
    is a formula defect and that the ranges must be contiguous.
    """
    kg = dec(kg)
    if kg >= 5000:
        return 10
    if kg >= 2000:
        return 8
    if kg >= 500:
        return 5
    return 0


def lukoil_bonus(kg) -> Decimal:
    bonus = dec(kg) * lukoil_rate(kg)
    return min(bonus, dec(LUKOIL_MAX_BONUS))


def special_products_ratio(items) -> Decimal:
    """Reference «Спец. продукты»!G9; items are (plan, fact, weight_percent).

    Sum of fact/plan * weight (empty plan counts as 0); above 120% — 120%;
    below 50% — 0; otherwise the actual coefficient.
    """
    total = ZERO
    for plan, fact, weight in items:
        plan = dec(plan)
        if plan != 0:
            total += dec(fact) / plan * dec(weight) / 100
    if total > dec(OTHER_KPI_MAX_RATIO):
        return dec(OTHER_KPI_MAX_RATIO)
    if total < dec(OTHER_KPI_MIN_RATIO):
        return ZERO
    return total


def cycle_ratio(plan, fact):
    """Return (plan/fact, ratio limited to 30–120%). No plan or fact — (0, 0)."""
    plan, fact = dec(plan), dec(fact)
    if plan <= 0 or fact <= 0:
        return ZERO, ZERO
    ratio = plan / fact
    return ratio, clamp(ratio, CYCLE_MIN_RATIO, CYCLE_MAX_RATIO)


def money_product(left, right) -> Decimal:
    return dec(left) * dec(right)


def exact_amount(section: dict, key: str) -> Decimal:
    """Unrounded value of ``section[key]``.

    ``section[key + "_exact"]`` is used only while it still rounds to the stored
    ``section[key]``; after a manual edit of the rounded value the edit wins.
    """
    value = section.get(key)
    exact = section.get(f"{key}_exact")
    if exact is not None and value is not None and round_half_up(exact) == round_half_up(value):
        return dec(exact)
    return dec(value)


def additional_total_exact(items) -> Decimal:
    return sum((dec(item.get("amount")) for item in items), ZERO)


def manager_totals(profit, brand, debt, cycle, timesheet, additional_total) -> dict:
    """Premium and total pay, as in the reference cells H12, H20 and H19."""
    premium = (
        exact_amount(profit, "bonus")
        + exact_amount(brand, "zic_bonus_total")
        + exact_amount(brand, "lukoil_bonus")
        + exact_amount(brand, "other_bonus_total")
        + exact_amount(cycle, "bonus")
        + dec(additional_total)
        - dec(debt["responsibility"])
    )
    salary = exact_amount(timesheet, "salary")
    return {
        "total_bonus": round_half_up(premium),
        "salary_total": round_half_up(premium + salary),
    }


def chief_special_ratio(total_ratio: Decimal) -> Decimal:
    """Руководитель, «Спец. продукты»!G8: выше 120% — 120%; ниже 50% — коэффициент 0,8."""
    if total_ratio > dec(OTHER_KPI_MAX_RATIO):
        return dec(OTHER_KPI_MAX_RATIO)
    if total_ratio < dec(OTHER_KPI_MIN_RATIO):
        return total_ratio * dec("0.8")
    return total_ratio


def chief_totals(kpi, cycle, zic, other, lukoil, key_clients, debt, timesheet, additional_total) -> dict:
    """Премия и общая сумма руководителя (ячейки H12, H20 и H19 расчётки)."""
    premium = (
        exact_amount(kpi, "bonus")
        + exact_amount(cycle, "bonus")
        + exact_amount(zic, "bonus")
        + exact_amount(other, "bonus")
        + exact_amount(lukoil, "bonus")
        + exact_amount(key_clients, "bonus")
        + dec(additional_total)
        - dec(debt["responsibility"])
    )
    salary = exact_amount(timesheet, "salary")
    return {
        "total_bonus": round_half_up(premium),
        "salary_total": round_half_up(premium + salary),
    }
