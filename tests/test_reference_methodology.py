"""Regression tests for the B2B manager methodology.

The expected numbers are derived independently (``Fraction`` arithmetic or by
hand) from the rules of the accepted reference workbook. All data is synthetic.
"""

import datetime as dt
from fractions import Fraction
from decimal import Decimal

import pandas as pd
import pytest
from reportlab.platypus import Paragraph, Table

import generators.pdf_generator as pdf_module
from directions.b2b import config
from parsers.brand_parser import BrandParser
from parsers.comm_parser import CommParser
from parsers.cycle_parser import CycleParser
from parsers.debt_parser import DebtParser
from parsers.profit_parser import ProfitParser
from parsers.timesheet_parser import TimesheetParser
from salary_web.snapshot_editor import _recalculate_totals
from services import payroll_math
from services.report_builder import build_employee_report
from services.rounding import format_money, round_half_up

EMPLOYEE = "Тестов Тест Тестович"


@pytest.fixture(autouse=True)
def employee_hour_rate(monkeypatch):
    """Ставка — обязательный входной параметр; для тестов задаётся явно."""
    monkeypatch.setitem(config.EMPLOYEE_HOUR_RATES, EMPLOYEE, 322.59)


def half_up(value: Fraction, places: int = 2) -> float:
    scale = 10 ** places
    scaled = value * scale
    rounded = int(scaled + Fraction(1, 2)) if scaled >= 0 else -int(-scaled + Fraction(1, 2))
    return rounded / scale


# --------------------------------------------------------------------------
# Synthetic source reports
# --------------------------------------------------------------------------

def brand_frame(zic=(2000, 1000), lukoil=0, polar=(1500, 0), vega=(3000, 0), gsk=(400, 0)):
    rows = [[EMPLOYEE] + [None] * 8]
    for name, (plan, fact) in (
        ("ZIC", zic), ("Лукойл", (1, lukoil)),
        ("В2В Полярная Звезда", polar), ("В2В VegaOil", vega), ("B2B GSK", gsk),
    ):
        rows.append([None, None, None, name, None, plan, None, fact, None])
    return pd.DataFrame(rows)


def kpi(**kwargs):
    return BrandParser(brand_frame(**kwargs)).get_employee_kpi(EMPLOYEE)


def cycle_frame(plan_days, fact_days, month_end=dt.datetime(2026, 1, 31)):
    rows = [[f">> Группа: {EMPLOYEE}", None, None], [">> Группа: Отгрузка и доставка", None, None]]
    for days in plan_days:
        start = dt.datetime(2025, 1, 1)
        rows.append(["сделка", start, start + dt.timedelta(days=days)])
    rows.append([">> Группа: Первичный контакт", None, None])
    for days in fact_days:
        rows.append(["сделка", month_end - dt.timedelta(days=days), None])
    return pd.DataFrame(rows, columns=["Сделки", "Дата первичного контакта", "Дата последнего изменения"])


def cycle(plan_days, fact_days):
    return CycleParser(cycle_frame(plan_days, fact_days)).get_cycle_data(EMPLOYEE, 2026, 1)


def full_report(income=100000, sales=1000000, debt=0, hours="168", brand=None, plan_days=(10,), fact_days=(10,), extras=()):
    profit = pd.DataFrame([
        ["Менеджер", "Сумма продажи", "Доход текущий", "Рентабельность текущая"],
        [EMPLOYEE, sales, income, 0.2],
        ["Итого", sales, income, 0.2],
    ])
    report = build_employee_report(
        EMPLOYEE,
        ProfitParser(profit),
        BrandParser(brand if brand is not None else brand_frame()),
        DebtParser(pd.DataFrame({"Менеджер": [EMPLOYEE], "Просрочено": [debt]})),
        CommParser(pd.DataFrame([[f">> Группа: {EMPLOYEE}"]])),
        CycleParser(cycle_frame(plan_days, fact_days)),
        TimesheetParser(pd.DataFrame([["Тестов Т.Т.", hours]])),
        2026, 1,
    )
    report["report_type"] = "manager"
    for index, amount in enumerate(extras):
        report["additional_payments"]["items"].insert(index, {"description": f"доплата {index}", "amount": amount})
    _recalculate_totals(report)
    return report


