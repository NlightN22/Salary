PROFIT_BONUS_PERCENT = 0.05 # Размер премии от дохода в %

# Идентификатор и имя отдельного каталога направления.
DEPARTMENT_CODE = "b2b"
DEPARTMENT_NAME = "B2B-направление"

ZIC_BONUS_BASE = 40000 # базовый размер премии за ZIC
OTHER_BONUS_BASE = 30000 # базовый размер премии за другие бренды
# Эталон: лист «Спец. продукты» октябрьской расчётки (веса 23% / 50% / 27%).
OTHER_KPI_WEIGHTS = {   # распределение весов по брендам, %
    "В2В Полярная Звезда": 23.0,
    "В2В VegaOil": 50.0,
    "B2B GSK": 27.0,
}
# Фрагмент названия KPI в отчёте -> ключ OTHER_KPI_WEIGHTS.
OTHER_KPI_MATCH = {
    "поляр": "В2В Полярная Звезда",
    "vega": "В2В VegaOil",
    "gsk": "B2B GSK",
}
OTHER_KPI_MIN_RATIO = 0.5  # ниже 50% взвешенного выполнения премия равна нулю
OTHER_KPI_MAX_RATIO = 1.2  # потолок коэффициента 120%

# Лукойл: потолок премии (эталон: лист «ЛУКОЙЛ», D7).
LUKOIL_MAX_BONUS = 50000

# Цикл сделки: отношение плана к факту ограничивается диапазоном 30–120%.
CYCLE_MIN_RATIO = 0.3
CYCLE_MAX_RATIO = 1.2

OVERDUE_DEBT_PERCENT = 0.01 # размер ответственности за ПДЗ %
OVERDUE_DEBT_THRESHOLD = 100000 # порог для детализации ПДЗ в расчетке

CYCLE_BONUS_BASE = 20000 # базовый размер премии за циклы сделок

# Часовая ставка не хранится в коде: это обязательный входной параметр каждого
# сотрудника (раздел «Админка → Ставки сотрудников» или hour_rates.json при
# запуске из консоли). Она влияет только на оклад и сумму «с окладом»;
# премия, которая уходит в бухгалтерию, от неё не зависит.

# Руководитель B2B-направления
CHIEF_EMPLOYEE = "Погорельцев Роман Олегович"

# KPI руководителя
CHIEF_PROFIT_BONUS_BASE = 10000
CHIEF_PROFIT_MAX_RATIO = 2.0  # потолок итогового выполнения по прибыли: 200%
# Плановая маржа = 22/122 ≈ 18,0328% (эталон: расчётка руководителя). Не округлять до 18,03.
CHIEF_PROFITABILITY_BASE_FRACTION = (22, 122)
CHIEF_PROFITABILITY_BASE_PERCENT = 100 * 22 / 122
CHIEF_INCOME_WEIGHT = 0.6
CHIEF_PROFITABILITY_WEIGHT = 0.4
CHIEF_CYCLE_BONUS_BASE = 50000
CHIEF_ZIC_BONUS_BASE = 100000
CHIEF_LUKOIL_BONUS_COEFFICIENT = 0.25
CHIEF_KEY_CLIENT_PROFIT_BONUS_PERCENT = 0.10  # коэффициент 0.10 = 10% от прибыли
CHIEF_OTHER_BONUS_BASE = 70000
CHIEF_SPECIAL_PRODUCT_WEIGHTS = {
    "В2В Полярная Звезда": 27.5,
    "В2В VegaOil": 20.0,
    "B2B GSK": 52.5,
}
CHIEF_DEBT_THRESHOLD = 100000
CHIEF_OVERDUE_DEBT_PERCENT = 0.01
