"""Методика руководителя B2B по принятой октябрьской расчётке (синтетические данные)."""

from fractions import Fraction

import pytest

from directions.b2b.chief_salary import calculate_chief
from directions.b2b.config import CHIEF_EMPLOYEE
from generators import chief_pdf_generator
from salary_web.snapshot_editor import _normalize_key_clients_profit, _recalculate_totals
from services.payroll_math import chief_special_ratio, dec
from services.rounding import round_half_up
from tests.test_generators import capture_pdf_story, chief_report, flowable_text

RATE = 300


def fr(value):
    return Fraction(str(value))


def half_up(value: Fraction) -> float:
    cents = value * 100
    return float(int(cents + Fraction(1, 2)) / 100) if cents >= 0 else -half_up(-value)


class Profit:
    def __init__(self, sales=1_000_000.0, income=200_000.0):
        self.sales, self.income = sales, income

    def get_total(self):
        return {"sales": self.sales, "income": self.income, "profitability": 0}


class Brand:
    def __init__(self, income_plan=180_000.0, income_fact=200_000.0, zic=(1000.0, 1200.0), other=()):
        self.income, self.zic, self.other = (income_plan, income_fact), zic, other

    def get_kpi_row(self, employee, name):
        plan, fact = self.income if name == "B2B Прибыль" else self.zic
        return {"brand": name, "plan": plan, "fact": fact, "percent": fact / plan * 100 if plan else 0.0}

    def get_employee_kpi(self, employee):
        return {"other": [
            {"brand": brand, "percent": fact / plan * 100} for brand, plan, fact in self.other
        ]}


class Debt:
    def __init__(self, total=100_000.0):
        self.total = total

    def get_direction_data(self, threshold):
        return {"total": self.total, "large_items": []}


class Timesheet:
    def get_data(self, employee, hour_rate):
        exact = dec(172.5) * dec(hour_rate)
        return {"hours": 172.5, "salary": round_half_up(exact), "salary_exact": float(exact), "hour_rate": hour_rate}


def manager(plan, fact, count=10):
    return {"cycle": {"plan_count": count, "fact_count": count,
                      "plan_days_sum": plan * count, "fact_days_sum": fact * count}}


MANAGERS = [manager(400, 500), manager(500, 600)]
OTHER = (("В2В Полярная Звезда", 100, 100), ("В2В VegaOil", 100, 100), ("B2B GSK", 100, 100))


def run(profit=None, brand=None, debt=None, managers=None):
    context = {
        "profit": profit or Profit(), "brand": brand or Brand(other=OTHER), "debt": debt or Debt(),
        "timesheet": Timesheet(), "hour_rates": {CHIEF_EMPLOYEE: RATE},
    }
    return calculate_chief(context, MANAGERS if managers is None else managers)


def test_profit_kpi_is_60_40_of_income_and_profitability_with_exact_plan_margin():
    report = run()
    income_ratio = fr(200_000) / fr(180_000)
    margin_ratio = fr(200_000) / fr(1_000_000) / (Fraction(22, 122))
    expected = (income_ratio * fr("0.6") + margin_ratio * fr("0.4")) * 10_000
    kpi = report["profit"]["kpi"]
    assert kpi["bonus"] == half_up(expected)
    assert kpi["bonus_exact"] == pytest.approx(float(expected), rel=1e-12)
    # плановая маржа 22/122, а не округлённые 18,03
    assert kpi["profitability_base_percent"] == pytest.approx(18.0327868852, rel=1e-9)


def test_profit_kpi_is_capped_at_200_percent_and_zero_sales_is_safe():
    assert run(brand=Brand(income_plan=1, income_fact=100, other=OTHER))["profit"]["kpi"]["bonus"] == 20_000
    assert run(brand=Brand(income_plan=1, income_fact=100, other=OTHER))["profit"]["kpi"]["total_percent"] == 200
    report = run(profit=Profit(sales=0, income=0))
    assert report["profit"]["kpi"]["profitability_percent"] == 0


def test_cycle_is_the_mean_of_manager_averages_with_30_120_clamp():
    # у менеджеров разное число сделок: среднее считается по сотрудникам, а не по сделкам
    managers = [
        {"cycle": {"plan_count": 1, "fact_count": 1, "plan_days_sum": 100, "fact_days_sum": 200}},
        {"cycle": {"plan_count": 9, "fact_count": 9, "plan_days_sum": 900 * 3, "fact_days_sum": 900 * 3}},
    ]
    report = run(managers=managers)
    plan, fact = fr(100 + 300) / 2, fr(200 + 300) / 2
    assert report["cycle"]["plan"] == 200 and report["cycle"]["fact"] == 250
    assert report["cycle"]["bonus"] == half_up(plan / fact * 50_000)
    assert report["cycle"]["ratio"] == pytest.approx(0.8)
    assert report["cycle"]["plan_count"] == 10 and report["cycle"]["fact_count"] == 10


@pytest.mark.parametrize(("plan", "fact", "expected"), [
    (10, 1000, 15_000),     # 1% -> нижняя граница 30%
    (30, 100, 15_000),      # ровно 30%
    (100, 100, 50_000),
    (120, 100, 60_000),     # ровно 120%
    (200, 100, 60_000),     # выше 120% -> 120%
])
def test_cycle_clamp_boundaries(plan, fact, expected):
    assert run(managers=[manager(plan, fact)])["cycle"]["bonus"] == expected


