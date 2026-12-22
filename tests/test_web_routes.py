import json
import uuid

from fastapi.testclient import TestClient

from salary_web.app import app
from salary_web.config import resolve_service_data_path
from salary_web.database import SessionLocal
from salary_web.models import ApiKey, Calculation, Department, Employee, Period, UploadedReport, User
from tests.test_generators import manager_report
from tests.test_generators import chief_report


def test_complete_web_admin_and_manual_entry_workflow():
    marker = uuid.uuid4().hex[:8]
    year = 2100 + int(marker[:2], 16)
    with TestClient(app, follow_redirects=False) as client:
        assert client.get("/").headers["location"] == "/login"
        assert client.get("/periods").status_code == 303
        assert client.post("/login", data={"username": "bad", "password": "bad"}).status_code == 401
        login = client.post("/login", data={"username": "admin", "password": "test-admin-password"})
        assert login.status_code == 303
        assert client.get("/login").status_code == 303
        assert client.get("/periods").status_code == 200
        assert client.get("/api-docs").status_code == 200
        assert client.get("/admin").status_code == 200

        code = f"dept-{marker}"
        assert client.post("/admin/departments", data={"code": code, "name": "Тестовый отдел"}).status_code == 303
        assert client.post("/admin/departments", data={"code": code, "name": "Дубль"}).status_code == 400
        assert client.post("/admin/departments", data={"code": code + "-path-a", "name": "Отдел/Тестовый"}).status_code == 303
        assert client.post("/admin/departments", data={"code": code + "-path-b", "name": "Отдел?Тестовый"}).status_code == 400
        db = SessionLocal()
        department = db.query(Department).filter_by(code=code).one()
        department_id = department.id
        db.close()

        username = f"user-{marker}"
        create_user = client.post("/admin/users", data={
            "username": username, "password": "old", "full_name": "Тестовый пользователь",
            "is_admin": "0", "department_ids": str(department_id),
        })
        assert create_user.status_code == 303
        assert client.post("/admin/users", data={"username": username, "password": "x"}).status_code == 400
        db = SessionLocal(); user = db.query(User).filter_by(username=username).one(); user_id = user.id; db.close()
        assert client.post(f"/admin/users/{user_id}/password", data={"password": "new"}).status_code == 303
        assert client.post(f"/admin/users/{user_id}/profile", data={"username": username + "x", "full_name": "Новое имя"}).status_code == 303
        assert client.post(f"/admin/users/{user_id}/departments", data={
            "department_ids": str(department_id), "is_admin": "0", "is_active": "1",
        }).status_code == 303
        assert client.post("/admin/users/999999/password", data={"password": "x"}).status_code == 404
        assert client.post("/admin/users/999999/profile", data={"username": "x"}).status_code == 404
        assert client.post("/admin/users/999999/departments", data={}).status_code == 404

        create_key = client.post("/admin/api-keys", data={"name": f"key-{marker}", "department_ids": str(department_id)})
        assert create_key.status_code == 200
        db = SessionLocal(); api_key = db.query(ApiKey).filter_by(name=f"key-{marker}").one(); api_key_id = api_key.id; client.headers["X-API-Key"] = api_key.key_secret; db.close()
        assert client.post(f"/admin/api-keys/{api_key_id}/rights", data={
            "name": "updated", "department_ids": str(department_id), "is_active": "1",
        }).status_code == 303
        assert client.post("/admin/api-keys/999999/rights", data={"name": "x"}).status_code == 404

        create_period = client.post("/periods", data={"year": year, "month": 1, "department_id": department_id})
        assert create_period.status_code == 303
        duplicate_period = client.post("/periods", data={"year": year, "month": 1, "department_id": department_id})
        assert duplicate_period.status_code == 303
        assert duplicate_period.headers["location"] == "/periods?error=period_exists"
        duplicate_notice = client.get(duplicate_period.headers["location"])
        assert duplicate_notice.status_code == 200
        assert "Такой расчетный период для выбранного отдела уже существует" in duplicate_notice.text
        invalid_period = client.post("/periods", data={
            "year": year, "month": 13, "department_id": department_id,
        })
        assert invalid_period.status_code == 400
        db = SessionLocal(); period = db.query(Period).filter_by(year=year, month=1, department_id=department_id).one(); period_id = period.id; db.close()
        web_base = create_period.headers["location"]
        assert client.get(web_base).status_code == 200
        assert client.get(f"/periods/{period_id}").status_code == 404
        assert client.post(f"{web_base}/validate").status_code == 303
        assert client.post(f"{web_base}/calculate").status_code == 400
        assert client.post(f"{web_base}/pdf").status_code == 400
        assert client.post(f"{web_base}/calculations/delete").status_code == 303

        upload = client.post(
            f"{web_base}/reports",
            files=[("files", ("unknown.xlsx", b"not excel", "application/octet-stream"))],
        )
        assert upload.status_code == 303

        report = manager_report(); report["report_type"] = "manager"; report["salary_total"] = 70000
        db = SessionLocal()
        period = db.get(Period, period_id)
        employee = Employee(full_name=f"Сотрудник {marker} Тестович")
        report["employee"] = employee.full_name
        calculation = Calculation(period=period, employee=employee, snapshot_json=json.dumps(report, ensure_ascii=False))
        db.add(calculation); db.commit(); calculation_id = calculation.id; db.close()

        assert client.get(f"/calculations/{calculation_id}").status_code == 200
        payment = client.post(f"/calculations/{calculation_id}/additional-payments", data={
            "title": "Доплата", "amount": "100", "comment": "Комментарий",
        })
        assert payment.status_code == 303
        db = SessionLocal(); calculation = db.get(Calculation, calculation_id); payment_id = calculation.additional_payments[0].id; db.close()
        assert client.post(f"/calculations/{calculation_id}/additional-payments/{payment_id}/update", data={
            "title": "Новая доплата", "amount": "200", "comment": "Новый комментарий",
        }).status_code == 303

        adjustment = client.post(f"/calculations/{calculation_id}/adjustments", data={
            "section_code": "profit", "adjustment_type": "bonus", "amount": "50", "comment": "Правка",
        })
        assert adjustment.status_code == 303
        db = SessionLocal(); calculation = db.get(Calculation, calculation_id); adjustment_id = calculation.adjustments[0].id; db.close()
        assert client.post(f"/calculations/{calculation_id}/adjustments/{adjustment_id}/update", data={
            "amount": "60", "comment": "Обновлено",
        }).status_code == 303
        assert client.post(f"/calculations/{calculation_id}/debt-large-items/0/comment", data={"comment": "Оплатят"}).status_code == 303
        assert client.post(f"/calculations/{calculation_id}/debt-large-items/99/comment", data={"comment": "x"}).status_code == 404
        assert client.post(f"/calculations/{calculation_id}/pdf").status_code == 303
        assert client.get(f"/calculations/{calculation_id}/pdf/download").status_code == 200

        assert client.get(f"/api/departments/{code}/periods/{year}/1").status_code == 200
        assert client.get(f"/api/departments/{code}/periods/{year}/1/calculations").status_code == 200
        assert client.get(f"/api/departments/{code}/periods/{year}/1/calculations/{calculation_id}").status_code == 200
        assert client.get(f"/api/departments/{code}/periods/{year}/1/calculations/{calculation_id}").status_code == 200
        assert client.post(f"/api/departments/{code}/periods/{year}/1/calculations/{calculation_id}/pdf").status_code == 200
        assert client.get(f"/api/departments/{code}/periods/{year}/1/calculations/{calculation_id}/pdf/download").status_code == 200
        assert client.post(f"/calculations/{calculation_id}/adjustments/{adjustment_id}/delete").status_code == 303
        assert client.post(f"/calculations/{calculation_id}/additional-payments/{payment_id}/delete").status_code == 303
        assert client.post(f"/admin/api-keys/{api_key_id}/delete").status_code == 303
        assert client.post(f"/admin/users/{user_id}/delete").status_code == 303
        assert client.post(f"/periods/{period_id}/delete").status_code == 303
        assert client.post("/logout").status_code == 303