# --------------------------------------------------------------------------
# ЛУКОЙЛ
# --------------------------------------------------------------------------

@pytest.mark.parametrize("kg, rate, bonus", [
    (0, 0, 0),
    (499, 0, 0),
    (499.99, 0, 0),
    (500, 5, 2500),                 # ровно на пороге
    (500.01, 5, 2500.05),
    (1999, 5, 9995),
    (1999.99, 5, 9999.95),          # чуть ниже 2000
    (2000, 8, 16000),               # ровно на пороге
    (2000.01, 8, 16000.08),
    (4999, 8, 39992),               # верхняя граница диапазона 8 руб./кг
    (5000, 10, 50000),              # ровно на пороге, равно потолку
    (5000.01, 10, 50000),           # потолок 50 000
    (12345.67, 10, 50000),
])
def test_lukoil_tiers_and_cap_follow_reference(kg, rate, bonus):
    result = kpi(lukoil=kg)
    assert result["lukoil"]["rate"] == rate
    assert result["lukoil_bonus"] == bonus
    assert result["lukoil_bonus_exact"] == pytest.approx(bonus)


@pytest.mark.parametrize("kg, bonus", [
    (4999.01, 39992.08),
    (4999.5, 39996),
    (4999.99, 39999.92),
    (4999.996, 39999.97),   # округляется до 5000,00 в показе, но тариф берётся по значению
])
def test_lukoil_ranges_are_contiguous_below_5000(kg, bonus):
    """Дыру эталона (4999 < кг < 5000 давали 0) владелец признал ошибкой формулы."""
    result = kpi(lukoil=kg)
    assert result["lukoil"]["rate"] == 8
    assert result["lukoil_bonus"] == bonus


@pytest.mark.parametrize("kg", [499.99, 1999.99, 4999.99])
def test_lukoil_every_range_ends_exclusively_at_the_next_threshold(kg):
    rates = {499.99: 0, 1999.99: 5, 4999.99: 8}
    assert kpi(lukoil=kg)["lukoil"]["rate"] == rates[kg]


def test_lukoil_absent_in_report_gives_no_bonus():
    frame = brand_frame().drop(index=2).reset_index(drop=True)
    result = BrandParser(frame).get_employee_kpi(EMPLOYEE)
    assert result["lukoil"] is None and result["lukoil_bonus"] == 0


# --------------------------------------------------------------------------
# Спец. продукты
# --------------------------------------------------------------------------

def test_special_product_weights_are_23_50_27():
    items = kpi(polar=(1, 1), vega=(1, 1), gsk=(1, 1))["other"]
    assert {item["brand"]: item["weight"] for item in items} == {
        "В2В Полярная Звезда": 23.0, "В2В VegaOil": 50.0, "B2B GSK": 27.0,
    }
    assert sum(config.OTHER_KPI_WEIGHTS.values()) == 100


@pytest.mark.parametrize("vega_fact, expected", [
    (2999.99, 0),            # 49,99997% — чуть ниже порога
    (3000, 15000),           # ровно 50% — применяется фактический коэффициент
    (3000.01, 15000.05),     # чуть выше
])
def test_special_products_threshold_is_50_percent(vega_fact, expected):
    assert kpi(vega=(3000, vega_fact))["other_bonus_total"] == expected


def test_special_products_below_threshold_with_old_10_percent_rule_gives_zero():
    # 40% взвешенного выполнения: по прежнему порогу 10% была бы премия 12 000.
    assert kpi(vega=(3000, 2400))["other_bonus_total"] == 0


@pytest.mark.parametrize("polar, vega, gsk, ratio", [
    ((1500, 1500), (3000, 3000), (400, 400), Fraction(1)),
    ((1500, 3000), (3000, 6000), (400, 800), Fraction(12, 10)),       # 200% → потолок 120%
    ((1500, 1500), (3000, 3600), (400, 0), Fraction(23, 100) + Fraction(6, 10)),
    ((1500, 0), (3000, 0), (400, 450), Fraction(0)),                  # 30,375% < 50%
    ((0, 1000), (3000, 3000), (400, 0), Fraction(1, 2)),              # пустой план = 0 (IFERROR)
    ((1500, 1500), (0, 0), (400, 400), Fraction(1, 2)),               # 23% + 27% = 50%
])
def test_special_products_ratio_matches_reference_formula(polar, vega, gsk, ratio):
    result = kpi(polar=polar, vega=vega, gsk=gsk)
    assert result["other_bonus_total"] == half_up(30000 * ratio)


