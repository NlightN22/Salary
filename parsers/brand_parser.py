import pandas as pd
from directions.b2b.config import ZIC_BONUS_BASE, OTHER_BONUS_BASE, OTHER_KPI_WEIGHTS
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

        zic_bonus_total = 0
        other_bonus_total = 0

        lukoil = None
        lukoil_bonus = 0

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

                raw_fact = float(fact)
                plan = round_half_up(float(plan))
                fact = round_half_up(float(fact))
                percent = fact / plan * 100 if plan else 0

                # =========================
                # KPI ZIC
                # =========================

                if "zic" in kpi_name.lower():

                    bonus = round_half_up(
                        percent
                        / 100
                        * ZIC_BONUS_BASE
                    )

                    item = {
                        "brand": kpi_name,
                        "plan": plan,
                        "fact": fact,
                        "percent": percent,
                        "bonus": bonus,
                    }

                    zic.append(item)

                    zic_bonus_total += bonus

                # =========================
                # Лукойл
                # =========================

                elif "лукойл" in kpi_name.lower():

                    kg = raw_fact

                    if kg < 500:
                        rate = 0

                    elif kg < 2000:
                        rate = 5

                    elif kg < 5000:
                        rate = 8

                    elif kg >= 5000:
                        rate = 10
                    else:
                        rate = 0

                    lukoil_bonus = round_half_up(min(kg * rate, 50000))

                    lukoil = {
                        "kg": kg,
                        "rate": rate,
                        "bonus": lukoil_bonus,
                    }

                    continue


                # =========================
                # Остальные KPI
                # =========================

                else:

                    name = kpi_name.lower()

                    if "поляр" in name:
                        weight = OTHER_KPI_WEIGHTS["В2В Полярная Звезда"]

                    elif "vega" in name:
                        weight = OTHER_KPI_WEIGHTS["В2В VegaOil"]

                    elif "gsk" in name:
                        weight = OTHER_KPI_WEIGHTS["B2B GSK"]

                    else:
                        weight = 0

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

            except Exception:
                continue

        other_total_percent = sum(
            item["weighted_percent"]
            for item in other
        )

        other_ratio = (
                other_total_percent / 100
        )

        if other_ratio > 1.2:
            other_ratio = 1.2

        elif other_ratio < 0.5:
            other_ratio = 0

        other_bonus_total = round_half_up(
                OTHER_BONUS_BASE
                * other_ratio
        )

        return {

            "zic": zic,

            "lukoil": lukoil,

            "other": other,

            "zic_bonus_total":
                zic_bonus_total,

            "lukoil_bonus":
                lukoil_bonus,

            "other_bonus_total":
                other_bonus_total,

            "bonus_total":
                zic_bonus_total
                + lukoil_bonus
                + other_bonus_total,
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

            plan = number(5)
            fact = number(7)

            return {
                "brand": str(name).strip(),
                "plan": plan,
                "fact": fact,
                "percent": fact / plan * 100 if plan else 0.0,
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