def test_period_reports_can_be_deleted_one_or_all(tmp_path):
    marker = uuid.uuid4().hex[:8]
    year = 2500 + int(marker[:2], 16)
    with TestClient(app, follow_redirects=False) as client:
        assert client.post("/login", data={
            "username": "admin", "password": "test-admin-password",
        }).status_code == 303
        created = client.post("/periods", data={"year": year, "month": 2})
        assert created.status_code == 303
        period_url = created.headers["location"]

        uploaded = client.post(
            f"{period_url}/reports",
            files=[
                ("files", ("profit.xlsx", b"profit source", "application/octet-stream")),
                ("files", ("debt.xlsx", b"debt source", "application/octet-stream")),
            ],
        )
        assert uploaded.status_code == 303

        db = SessionLocal()
        period = db.query(Period).filter_by(year=year, month=2).one()
        reports = {report.report_type: report for report in period.reports}
        first_report_id = reports["profit"].id
        remaining_report_id = reports["debt"].id
        first_report_path = resolve_service_data_path(reports["profit"].stored_path)
        remaining_report_path = resolve_service_data_path(reports["debt"].stored_path)
        page = client.get(period_url).text
        requirements_table = page.split("Какие отчеты нужно загрузить", 1)[1].split("Загрузка файлов", 1)[0]
        uploaded_files_table = page.split("Загруженные файлы", 1)[1].split("Расчеты", 1)[0]
        assert f"/reports/{first_report_id}/delete" in requirements_table
        assert f"/reports/{remaining_report_id}/delete" in requirements_table
        assert "/reports/delete" in requirements_table
        assert "Удалить" not in uploaded_files_table
        period.reports.extend([
            UploadedReport(
                report_type="cycle", original_filename="missing.xlsx",
                stored_path=str(tmp_path / "missing.xlsx"), file_hash="missing",
            ),
            UploadedReport(
                report_type="communications", original_filename="legacy.xlsx",
                stored_path="", file_hash="legacy",
            ),
        ])
        auto_pdf = tmp_path / "automatic.pdf"
        manual_pdf = tmp_path / "manual.pdf"
        auto_pdf.write_bytes(b"automatic pdf")
        manual_pdf.write_bytes(b"manual pdf")
        period.calculations.extend([
            Calculation(
                employee=Employee(full_name=f"Авто {marker}"),
                snapshot_json=json.dumps({"report_type": "manager"}),
                pdf_path=str(auto_pdf),
            ),
            Calculation(
                employee=Employee(full_name=f"Ручной {marker}"),
                snapshot_json=json.dumps({"report_type": "manual"}),
                pdf_path=str(manual_pdf),
            ),
        ])
        db.commit()
        db.close()

        assert client.post(f"{period_url}/reports/999999/delete").status_code == 404
        deleted_one = client.post(f"{period_url}/reports/{first_report_id}/delete")
        assert deleted_one.status_code == 303
        assert deleted_one.headers["location"].endswith("#reports")
        assert not first_report_path.exists()
        assert remaining_report_path.exists()
        assert auto_pdf.exists()
        assert manual_pdf.exists()

        deleted_all = client.post(f"{period_url}/reports/delete")
        assert deleted_all.status_code == 303
        db = SessionLocal()
        period = db.query(Period).filter_by(year=year, month=2).one()
        assert period.reports == []
        assert len(period.calculations) == 2
        automatic = next(item for item in period.calculations if json.loads(item.snapshot_json).get("report_type") == "manager")
        assert "profit" in json.loads(automatic.stale_sections_json)
        assert any(json.loads(item.snapshot_json).get("report_type") == "manual" for item in period.calculations)
        db.close()
        assert not remaining_report_path.exists()
        assert manual_pdf.exists()
        assert auto_pdf.exists()
        assert client.post(f"{period_url}/reports/delete").status_code == 303