def test_special_products_unknown_brand_has_zero_weight():
    rows = brand_frame().values.tolist() + [[None, None, None, "Смазки OW", None, 1, None, 1, None]]
    frame = pd.DataFrame(rows)
    items = BrandParser(frame).get_employee_kpi(EMPLOYEE)["other"]
    assert [item["weight"] for item in items if item["brand"] == "Смазки OW"] == [0]


# --------------------------------------------------------------------------
# ZIC
# --------------------------------------------------------------------------

@pytest.mark.parametrize("plan, fact", [(2000, 0), (2000, 1575.64), (2000, 2000), (2000, 4000), (1500, 1111.11), (3, 2)])
def test_zic_is_plain_fact_to_plan_without_cap(plan, fact):
    expected = half_up(Fraction(str(fact)) / Fraction(str(plan)) * 40000)
    assert kpi(zic=(plan, fact))["zic_bonus_total"] == expected


def test_zic_empty_plan_gives_no_bonus_and_no_error():
    assert kpi(zic=(0, 500))["zic_bonus_total"] == 0


def test_zic_percent_uses_raw_values_not_values_rounded_to_cents():
    # факт 1000.004 / план 2000.004; по округлённым значениям вышло бы ровно 50%
    result = kpi(zic=(2000.004, 1000.004))["zic"][0]
    assert result["percent"] == pytest.approx(1000.004 / 2000.004 * 100)
    assert result["plan"] == 2000.0 and result["fact"] == 1000.0


# --------------------------------------------------------------------------
# Цикл сделки
# --------------------------------------------------------------------------

def test_cycle_ratio_is_limited_to_30_120_percent():
    base = 20000
    below = cycle([10], [34])          # 10 / 34 = 29,4% → 30%
    assert (below["ratio"], below["ratio_applied"], below["bonus"]) == (0.2941, 0.3, 6000)
    on_floor = cycle([3], [10])        # ровно 30%
    assert on_floor["bonus"] == 6000
    above_floor = cycle([31], [100])   # 31%
    assert above_floor["bonus"] == 6200
    inside = cycle([119], [100])       # 119%
    assert inside["bonus"] == 23800
    on_cap = cycle([12], [10])         # ровно 120%
    assert on_cap["bonus"] == 24000 == 1.2 * base
    above_cap = cycle([150], [100])    # 150% → 120%
    assert (above_cap["ratio"], above_cap["ratio_applied"], above_cap["bonus"]) == (1.5, 1.2, 24000)


def test_cycle_bonus_just_below_and_just_above_the_floor():
    # план 10 дн.; факт подбирается с точностью до 0,1 дня
    below = CycleParser(cycle_frame([10], [33] * 6 + [34] * 4)).get_cycle_data(EMPLOYEE, 2026, 1)    # факт 33,4
    on = CycleParser(cycle_frame([10], [33] * 7 + [34] * 3)).get_cycle_data(EMPLOYEE, 2026, 1)       # факт 33,3
    assert below["fact"] == 33.4 and below["bonus"] == 6000
    assert on["fact"] == 33.3 and on["bonus"] == round_half_up(10 / 33.3 * 20000)
    assert on["bonus"] > below["bonus"]


def test_cycle_without_plan_is_an_error_not_a_silent_zero():
    for fact in ([10], []):
        with pytest.raises(ValueError, match="нет плана"):
            cycle([], fact)


def test_cycle_without_active_deals_gives_no_bonus():
    assert cycle([10], [])["bonus"] == 0


def test_cycle_plan_and_fact_are_rounded_to_2_and_1_digits_before_the_ratio():
    result = cycle([10, 10, 11], [20, 20, 21])
    assert result["plan"] == 10.33 and result["fact"] == 20.3
    assert result["bonus"] == half_up(Fraction("10.33") / Fraction("20.3") * 20000)


# ---- границы групп сотрудников ------------------------------------------------

def to_frame(rows):
    return pd.DataFrame(rows, columns=["Сделки", "Дата первичного контакта", "Дата последнего изменения"])


