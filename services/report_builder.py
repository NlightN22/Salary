from services.payroll_math import additional_total_exact, manager_totals


def build_employee_report(
    employee,
    profit_parser,
    brand_parser,
    debt_parser,
    comm_parser,
    cycle_parser,
    timesheet_parser,
    year,
    month,
    hour_rate=None,
):

    # ==========================================
    # Доход
    # ==========================================

    profit_data = profit_parser.get_income(
        employee
    )

    sales = profit_data["sales"]

    income = profit_data["income"]

    profitability = profit_data[
        "profitability"
    ]

    income_bonus = profit_data["bonus"]

    # ==========================================
    # KPI
    # ==========================================

    kpi_data = brand_parser.get_employee_kpi(
        employee
    )

    zic = kpi_data["zic"]

    other = kpi_data["other"]

    lukoil = kpi_data["lukoil"]

    zic_bonus_total = kpi_data[
        "zic_bonus_total"
    ]

    lukoil_bonus = kpi_data["lukoil_bonus"]


    other_bonus_total = kpi_data[
        "other_bonus_total"
    ]

    # ==========================================
    # Дебиторка
    # ==========================================

    debt_data = debt_parser.get_data(
        employee
    )

    overdue_total = debt_data["total"]

    responsibility = debt_data[
        "indicator"
    ]

    # ==========================================
    # Отношение ПДЗ к обороту
    # ==========================================

    if sales > 0:

        debt_ratio = (
            overdue_total
            / sales
            * 100
        )

    else:

        debt_ratio = 0

    # ==========================================
    # Цикл сделки
    # ==========================================

    cycle_data = (
        cycle_parser.get_cycle_data(
            employee,
            year,
            month,
        )
    )


    # ==========================================
    # Коммуникации за месяц
    # ==========================================

    comm_data = (
        comm_parser.get_employee_stats(
            employee
        )
    )

    # ==========================================
    # Общий итог
    # ==========================================

    additional_payments = {
        "items": [
            {"description": "", "amount": None},
            {"description": "", "amount": None},
        ],
        "total": 0.0,
    }

    zic_exact = kpi_data.get("zic_bonus_total_exact", zic_bonus_total)
    lukoil_exact = kpi_data.get("lukoil_bonus_exact", lukoil_bonus)
    other_exact = kpi_data.get("other_bonus_total_exact", other_bonus_total)
    income_exact = profit_data.get("bonus_exact", income_bonus)

    # ==========================================
    # Оклад
    # ==========================================

    timesheet_data = (
        timesheet_parser.get_data(
            employee,
            hour_rate,
        )
    )

    # Итоги считаются по неокруглённым значениям KPI, как в эталонной
    # расчётке: округляется только итоговая сумма.
    brand_totals = {
        "zic_bonus_total": zic_bonus_total,
        "zic_bonus_total_exact": zic_exact,
        "lukoil_bonus": lukoil_bonus,
        "lukoil_bonus_exact": lukoil_exact,
        "other_bonus_total": other_bonus_total,
        "other_bonus_total_exact": other_exact,
    }
    profit_totals = {
        "bonus": income_bonus,
        "bonus_exact": income_exact,
    }
    totals = manager_totals(
        profit_totals,
        brand_totals,
        {"responsibility": responsibility},
        cycle_data,
        timesheet_data,
        additional_total_exact(additional_payments["items"]),
    )
    total_bonus = totals["total_bonus"]

    # ==========================================
    # Результат
    # ==========================================

    return {

        "employee": employee,

        "profit": {

            "sales": sales,

            "income": income,

            "profitability": profitability,

            "bonus": income_bonus,

            "bonus_exact": income_exact,
        },

        "brand": {

            "zic": zic,

            "lukoil": lukoil,

            "other": other,

            "zic_bonus_total":
                zic_bonus_total,

            "zic_bonus_total_exact":
                zic_exact,

            "lukoil_bonus":
                lukoil_bonus,

            "lukoil_bonus_exact":
                lukoil_exact,

            "other_bonus_total":
                other_bonus_total,

            "other_bonus_total_exact":
                other_exact,

            "bonus_total":
                zic_bonus_total
                + lukoil_bonus
                + other_bonus_total,
        },

        "debt": {

            "total": overdue_total,

            "responsibility":
                responsibility,

            "ratio":
                debt_ratio,

            "threshold":
                debt_data["threshold"],

            "large_items":
                debt_data["large_items"],

            "contractor_column_found":
                debt_data["contractor_column_found"],
        },

        "communications":
            comm_data,

        "additional_payments":
            additional_payments,

        "total_bonus":
            total_bonus,

        "salary_total":
            totals["salary_total"],

        "cycle":
            cycle_data,

        "timesheet":
            timesheet_data,
    }