def test_web_and_department_api_error_branches():
    marker = uuid.uuid4().hex[:8]
    year = 2600 + int(marker[:2], 16)
    with TestClient(app, follow_redirects=False) as client:
        client.post("/login", data={"username": "admin", "password": "test-admin-password"})
        db = SessionLocal()
        admin = db.query(User).filter_by(username="admin").one()
        department = db.query(Department).filter_by(code="b2b").one()
        admin_id, department_id = admin.id, department.id
        db.close()
        assert client.post(f"/admin/users/{admin_id}/delete").status_code == 400
        assert client.post(f"/admin/users/{admin_id}/departments", data={"is_admin": "0", "is_active": "0"}).status_code == 400
        assert client.post("/admin/users/999999/delete").status_code == 404
        assert client.post("/admin/api-keys/999999/delete").status_code == 404

        client.post("/admin/api-keys", data={"name": f"errors-{marker}", "department_ids": str(department_id)})
        db = SessionLocal(); key = db.query(ApiKey).filter_by(name=f"errors-{marker}").one()
        client.headers["X-API-Key"] = key.key_secret; db.close()
        created = client.post(f"/api/departments/b2b/periods/{year}/3")
        assert created.status_code == 200
        period_id = created.json()["id"]
        assert client.get(f"/api/departments/b2b/periods/{year}/3").status_code == 200
        assert client.get(f"/api/departments/b2b/periods/{year}/3/validation").status_code == 200
        assert client.post(f"/api/departments/b2b/periods/{year}/3/validate").status_code == 200
        assert client.post(f"/api/departments/b2b/periods/{year}/3/calculate").status_code == 400
        assert client.post(f"/api/departments/b2b/periods/{year}/3/pdf").status_code == 400
        assert client.get("/api/periods/999999").status_code == 404
        assert client.get("/api/periods/2999/12").status_code == 404

        invalid_type = client.post(
            f"/api/departments/b2b/periods/{year}/3/reports/not-a-report",
            files={"file": ("bad.xlsx", b"bad")},
        )
        assert invalid_type.status_code == 400
        assert client.post(
            f"/api/departments/b2b/periods/{year}/3/reports/profit",
            files={"file": ("profit.xlsx", b"broken excel")},
        ).status_code == 200

        db = SessionLocal(); period = db.get(Period, period_id)
        manager = manager_report(); manager["report_type"] = "manager"; manager["salary_total"] = 1
        employee = Employee(full_name=f"Ошибка {marker} Менеджер")
        calculation = Calculation(period=period, employee=employee, snapshot_json=json.dumps(manager, ensure_ascii=False))
        unknown_employee = Employee(full_name=f"Ошибка {marker} Unknown")
        unknown = Calculation(period=period, employee=unknown_employee, snapshot_json=json.dumps({"employee": unknown_employee.full_name, "report_type": "unknown"}, ensure_ascii=False))
        no_pdf_employee = Employee(full_name=f"Ошибка {marker} NoPdf")
        no_pdf = Calculation(period=period, employee=no_pdf_employee, snapshot_json=json.dumps(manager, ensure_ascii=False))
        db.add_all([calculation, unknown, no_pdf]); db.commit()
        calculation_id, unknown_id, no_pdf_id = calculation.id, unknown.id, no_pdf.id
        db.close()

        assert client.post(f"/calculations/{calculation_id}/snapshot", data={"snapshot_json": "{"}).status_code == 400
        assert client.post(f"/calculations/{unknown_id}/pdf").status_code == 400
        assert client.get(f"/calculations/{no_pdf_id}/pdf/download").status_code == 404
        assert client.get("/calculations/999999").status_code == 404
        assert client.post(f"/calculations/{calculation_id}/additional-payments/999999/update", data={"title": "x", "amount": 1}).status_code == 404
        assert client.post(f"/calculations/{calculation_id}/additional-payments/999999/delete").status_code == 404
        assert client.post(f"/calculations/{calculation_id}/adjustments/999999/update", data={"amount": 1}).status_code == 404
        assert client.post(f"/calculations/{calculation_id}/adjustments/999999/delete").status_code == 404
        assert client.get(f"/api/departments/b2b/periods/{year}/3/calculations/{unknown_id}").status_code == 200
        assert client.get(f"/api/departments/b2b/periods/{year}/3/calculations/999999").status_code == 404
        assert client.post(f"/api/departments/b2b/periods/{year}/3/calculations/{unknown_id}/pdf").status_code == 400
        assert client.get(f"/api/departments/b2b/periods/{year}/3/calculations/{no_pdf_id}/pdf/download").status_code == 404
        assert client.post(f"/periods/{period_id}/delete").status_code == 303
