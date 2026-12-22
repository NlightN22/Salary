import json
from pathlib import Path

from sqlalchemy.orm import Session

from directions.b2b.chief_salary import calculate_chief
from directions.b2b.config import DEPARTMENT_CODE
from directions.b2b.manager_salary import calculate_managers
from services.calculation_context import load_context_from_files
from salary_web.config import REQUIRED_REPORT_TYPES, resolve_service_data_path
from salary_web.models import (
    Calculation,
    Employee,
    Period,
    PeriodStatus,
)
from salary_web.report_storage import report_completeness
from salary_web.snapshot_editor import save_snapshot


def calculate_period(db: Session, period: Period, employee_name: str | None = None) -> list[Calculation]:
    reports = build_period_reports(period)
    if employee_name is not None:
        reports = [report for report in reports if report["employee"] == employee_name]
        if not reports:
            raise ValueError("Сотрудник отсутствует в исходных отчетах. Прежний расчет сохранен.")

    calculations = []
    for report in reports:
        employee = _get_or_create_employee(
            db,
            full_name=report["employee"],
            role=report.get("report_type", "manager"),
        )
        snapshot_json = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
        manual_entries_recalculated = False
        calculation = (
            db.query(Calculation)
            .filter(Calculation.period_id == period.id, Calculation.employee_id == employee.id)
            .one_or_none()
        )
        if calculation is None:
            calculation = Calculation(period_id=period.id, employee_id=employee.id)
            db.add(calculation)
        elif calculation.snapshot_json:
            old_report = json.loads(calculation.snapshot_json)
            if old_report.get("report_type") == "manual":
                calculations.append(calculation)
                continue
            report = preserve_manual_data(old_report, report)
            if _has_manual_entries(old_report):
                save_snapshot(calculation, report)
                manual_entries_recalculated = True
            else:
                snapshot_json = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)

        calculation.status = "calculated"
        if not manual_entries_recalculated:
            calculation.snapshot_json = snapshot_json
        calculation.stale_sections_json = "[]"
        calculation.pdf_path = None
        calculations.append(calculation)

    period.status = PeriodStatus.CALCULATION_CREATED.value
    db.flush()
    return calculations


def build_period_reports(period: Period) -> list[dict]:
    """Calculate fresh report snapshots without changing database records."""
    if period.department is None or period.department.code != DEPARTMENT_CODE:
        department = period.department.name if period.department else "неизвестное подразделение"
        raise ValueError(f"Для подразделения «{department}» расчетный модуль не настроен")
    completeness = report_completeness(period)
    if not completeness["complete"]:
        missing = ", ".join(completeness["missing"])
        raise ValueError(f"Не хватает обязательных отчетов: {missing}")
    if not completeness["validated"]:
        raise ValueError("Нельзя запустить расчет: отчеты еще не прошли проверку")

    files = _period_files(period)
    context = load_context_from_files(period.year, period.month, files)

    manager_reports = calculate_managers(context)
    return [*manager_reports, calculate_chief(context, manager_reports)]


def preserve_manual_data(old: dict, fresh: dict) -> dict:
    """Retain user-entered data while replacing report-derived values."""
    for key in ("manual_adjustments", "additional_payments", "key_clients_profit"):
        if key in old:
            fresh[key] = old[key]
    old_items = old.get("debt", {}).get("large_items", [])
    new_items = fresh.get("debt", {}).get("large_items", [])
    comments = {
        _debt_item_identity(item): item.get("comment")
        for item in old_items
        if isinstance(item, dict) and item.get("comment")
    }
    for item in new_items:
        if isinstance(item, dict) and _debt_item_identity(item) in comments:
            item["comment"] = comments[_debt_item_identity(item)]
    return fresh


def _debt_item_identity(item: dict) -> str:
    for key in ("contractor", "counterparty", "client", "name"):
        if item.get(key):
            return " ".join(str(item[key]).casefold().replace("ё", "е").split())
    return ""


def _has_manual_entries(report: dict) -> bool:
    if report.get("manual_adjustments"):
        return True
    if report.get("additional_payments", {}).get("items"):
        return True
    if report.get("key_clients_profit", {}).get("items"):
        return True
    return any(
        isinstance(item, dict) and bool(item.get("comment"))
        for item in report.get("debt", {}).get("large_items", [])
    )


def _period_files(period: Period) -> dict[str, Path | list[Path]]:
    reports_by_type: dict[str, list[Path]] = {}
    for report in period.reports:
        reports_by_type.setdefault(report.report_type, []).append(
            resolve_service_data_path(report.stored_path)
        )

    files: dict[str, Path | list[Path]] = {}
    for report_type in REQUIRED_REPORT_TYPES:
        paths = reports_by_type.get(report_type, [])
        if not paths:
            continue
        if report_type == "timesheet":
            files[report_type] = paths
        else:
            files[report_type] = paths[-1]
    return files


def _get_or_create_employee(db: Session, full_name: str, role: str) -> Employee:
    employee = db.query(Employee).filter(Employee.full_name == full_name).one_or_none()
    if employee is None:
        employee = Employee(full_name=full_name, role=role)
        db.add(employee)
        db.flush()
    else:
        employee.role = role
    return employee
