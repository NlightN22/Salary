import json
from copy import deepcopy
from types import SimpleNamespace

from salary_web.models import Calculation, CalculationAdjustment, Department, Employee, Period
from salary_web.report_refresh import changed_sections, mark_report_stale, section_preview
from salary_web.calculation_runner import preserve_manual_data
from salary_web.snapshot_editor import load_snapshot
import salary_web.app as web


def test_changed_report_marks_only_its_department_specific_sections():
    manager = SimpleNamespace(
        snapshot_json=json.dumps({"report_type": "manager"}),
        stale_sections_json="[]",
    )
    chief = SimpleNamespace(
        snapshot_json=json.dumps({"report_type": "chief"}),
        stale_sections_json="[]",
    )

    assert mark_report_stale(manager, "profit") == {"profit"}
    assert mark_report_stale(chief, "brand_sales") == {"profit", "zic", "other"}
    assert json.loads(manager.stale_sections_json) == ["profit"]
    assert json.loads(chief.stale_sections_json) == ["other", "profit", "zic"]


def test_section_preview_shows_only_changed_values():
    current = {"debt": {"total": 100, "responsibility": 2}}
    fresh = {"debt": {"total": 150, "responsibility": 2}}

    assert section_preview(current, fresh, "debt") == [
        {"field": "total", "old": "100", "new": "150"}
    ]


def test_comment_only_difference_does_not_require_recalculation():
    current = {"report_type": "manager", "debt": {
        "total": 100, "large_items": [{"contractor": "ООО Север", "overdue": 100,
                                        "comment": "Оплатят в декабре"}],
    }}
    fresh = {"report_type": "manager", "debt": {
        "total": 100, "large_items": [{"contractor": "ООО Север", "overdue": 100,
                                        "comment": ""}],
    }}

    assert changed_sections(current, fresh, {"debt"}) == set()
    assert section_preview(current, fresh, "debt") == []


def test_manual_debt_corrections_do_not_make_identical_report_stale():
    current = {"report_type": "manager", "debt": {
        "total": 100, "original_total": 1000, "adjustment_total": -900,
        "responsibility": 1, "ratio": 2,
        "corrections": [{"amount": -900, "comment": "оплатили"}],
        "large_items": [{"contractor": "ООО Север", "overdue": 100}],
    }}
    fresh = {"report_type": "manager", "debt": {
        "total": 1000, "responsibility": 10, "ratio": 20,
        "large_items": [{"contractor": "ООО Север", "overdue": 100}],
    }}

    assert changed_sections(current, fresh, {"debt"}) == set()


def test_debt_comment_is_carried_to_recalculated_section():
    current = {"debt": {"large_items": [{"contractor": "ООО СЕВЁР", "comment": "Оставить"}]}}
    fresh = {"debt": {"large_items": [{"contractor": "ооо север", "overdue": 120}]}}

    merged = preserve_manual_data(current, fresh)

    assert merged["debt"]["large_items"][0]["comment"] == "Оставить"


def test_section_refresh_preserves_manual_entries(db, monkeypatch):
    from tests.test_generators import manager_report

    period = Period(year=2026, month=1, department=Department(code="b2b", name="B2B"))
    report = manager_report()
    report["report_type"] = "manager"
    report["manual_adjustments"] = [{"section_code": "profit", "amount": 50, "comment": "оставить"}]
    report["additional_payments"]["items"].append({"description": "вручную", "amount": 20})
    employee = Employee(full_name=report["employee"])
    calculation = Calculation(
        period=period,
        employee=employee,
        snapshot_json=json.dumps(report, ensure_ascii=False),
        stale_sections_json='["profit"]',
    )
    adjustment = CalculationAdjustment(
        period_id=period.id,
        employee_id=employee.id,
        calculation_id=calculation.id,
        section_code="profit",
        adjustment_type="manual",
        amount=50,
        comment="оставить",
    )
    db.add(calculation)
    db.commit()
    adjustment.period_id = period.id
    adjustment.employee_id = employee.id
    adjustment.calculation_id = calculation.id
    db.add(adjustment)
    db.commit()
    fresh = deepcopy(report)
    fresh["profit"]["bonus"] = 2000
    monkeypatch.setattr(web, "ensure_period_access", lambda *_: None)
    monkeypatch.setattr(web, "build_period_reports", lambda *_: [fresh])

    response = web.refresh_calculation_section(calculation.id, "profit", SimpleNamespace(), db)

    updated = load_snapshot(calculation)
    assert response.status_code == 303
    assert updated["profit"]["bonus"] == 2000
    assert updated["manual_adjustments"][0]["comment"] == "оставить"
    assert updated["additional_payments"]["items"][-1]["description"] == "вручную"
    assert db.query(CalculationAdjustment).filter_by(calculation_id=calculation.id).count() == 1
    assert json.loads(calculation.stale_sections_json) == []
