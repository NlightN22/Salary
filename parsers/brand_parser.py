from decimal import Decimal

import pandas as pd
from directions.b2b.config import (
    OTHER_BONUS_BASE,
    OTHER_KPI_MATCH,
    OTHER_KPI_WEIGHTS,
    ZIC_BONUS_BASE,
)
from services.payroll_math import (
    dec,
    lukoil_bonus as lukoil_bonus_exact,
    lukoil_rate,
    plan_fact_bonus,
    special_products_ratio,
)
from services.rounding import round_half_up


class BrandParser:

    def __init__(self, df: pd.DataFrame):

        self.df = df

    # ==================================================
    # Проверка строки сотрудника
    # ==================================================

    def _is_employee(self, value):

        if pd.isna(value):
            return False

        value = str(value).strip()

        if not value:
            return False

        forbidden = [
            "параметры",
            "отбор",
            "сотрудник",
            "итого",
            "январ",
            "феврал",
            "март",
            "апрел",
            "май",
            "июн",
            "июл",
            "август",
            "сентябр",
            "октябр",
            "ноябр",
            "декабр",
        ]

        lower_value = value.lower()

        for item in forbidden:
            if item in lower_value:
                return False

        words = value.split()

        return len(words) >= 3

    # ==================================================
    # Получить сотрудников
    # ==================================================

    def get_employees(self):

        employees = set()

        for _, row in self.df.iterrows():

            value = row.iloc[0]

            if self._is_employee(value):

                employees.add(
                    str(value).strip()
                )

        return employees

    # ==================================================
    # Получить KPI сотрудника
    # ==================================================

    def get_employee_kpi(self, employee):

        employee = str(employee).strip()

        zic = []
        other = []

        zic_exact_total = Decimal(0)
        other_raw = []

        lukoil = None
        lukoil_bonus = 0
        lukoil_exact = Decimal(0)

        current_employee = None

        for _, row in self.df.iterrows():

            col_a = row.iloc[0]

            if self._is_employee(col_a):

                current_employee = (
                    str(col_a).strip()
                )

                continue

            if current_employee != employee:
                continue

            try:

                kpi_name = row.iloc[3]

                if pd.isna(kpi_name):
                    continue

                kpi_name = str(
                    kpi_name
                ).strip()

                if not kpi_name:
                    continue

                plan = row.iloc[5]
                fact = row.iloc[7]
                percent = row.iloc[8]

                if pd.isna(plan):
                    plan = 0

                if pd.isna(fact):
                    fact = 0

                if pd.isna(percent):
                    percent = 0

                # Расчёт идёт по исходным значениям (как в Excel), округляются
                # только значения для показа.
                plan_raw = float(plan)
                fact_raw = float(fact)
                plan = round_half_up(plan_raw)
                fact = round_half_up(fact_raw)
                percent = (
                    float(dec(fact_raw) / dec(plan_raw) * 100)
                    if plan_raw else 0.0
                )

                # =========================
                # KPI ZIC
                # =========================

                if "zic" in kpi_name.lower():

                    bonus_exact = plan_fact_bonus(
                        plan_raw, fact_raw, ZIC_BONUS_BASE
                    )
                    bonus = round_half_up(bonus_exact)

                    item = {
                        "brand": kpi_name,
                        "plan": plan,
                        "fact": fact,
                        "percent": percent,
                        "bonus": bonus,
                        "bonus_exact": float(bonus_exact),
                    }

                    zic.append(item)

                    zic_exact_total += bonus_exact

                # =========================
                # Лукойл
                # =========================

                elif "лукойл" in kpi_name.lower():

                    lukoil_exact = lukoil_bonus_exact(fact_raw)
                    lukoil_bonus = round_half_up(lukoil_exact)

                    lukoil = {
                        "kg": fact,
                        "rate": lukoil_rate(fact_raw),
                        "bonus": lukoil_bonus,
                    }

                    continue


                # =========================
                # Остальные KPI
                # =========================

                else:

                    name = kpi_name.lower()

                    weight = 0
                    for fragment, brand_key in OTHER_KPI_MATCH.items():
                        if fragment in name:
                            weight = OTHER_KPI_WEIGHTS[brand_key]
                            break

                    weighted_percent = (
                            percent
                            * weight
                            / 100
                    )

                    item = {
                        "brand": kpi_name,
                        "plan": plan,
                        "fact": fact,
                        "percent": percent,
                        "weight": weight,
                        "weighted_percent": weighted_percent,
                    }

                    other.append(item)
                    other_raw.append((plan_raw, fact_raw, weight))

            except Exception:
                continue

        # Эталон: лист «Спец. продукты», G9 — ниже 50% премия равна нулю,
        # потолок 120%.
        other_exact = (
            dec(OTHER_BONUS_BASE) * special_products_ratio(other_raw)
        )
        other_bonus_total = round_half_up(other_exact)

        return {

            "zic": zic,

            "lukoil": lukoil,

            "other": other,

            "zic_bonus_total":
                round_half_up(zic_exact_total),

            "zic_bonus_total_exact":
                float(zic_exact_total),

            "lukoil_bonus":
                lukoil_bonus,

            "lukoil_bonus_exact":
                float(lukoil_exact),

            "other_bonus_total":
                other_bonus_total,

            "other_bonus_total_exact":
                float(other_exact),

            "bonus_total":
                round_half_up(
                    zic_exact_total + lukoil_exact + other_exact
                ),
        }

    def get_kpi_row(self, employee, kpi_part):
        """Find a raw KPI row for an employee by a case-insensitive name part."""
        employee = str(employee).strip()
        current_employee = None
        needle = str(kpi_part).strip().lower()

        for _, row in self.df.iterrows():
            if self._is_employee(row.iloc[0]):
                current_employee = str(row.iloc[0]).strip()
                continue
            if current_employee != employee:
                continue

            name = row.iloc[3]
            if pd.isna(name) or needle not in str(name).strip().lower():
                continue

            def number(index):
                try:
                    return round_half_up(float(row.iloc[index]))
                except (TypeError, ValueError):
                    return 0.0

            def raw(index):
                try:
                    return float(row.iloc[index])
                except (TypeError, ValueError):
                    return 0.0

            plan_raw, fact_raw = raw(5), raw(7)
            plan = number(5)
            fact = number(7)

            return {
                "brand": str(name).strip(),
                "plan": plan,
                "fact": fact,
                # процент по исходным значениям, как в Excel
                "percent": (
                    float(dec(fact_raw) / dec(plan_raw) * 100)
                    if plan_raw else 0.0
                ),
            }

        return {"brand": kpi_part, "plan": 0.0, "fact": 0.0, "percent": 0.0}

    # ==================================================
    # Отладка
    # ==================================================

    def print_employee_count(self):

        employees = self.get_employees()

        print(
            f"Найдено сотрудников: "
            f"{len(employees)}"
        )

        for employee in sorted(
            employees
        ):
            print(employee)