def neighbour_rows(employee_header="Тестов Тест", neighbour_first=False):
    mine = [[f">> Группа: {employee_header}", None, None],
            [">> Группа: Отгрузка и доставка (1)", None, None], ["моя", dt.datetime(2025, 1, 1), dt.datetime(2025, 1, 11)],
            [">> Группа: Первичный контакт (1)", None, None], ["моя", dt.datetime(2026, 1, 21), None]]
    other = [[">> Группа: Другов Друг", None, None],
             [">> Группа: Отгрузка и доставка (1)", None, None], ["чужая", dt.datetime(2025, 1, 1), dt.datetime(2026, 1, 1)],
             [">> Группа: Первичный контакт (1)", None, None], ["чужая", dt.datetime(2025, 1, 1), None]]
    return other + mine if neighbour_first else mine + other


def neighbour_frame(employee_header="Тестов Тест", neighbour_first=False):
    return to_frame(neighbour_rows(employee_header, neighbour_first))


@pytest.mark.parametrize("neighbour_first", [False, True])
def test_neighbour_deals_are_not_counted(neighbour_first):
    result = CycleParser(neighbour_frame(neighbour_first=neighbour_first)).get_cycle_data(EMPLOYEE, 2026, 1)
    assert (result["plan_count"], result["fact_count"]) == (1, 1)
    assert (result["plan"], result["fact"]) == (10, 10)


def test_neighbour_group_in_between_two_sections_of_the_same_employee():
    frame = to_frame(neighbour_rows() + neighbour_rows()[:3])
    result = CycleParser(frame).get_cycle_data(EMPLOYEE, 2026, 1)
    assert result["plan_count"] == 2 and result["fact_count"] == 1


@pytest.mark.parametrize("header", [
    "Тестов Тест", "Тест Тестов", "ТЕСТОВ ТЕСТ", "тестов тест", "Тестов Тест Тестович (3)", "Тестов  Тест",
])
def test_employee_header_variants_are_recognised(header):
    result = CycleParser(neighbour_frame(employee_header=header)).get_cycle_data(EMPLOYEE, 2026, 1)
    assert (result["plan_count"], result["fact_count"]) == (1, 1)


def test_yo_and_ye_are_equivalent_in_names():
    frame = neighbour_frame(employee_header="Пётр Тестов")
    result = CycleParser(frame).get_cycle_data("Тестов Петр Петрович", 2026, 1)
    assert result["plan_count"] == 1


def test_similar_surname_does_not_match_as_substring():
    # «Тестовский Тестер» — другой человек; его сделки не принадлежат «Тестов Тест»
    with pytest.raises(ValueError, match="нет плана"):
        CycleParser(neighbour_frame(employee_header="Тестовский Тестер")).get_cycle_data(EMPLOYEE, 2026, 1)


def test_unknown_one_word_stage_stays_inside_employee_section_and_is_ignored():
    rows = neighbour_rows()
    extra = [[">> Группа: Новая (1)", None, None], ["новая", dt.datetime(2025, 1, 1), None]]
    frame = to_frame(rows[:3] + extra + rows[3:])
    result = CycleParser(frame).get_cycle_data(EMPLOYEE, 2026, 1)
    assert (result["plan_count"], result["fact_count"]) == (1, 1)


def test_known_non_calculated_stages_are_not_boundaries():
    rows = neighbour_rows()
    extra = [
        [">> Группа: Заключение договора (1)", None, None], ["договор", dt.datetime(2025, 1, 1), None],
        [">> Группа: Отказ (1)", None, None], ["отказ", dt.datetime(2025, 1, 1), None],
    ]
    frame = to_frame(rows[:3] + extra + rows[3:])
    result = CycleParser(frame).get_cycle_data(EMPLOYEE, 2026, 1)
    assert (result["plan_count"], result["fact_count"]) == (1, 1)


def test_stage_headers_outside_the_employee_section_do_not_count():
    frame = pd.DataFrame([
        [">> Группа: Отгрузка и доставка (1)", None, None], ["до", dt.datetime(2025, 1, 1), dt.datetime(2025, 3, 1)],
        [">> Группа: Новая (1)", None, None], ["до", dt.datetime(2025, 1, 1), None],
    ], columns=["Сделки", "Дата первичного контакта", "Дата последнего изменения"])
    with pytest.raises(ValueError, match="нет плана"):
        CycleParser(frame).get_cycle_data(EMPLOYEE, 2026, 1)


