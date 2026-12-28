import pandas as pd

from directions.b2b.config import EMPLOYEE_HOUR_RATES
from services.payroll_math import money_product
from services.rounding import round_half_up


class TimesheetParser:

    def __init__(self, df):

        self.df = df

    # ==========================================
    # Получить данные сотрудника
    # ==========================================

    def get_data(self, employee, hour_rate=None):

        if hour_rate is None:
            hour_rate = EMPLOYEE_HOUR_RATES.get(employee)
        if hour_rate is None:
            raise ValueError(
                f"Не задана часовая ставка сотрудника «{employee}». "
                "Добавьте её в EMPLOYEE_HOUR_RATES (directions/b2b/config.py): "
                "ставка нужна для оклада и суммы «с окладом»."
            )

        parts = employee.split()

        if len(parts) < 2:

            return {
                "hours": 0,
                "salary": 0,
                "salary_exact": 0.0,
                "hour_rate": hour_rate,
            }

        surname = parts[0].lower()

        first_letter = (
            parts[1][0].lower()
        )

        for _, row in self.df.iterrows():

            try:

                name = str(
                    row.iloc[0]
                ).strip()

                normalized_name = name.lower()
                if surname not in normalized_name:
                    continue

                name_parts = normalized_name.replace(".", " ").split()
                reported_initial = name_parts[1][0] if len(name_parts) > 1 else ""
                if first_letter != reported_initial:
                    continue

                hours_text = str(
                    row.iloc[1]
                )

                hours_text = (
                    hours_text
                    .split("\n")[0]
                    .replace(",", ".")
                    .strip()
                )

                hours = float(
                    hours_text
                )

                # Оклад = часы * ставка без промежуточного округления;
                # половина копейки округляется вверх, как в Excel.
                salary_exact = money_product(hours, hour_rate)

                return {

                    "hours": round_half_up(hours),

                    "salary": round_half_up(salary_exact),

                    "salary_exact": float(salary_exact),

                    "hour_rate": hour_rate,
                }

            except Exception:

                continue

        return {

            "hours": 0,

            "salary": 0,

            "salary_exact": 0.0,

            "hour_rate": hour_rate,
        }
