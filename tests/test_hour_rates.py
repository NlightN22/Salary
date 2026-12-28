"""Часовая ставка — входной параметр каждого сотрудника (БД / hour_rates.json)."""

import json
import uuid

import pytest
from fastapi.testclient import TestClient

import salary_web.calculation_runner as runner
from salary_web.app import app
from salary_web.database import SessionLocal
from salary_web.models import Employee
from services import calculation_context as context_module
from tests.test_validation_and_runner import complete_period, minimal_chief, minimal_manager


def admin_client():
    client = TestClient(app, follow_redirects=False)
    client.__enter__()
    response = client.post("/login", data={"username": "admin", "password": "test-admin-password"})
    assert response.status_code == 303
    return client


def test_admin_saves_hour_rates_and_lists_employees():
    name = f"Тестов Ставка{uuid.uuid4().hex[:6]} Тестович"
    client = admin_client()
    try:
        # новый сотрудник: ставка с запятой, лишние пробелы в ФИО
        response = client.post("/admin/employees/hour-rate", data={"full_name": f"  {name.replace(' ', '  ')} ", "hour_rate": "322,59"})
        assert response.status_code == 303 and response.headers["location"] == "/admin#hour-rates"
        db = SessionLocal()
        employee = db.query(Employee).filter_by(full_name=name).one()
        assert employee.hour_rate == 322.59 and employee.role == "manager"
        db.close()

        # обновление существующего
        assert client.post("/admin/employees/hour-rate", data={"full_name": name, "hour_rate": "400"}).status_code == 303
        db = SessionLocal()
        assert db.query(Employee).filter_by(full_name=name).one().hour_rate == 400
        assert db.query(Employee).filter_by(full_name=name).count() == 1
        # сотрудник без ставки видно в списке как «не задана»
        other = f"Безставков Иван{uuid.uuid4().hex[:6]} Иванович"
        db.add(Employee(full_name=other, role="manager"))
        db.commit()
        db.close()
        page = client.get("/admin").text
        assert name in page and "400.0" in page
        assert other in page and "не задана" in page

        for bad in ({"full_name": "", "hour_rate": "100"}, {"full_name": name, "hour_rate": ""},
                    {"full_name": name, "hour_rate": "abc"}, {"full_name": name, "hour_rate": "0"},
                    {"full_name": name, "hour_rate": "-5"}, {"full_name": name, "hour_rate": "nan"},
                    {"full_name": name, "hour_rate": "inf"}):
            assert client.post("/admin/employees/hour-rate", data=bad).status_code == 400, bad
    finally:
        client.__exit__(None, None, None)


def test_hour_rate_requires_admin():
    with TestClient(app, follow_redirects=False) as client:
        response = client.post("/admin/employees/hour-rate", data={"full_name": "Нет Прав Нет", "hour_rate": "1"})
        assert response.status_code in (303, 401, 403)
        db = SessionLocal()
        assert db.query(Employee).filter_by(full_name="Нет Прав Нет").count() == 0
        db.close()


def test_calculation_takes_rates_from_employees_in_the_database(db, tmp_path, monkeypatch):
    period = complete_period(db, tmp_path)
    db.add_all([
        Employee(full_name="С Ставкой Первый", role="manager", hour_rate=250.5),
        Employee(full_name="Без Ставки Второй", role="manager"),
    ])
    db.flush()
    captured = {}

    def fake_context(year, month, files, hour_rates=None):
        captured["hour_rates"] = hour_rates
        return {}

    monkeypatch.setattr(runner, "load_context_from_files", fake_context)
    monkeypatch.setattr(runner, "calculate_managers", lambda _: [minimal_manager()])
    monkeypatch.setattr(runner, "calculate_chief", lambda *_: minimal_chief())
    runner.calculate_period(db, period)
    assert captured["hour_rates"] == {"С Ставкой Первый": 250.5}


def test_hour_rates_json_for_console_runs(tmp_path):
    assert context_module.load_hour_rates(tmp_path) == {}
    (tmp_path / "hour_rates.json").write_text(json.dumps({"Тестов Тест Тестович": "300,5".replace(",", "."), "Иванов Иван Иванович": 250}), encoding="utf-8")
    assert context_module.load_hour_rates(tmp_path) == {"Тестов Тест Тестович": 300.5, "Иванов Иван Иванович": 250.0}


@pytest.mark.parametrize("content", ["не json", "[1, 2]", '{"Тестов Тест": "много"}', '{"Тестов Тест": null}'])
def test_broken_hour_rates_file_is_reported(tmp_path, content):
    (tmp_path / "hour_rates.json").write_text(content, encoding="utf-8")
    with pytest.raises(ValueError, match="hour_rates.json"):
        context_module.load_hour_rates(tmp_path)


def test_context_keeps_normalised_hour_rates(monkeypatch, tmp_path):
    import pandas as pd

    monkeypatch.setattr(context_module, "read_excel", lambda *_a, **_k: pd.DataFrame([[1, 2, 3, 4, 5, 6, 7, 8, 9]]))
    for parser in ("ProfitParser", "BrandParser", "DebtParser", "CommParser", "CycleParser", "TimesheetParser"):
        monkeypatch.setattr(context_module, parser, lambda frame: frame)
    files = {key: tmp_path / f"{key}.xlsx" for key in context_module.REQUIRED_FILES}
    result = context_module.load_context_from_files(
        2026, 1, files, hour_rates={" Тестов Тест Тестович ": "310.5"},
    )
    assert result["hour_rates"] == {"Тестов Тест Тестович": 310.5}
    assert context_module.load_context_from_files(2026, 1, files)["hour_rates"] == {}