@pytest.mark.parametrize("name", ["", "Тестов", "   "])
def test_employee_name_with_less_than_two_words_is_an_error(name):
    with pytest.raises(ValueError, match="определить сотрудника"):
        CycleParser(neighbour_frame()).get_cycle_data(name, 2026, 1)


# --------------------------------------------------------------------------
# ПДЗ, прибыль, оклад
# --------------------------------------------------------------------------

def test_debt_responsibility_is_one_percent_without_rounding_before_the_total():
    frame = pd.DataFrame({"Менеджер": [EMPLOYEE] * 2, "Просрочено": [0.1, 0.2]})
    result = DebtParser(frame).get_data(EMPLOYEE)
    assert result["total"] == 0.3            # без артефакта 0.30000000000000004
    assert result["indicator"] == 0.003


def test_profit_bonus_keeps_the_half_kopeck_for_the_total():
    profit = ProfitParser(pd.DataFrame([
        ["Менеджер", "Сумма продажи", "Доход текущий", "Рентабельность текущая"],
        [EMPLOYEE, 1000, 1000.1, 0.2], ["Итого", 1000, 1000.1, 0.2],
    ]))
    result = profit.get_income(EMPLOYEE)
    assert result["bonus"] == 50.01 and result["bonus_exact"] == 50.005


def test_salary_half_kopeck_is_rounded_up_like_excel():
    # 172,5 ч × 322,59 = 55 646,775 ровно; float-округление Python дало бы 55 646,77.
    assert round(172.5 * 322.59, 2) == 55646.77
    result = TimesheetParser(pd.DataFrame([["Тестов Т.Т.", "172,5"]])).get_data(EMPLOYEE, 322.59)
    assert result["salary"] == 55646.78 and result["salary_exact"] == 55646.775
    assert result["hours"] == 172.5


@pytest.mark.parametrize("hours, expected", [("0", 0), ("0,01", 3.23), ("160", 51614.4), ("179,3", 57842.19)])
def test_salary_values(hours, expected):
    exact = Fraction(hours.replace(",", ".")) * Fraction("322.59")
    result = TimesheetParser(pd.DataFrame([["Тестов Т.Т.", hours]])).get_data(EMPLOYEE)
    assert result["salary"] == half_up(exact)


def test_individual_hour_rate_is_taken_from_the_employee_parameters(monkeypatch):
    parser = TimesheetParser(pd.DataFrame([["Тестов Т.Т.", "10"]]))
    assert parser.get_data(EMPLOYEE)["salary"] == 3225.9
    assert parser.get_data(EMPLOYEE)["hour_rate"] == 322.59
    monkeypatch.setitem(config.EMPLOYEE_HOUR_RATES, EMPLOYEE, 400.0)
    assert parser.get_data(EMPLOYEE)["salary"] == 4000.0
    assert parser.get_data(EMPLOYEE, hour_rate=500)["salary"] == 5000.0      # явная ставка важнее


def test_missing_hour_rate_stops_the_calculation(monkeypatch):
    monkeypatch.delitem(config.EMPLOYEE_HOUR_RATES, EMPLOYEE)
    parser = TimesheetParser(pd.DataFrame([["Тестов Т.Т.", "10"]]))
    with pytest.raises(ValueError, match="Не задана часовая ставка"):
        parser.get_data(EMPLOYEE)


def test_hour_rate_does_not_change_the_premium():
    def premium_and_total(rate):
        config.EMPLOYEE_HOUR_RATES[EMPLOYEE] = rate
        report = full_report()
        return report["total_bonus"], report["salary_total"], report["timesheet"]["salary"]

    low, high = premium_and_total(100.0), premium_and_total(500.0)
    assert low[0] == high[0] == 45000                 # премия к выплате не зависит от ставки
    assert low[1] != high[1] and low[2] != high[2]    # меняются только оклад и сумма «с окладом»


# --------------------------------------------------------------------------
# Итоги и округление
# --------------------------------------------------------------------------

