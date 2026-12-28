"""Direction totals and salary calculation for the configured B2B chief."""

from directions.b2b.config import (
    CHIEF_CYCLE_BONUS_BASE,
    CHIEF_DEBT_THRESHOLD,
    CHIEF_EMPLOYEE,
    CHIEF_INCOME_WEIGHT,
    CHIEF_KEY_CLIENT_PROFIT_BONUS_PERCENT,
    CHIEF_OTHER_BONUS_BASE,
    CHIEF_OVERDUE_DEBT_PERCENT,
    CHIEF_PROFIT_BONUS_BASE,
    CHIEF_PROFIT_MAX_RATIO,
    CHIEF_PROFITABILITY_BASE_FRACTION,
    CHIEF_PROFITABILITY_BASE_PERCENT,
    CHIEF_PROFITABILITY_WEIGHT,
    CHIEF_SPECIAL_PRODUCT_WEIGHTS,
    CHIEF_ZIC_BONUS_BASE,
)
from services.payroll_math import chief_special_ratio, chief_totals, cycle_ratio, dec
from services.rounding import round_half_up


def _percent(ratio):
    return float(ratio * 100)


def calculate_chief(context, manager_reports):
    """Расчёт руководителя по принятой расчётке (октябрь): все KPI без промежуточных округлений."""
    profit = context["profit"].get_total()
    profit_kpi = context["brand"].get_kpi_row(CHIEF_EMPLOYEE, "B2B Прибыль")
    income_ratio = dec(profit_kpi["percent"]) / 100
    base_numerator, base_denominator = CHIEF_PROFITABILITY_BASE_FRACTION
    base_ratio = dec(base_numerator) / dec(base_denominator)
    sales = dec(profit["sales"])
    # рентабельность считается как доход / оборот, как в расчётке (а не по округлённой колонке отчёта)
    profitability_ratio = dec(profit["income"]) / sales if sales else dec(0)
    profitability_plan_ratio = profitability_ratio / base_ratio
    income_weighted = income_ratio * dec(CHIEF_INCOME_WEIGHT)
    profitability_weighted = profitability_plan_ratio * dec(CHIEF_PROFITABILITY_WEIGHT)
    raw_total = income_weighted + profitability_weighted
    total_ratio = min(raw_total, dec(CHIEF_PROFIT_MAX_RATIO))
    profit_bonus = total_ratio * CHIEF_PROFIT_BONUS_BASE
    profit_kpi["bonus_base"] = CHIEF_PROFIT_BONUS_BASE
    profit_kpi.update({
        "income_weight": CHIEF_INCOME_WEIGHT,
        "income_weighted_percent": round(_percent(income_weighted), 4),
        "profitability_base_percent": CHIEF_PROFITABILITY_BASE_PERCENT,
        "profitability_percent": round(_percent(profitability_plan_ratio), 4),
        "profitability_weight": CHIEF_PROFITABILITY_WEIGHT,
        "profitability_weighted_percent": round(_percent(profitability_weighted), 4),
        "total_percent": round(_percent(total_ratio), 4),
        "bonus": round_half_up(profit_bonus),
        "bonus_exact": float(profit_bonus),
    })

    cycle_count_plan = sum(item["cycle"]["plan_count"] for item in manager_reports)
    cycle_count_fact = sum(item["cycle"]["fact_count"] for item in manager_reports)
    # цикл руководителя: среднее арифметическое средних значений сотрудников (лист «Цикл сделки» расчётки)
    plans = [
        dec(item["cycle"]["plan_days_sum"]) / dec(item["cycle"]["plan_count"])
        for item in manager_reports if item["cycle"]["plan_count"]
    ]
    facts = [
        dec(item["cycle"]["fact_days_sum"]) / dec(item["cycle"]["fact_count"])
        for item in manager_reports if item["cycle"]["fact_count"]
    ]
    if not plans:
        raise ValueError(
            "Цикл сделки руководителя: нет данных о плановом цикле менеджеров — "
            "проверьте отчёт по циклу сделки."
        )
    plan = sum(plans, dec(0)) / len(plans)
    fact = sum(facts, dec(0)) / len(facts) if facts else dec(0)
    cycle_ratio_raw, cycle_ratio_applied = cycle_ratio(plan, fact)
    cycle_bonus = cycle_ratio_applied * CHIEF_CYCLE_BONUS_BASE
    cycle = {
        "plan": round_half_up(plan), "fact": round_half_up(fact),
        "ratio": round(float(cycle_ratio_raw), 4),
        "ratio_applied": round(float(cycle_ratio_applied), 4),
        "bonus_base": CHIEF_CYCLE_BONUS_BASE,
        "bonus": round_half_up(cycle_bonus), "bonus_exact": float(cycle_bonus),
        "plan_count": cycle_count_plan, "fact_count": cycle_count_fact,
    }

    zic = context["brand"].get_kpi_row(CHIEF_EMPLOYEE, "ZIC")
    zic_bonus = dec(zic["percent"]) / 100 * CHIEF_ZIC_BONUS_BASE
    zic["bonus_base"] = CHIEF_ZIC_BONUS_BASE
    zic["bonus"] = round_half_up(zic_bonus)
    zic["bonus_exact"] = float(zic_bonus)

    lukoil = {
        "calculation_enabled": False,
        "manager_items": [],
        "manager_bonus_total": 0.0,
        "coefficient": None,
        "bonus": 0.0,
    }

    key_clients_profit = {
        "bonus_percent": CHIEF_KEY_CLIENT_PROFIT_BONUS_PERCENT,
        "items": [{"client": "", "profit": None, "bonus": None}],
        "bonus": 0.0,
    }

    raw_other = []
    for item in context["brand"].get_employee_kpi(CHIEF_EMPLOYEE)["other"]:
        weight = CHIEF_SPECIAL_PRODUCT_WEIGHTS.get(item["brand"], 0)
        if weight <= 0:
            continue
        raw_other.append({
            **item,
            "weight": weight,
            "weighted_percent": item["percent"] * weight / 100,
        })
    other_ratio = sum(
        (dec(item["percent"]) * dec(item["weight"]) / 10000 for item in raw_other), dec(0)
    )
    ratio = chief_special_ratio(other_ratio)
    other_bonus = ratio * CHIEF_OTHER_BONUS_BASE
    other = {
        "items": raw_other, "percent": round(_percent(other_ratio), 2),
        "calculation_percent": round(_percent(ratio), 2),
        "bonus_base": CHIEF_OTHER_BONUS_BASE,
        "bonus": round_half_up(other_bonus), "bonus_exact": float(other_bonus),
    }

    debt = context["debt"].get_direction_data(CHIEF_DEBT_THRESHOLD)
    debt["threshold"] = CHIEF_DEBT_THRESHOLD
    debt["responsibility_percent"] = CHIEF_OVERDUE_DEBT_PERCENT
    debt["responsibility"] = float(dec(debt["total"]) * dec(CHIEF_OVERDUE_DEBT_PERCENT))
    timesheet = context["timesheet"].get_data(
        CHIEF_EMPLOYEE, context.get("hour_rates", {}).get(CHIEF_EMPLOYEE)
    )
    additional_payments = {
        "items": [
            {"description": "", "amount": None},
            {"description": "", "amount": None},
        ],
        "total": 0.0,
    }

    totals = chief_totals(
        profit_kpi, cycle, zic, other, lukoil, key_clients_profit,
        debt, timesheet, additional_payments["total"],
    )
    return {
        "report_type": "chief", "employee": CHIEF_EMPLOYEE,
        "profit": {**profit, "kpi": profit_kpi},
        "cycle": cycle, "zic": zic, "other": other, "debt": debt,
        "lukoil": lukoil,
        "key_clients_profit": key_clients_profit,
        "additional_payments": additional_payments,
        "timesheet": timesheet, "total_bonus": totals["total_bonus"],
        "salary_total": totals["salary_total"],
    }