def test_cycle_without_fact_gives_zero_and_without_plan_is_an_error():
    only_plan = [{"cycle": {"plan_count": 2, "fact_count": 0, "plan_days_sum": 20, "fact_days_sum": 0}}]
    assert run(managers=only_plan)["cycle"]["bonus"] == 0
    with pytest.raises(ValueError, match="нет данных о плановом цикле"):
        run(managers=[{"cycle": {"plan_count": 0, "fact_count": 0, "plan_days_sum": 0, "fact_days_sum": 0}}])


def test_zic_is_not_capped():
    report = run(brand=Brand(zic=(1000.0, 3000.0), other=OTHER))
    assert report["zic"]["bonus"] == 300_000


@pytest.mark.parametrize(("total", "expected_ratio"), [
    ("0.4999", "0.39992"), ("0.5", "0.5"), ("1.2", "1.2"), ("1.2001", "1.2"), ("0", "0"),
])
def test_special_products_ratio_thresholds(total, expected_ratio):
    assert chief_special_ratio(dec(total)) == dec(expected_ratio)


def test_special_products_use_chief_weights_and_exact_total():
    other = (("В2В Полярная Звезда", 5000, 2305), ("В2В VegaOil", 7500, 6708.5), ("B2B GSK", 8564, 13073))
    report = run(brand=Brand(other=other))
    ratio = fr(2305) / 5000 * fr("0.275") + fr(6708.5) / 7500 * fr("0.2") + fr(13073) / 8564 * fr("0.525")
    expected_ratio = min(ratio, fr("1.2"))
    assert report["other"]["bonus"] == half_up(expected_ratio * 70_000)
    assert report["other"]["calculation_percent"] == pytest.approx(float(expected_ratio * 100), abs=0.005)


def test_special_products_below_half_get_the_08_factor():
    other = (("В2В Полярная Звезда", 100, 40), ("В2В VegaOil", 100, 40), ("B2B GSK", 100, 40))
    report = run(brand=Brand(other=other))
    assert report["other"]["bonus"] == half_up(fr("0.4") * fr("0.8") * 70_000)
    assert report["other"]["calculation_percent"] == 32.0


def test_debt_responsibility_is_not_rounded_and_totals_follow_the_reference():
    report = run(debt=Debt(total=1_696_864.03))
    assert report["debt"]["responsibility"] == pytest.approx(16968.6403)
    parts = (
        fr(report["profit"]["kpi"]["bonus_exact"]) + fr(report["cycle"]["bonus_exact"])
        + fr(report["zic"]["bonus_exact"]) + fr(report["other"]["bonus_exact"])
        - fr("16968.6403")
    )
    assert report["total_bonus"] == half_up(parts)
    assert report["salary_total"] == half_up(parts + fr(172.5) * RATE)
    assert report["timesheet"]["hour_rate"] == RATE


def key_client_chief(profit):
    report = chief_report()
    report["key_clients_profit"] = {"bonus_percent": 0.1, "items": [{"client": "Клиент", "profit": profit, "bonus": 0}], "bonus": 0}
    report["cycle"]["bonus_exact"] = 40_000.004
    report["cycle"]["bonus"] = 40_000.0
    report["debt"]["total"] = 150_000
    report["additional_payments"] = {"items": [{"description": "Доплата", "amount": 727.8}, {"description": "", "amount": None}]}
    report["timesheet"] = {"hours": 160, "salary": 100.0, "salary_exact": 100.004}
    return report


def test_key_clients_bonus_is_kept_unrounded_for_totals_like_the_reference():
    report = key_client_chief(85_040.66)
    _normalize_key_clients_profit(report)
    section = report["key_clients_profit"]
    assert section["bonus"] == 8504.07 and section["bonus_exact"] == pytest.approx(8504.066)
    _recalculate_totals(report)
    kpi, zic, other = report["profit"]["kpi"]["bonus"], report["zic"]["bonus"], report["other"]["bonus"]
    premium = fr(kpi) + fr("40000.004") + fr(zic) + fr(other) + fr(0) + fr("8504.066") + fr("727.8") - fr(1500)
    assert report["total_bonus"] == half_up(premium)
    assert report["salary_total"] == half_up(premium + fr("100.004"))
    assert report["debt"]["responsibility"] == 1500


def test_chief_pdf_uses_accountant_wording_and_the_same_totals(tmp_path, monkeypatch):
    report = key_client_chief(85_040.66)
    report["timesheet"]["hour_rate"] = 322.59
    _normalize_key_clients_profit(report)
    _recalculate_totals(report)
    story = capture_pdf_story(monkeypatch, chief_pdf_generator, chief_pdf_generator.generate_chief_pdf,
                              tmp_path / "chief.pdf", report, 2026, 10)
    text = " ".join(t for flowable in story for t in flowable_text(flowable))
    assert "ИТОГО, премия за месяц к выплате (в бухгалтерию)" in text
    assert "Общая сумма с окладной частью (для информации)" in text
    assert "Часовая ставка, руб./час (для информации)" in text and "322.59" in text
    assert f'{report["total_bonus"]:,.2f}'.replace(",", " ") in text
    assert "30–120%" in text and "200%" in text


def test_chief_pdf_without_hour_rate_leaves_the_cell_empty(tmp_path):
    report = key_client_chief(0)
    report["timesheet"].pop("salary_exact")
    chief_pdf_generator.generate_chief_pdf(tmp_path / "c.pdf", report, 2026, 10)
    assert (tmp_path / "c.pdf").stat().st_size > 0