def test_total_rounds_the_exact_sum_not_the_sum_of_rounded_lines():
    # доход 1000,10 → 50,005; ZIC 2/3 от 40000 = 26666,666…; ПДЗ 10,05 → 0,1005
    report = full_report(income=1000.1, sales=100000, debt=10.05, brand=brand_frame(zic=(3, 2)), plan_days=[10], fact_days=[20])
    exact = (Fraction("1000.1") * Fraction("0.05") + Fraction(2, 3) * 40000
             + Fraction(10, 20) * 20000 - Fraction("10.05") / 100)
    rounded_lines = (report["profit"]["bonus"] + report["brand"]["zic_bonus_total"]
                     + report["cycle"]["bonus"] - report["debt"]["responsibility"])
    assert report["total_bonus"] == half_up(exact)
    assert report["total_bonus"] != round_half_up(rounded_lines)   # разница в 1 копейку


def test_total_pay_adds_salary_before_rounding():
    # премия: 100000 × 5% = 5000 (+ZIC 20000 + цикл 20000); оклад 0,3 ч × 322,59 = 96,777
    report = full_report(hours="0,3", brand=brand_frame(zic=(2000, 1000)))
    premium_exact = Fraction(5000) + 20000 + 20000
    assert report["salary_total"] == half_up(premium_exact + Fraction("0.3") * Fraction("322.59"))
    assert report["timesheet"]["salary"] == 96.78


def test_manual_additions_and_deductions_are_included():
    # без доплат: прибыль 5000 + ZIC 20000 + цикл 20000 = 45000; оклад 168 ч × 322,59 = 54195,12
    assert full_report()["total_bonus"] == 45000
    plus = full_report(extras=[1500.255])
    assert plus["additional_payments"]["total"] == 1500.26
    assert plus["total_bonus"] == 46500.26                       # 46500,255 → вверх
    assert plus["salary_total"] == half_up(Fraction("46500.255") + Fraction("54195.12"))
    minus = full_report(extras=[-1000.5, 200])
    assert minus["additional_payments"]["total"] == -800.5
    assert minus["total_bonus"] == 44199.5
    assert minus["salary_total"] == half_up(Fraction("44199.5") + Fraction("54195.12"))


def test_snapshot_recalculation_matches_the_builder_and_follows_manual_edits():
    report = full_report(income=1000.1, sales=100000, brand=brand_frame(zic=(3, 2)))
    total_before = report["total_bonus"]
    assert total_before == half_up(Fraction("50.005") + Fraction(80000, 3) + 20000)
    _recalculate_totals(report)
    assert report["total_bonus"] == total_before
    # ручная правка округлённого значения важнее неокруглённого «хвоста»
    report["profit"]["bonus"] = 100
    _recalculate_totals(report)
    assert report["total_bonus"] == half_up(Fraction(100) + Fraction(80000, 3) + 20000)


def test_old_snapshots_without_exact_fields_are_still_recalculated():
    report = full_report()
    for section in ("profit", "brand", "cycle", "timesheet"):
        for key in [key for key in report[section] if key.endswith("_exact")]:
            del report[section][key]
    expected = report["total_bonus"]
    _recalculate_totals(report)
    assert report["total_bonus"] == expected
    report["brand"]["lukoil_bonus"] = None
    _recalculate_totals(report)
    assert report["total_bonus"] == expected


def test_all_zero_and_empty_inputs_give_zero_report():
    report = full_report(
        income=0, sales=0, debt=0, hours="0",
        brand=brand_frame(zic=(0, 0), lukoil=0, polar=(0, 0), vega=(0, 0), gsk=(0, 0)),
        plan_days=[10], fact_days=[],
    )
    assert report["total_bonus"] == 0 and report["salary_total"] == 0
    assert report["debt"]["ratio"] == 0


def test_report_without_cycle_plan_fails_with_a_clear_message():
    with pytest.raises(ValueError, match="нет плана"):
        full_report(plan_days=[], fact_days=[10])


def test_money_formatting_rounds_half_up_and_has_no_negative_zero():
    assert format_money(55646.775) == "55 646.78"
    assert format_money(1.005) == "1.01"
    assert format_money(1234567.005) == "1 234 567.01"
    assert format_money(-0.001) == "0.00"
    assert format_money(-225.2972) == "-225.30"
    assert f"{1.005:.2f}" == "1.00"             # почему нельзя форматировать float напрямую


# --------------------------------------------------------------------------
# payroll_math
# --------------------------------------------------------------------------

def test_payroll_math_helpers():
    assert payroll_math.dec(None) == 0
    assert payroll_math.dec(Decimal("1.5")) == Decimal("1.5")
    assert payroll_math.dec(0.1) == Decimal("0.1")
    assert payroll_math.cycle_ratio(0, 5) == (0, 0)
    assert payroll_math.cycle_ratio(5, 0) == (0, 0)
    assert payroll_math.special_products_ratio([]) == 0
    assert payroll_math.exact_amount({"bonus": 1.0, "bonus_exact": 1.004}, "bonus") == Decimal("1.004")
    assert payroll_math.exact_amount({"bonus": 2.0, "bonus_exact": 1.004}, "bonus") == Decimal("2.0")
    assert payroll_math.exact_amount({"bonus": 2.0}, "bonus") == Decimal("2.0")
    assert payroll_math.exact_amount({}, "bonus") == 0


# --------------------------------------------------------------------------
# PDF: исправленные значения доходят до документа через штатный расчёт
# --------------------------------------------------------------------------

def pdf_texts(story):
    texts = []
    for item in story:
        if isinstance(item, Paragraph):
            texts.append(item.getPlainText())
        elif isinstance(item, Table):
            for row in item._cellvalues:
                for cell in row:
                    texts.append(cell.getPlainText() if isinstance(cell, Paragraph) else str(cell))
    return texts


def render(report, tmp_path, monkeypatch):
    captured = []

    class Doc:
        def __init__(self, *_args, **_kwargs):
            pass

        def build(self, story):
            captured.extend(story)

    monkeypatch.setattr(pdf_module, "SimpleDocTemplate", Doc)
    pdf_module.generate_pdf(
        tmp_path / "x.pdf", report["employee"], report["profit"], report["brand"], report["debt"],
        report["cycle"], report["communications"], report["timesheet"], report["additional_payments"], 2026, 1,
    )
    return pdf_texts(captured)


def test_pdf_shows_the_same_totals_as_the_calculation(tmp_path, monkeypatch):
    report = full_report(
        income=1000.1, sales=100000, debt=10.05, hours="172,5",
        brand=brand_frame(zic=(3, 2), lukoil=4999, vega=(3000, 3000)), plan_days=[10], fact_days=[20], extras=[100.5, -20],
    )
    texts = render(report, tmp_path, monkeypatch)
    for value in (report["total_bonus"], report["salary_total"], report["timesheet"]["salary"], report["brand"]["lukoil_bonus"]):
        assert format_money(value) in texts
    assert "55 646.78" in texts and "39 992.00" in texts
    joined = " ".join(texts)
    assert "не более 50 000 рублей" in joined and "ниже 50% бонус не начисляется" in joined


def test_pdf_total_matches_snapshot_recalculation_for_old_snapshots(tmp_path, monkeypatch):
    report = full_report()
    for section in ("profit", "brand", "cycle", "timesheet"):
        for key in [key for key in report[section] if key.endswith("_exact")]:
            del report[section][key]
    texts = render(report, tmp_path, monkeypatch)
    assert format_money(report["salary_total"]) in texts


# --------------------------------------------------------------------------
# Веб-представление снимка
# --------------------------------------------------------------------------

def test_web_snapshot_hides_exact_fields_and_rounds_like_the_pdf():
    from salary_web.snapshot_presenter import build_final_summary_rows, build_snapshot_sections

    report = full_report(hours="172,5")
    sections = {section["code"]: section for section in build_snapshot_sections(report)}
    for section in sections.values():
        assert not any("exact" in row["field"].lower() for row in section["rows"])
    salary_rows = {row["field"]: row["value"] for row in sections["timesheet"]["rows"]}
    assert salary_rows["Оклад"] == "55 646.78"
    cycle_rows = {row["field"]: row["value"] for row in sections["cycle"]["rows"]}
    assert "Соотношение с учетом границ 30–120%" in cycle_rows
    summary = {row["label"]: row["value"] for row in build_final_summary_rows(report)}
    assert "ИТОГО, премия за месяц к выплате (в бухгалтерию)" in summary
    assert "Общая сумма с окладной частью (для информации)" in summary
