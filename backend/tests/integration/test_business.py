from datetime import datetime, timedelta
from decimal import Decimal
from io import BytesIO
from uuid import uuid4

from openpyxl import Workbook, load_workbook
from sqlalchemy import select

from app.core.config import TZ
from app.core.security import PASSWORDS
from app.db.models import User, Valuation
from app.domains.sync import upsert_document


def create(client, resource, data, key=None):
    return client.post("/api/v1/" + resource, json=data, headers={"Idempotency-Key": key or str(uuid4())})


def setup_master(client):
    category = create(client, "business-types", {"name": "采购入库"}).json()
    supplier = create(
        client,
        "suppliers",
        {"name": "合成供应商", "supplier_code": "S1", "business_type_id": category["id"], "settlement_type": "现金"},
    ).json()
    account = create(
        client,
        "accounts",
        {
            "short_name": "合成账户",
            "type": "银行",
            "holder": "测试",
            "account_number": "TEST001",
            "bank_name": "测试银行",
            "opening_balance": "100.00",
        },
    ).json()
    subject = create(client, "subjects", {"name": "合成科目"}).json()
    detail = create(client, "subject-details", {"name": "合成明细", "subject_id": subject["id"]}).json()
    today = datetime.now(TZ).date().isoformat()
    assert client.patch("/api/v1/settings/activation", json={"date": today}).status_code == 200
    return category, supplier, account, subject, detail, today


def ledger_row(account, subject, detail, today, **extra):
    return {
        "account_id": account["id"],
        "subject_id": subject["id"],
        "detail_id": detail["id"],
        "entry_date": today,
        "actual_date": today,
        "content": "合成流水",
        "income_amount": "12.50",
        **extra,
    }


def test_auth_csrf_and_finance_roles(client, db, admin):
    category, supplier, account, subject, detail, today = setup_master(client)
    assert client.post("/api/v1/subjects", json={"name": "未受保护"}, headers={"X-CSRF-Token": ""}).status_code == 403
    db.add(
        User(username="finance", display_name="测试财务", role="finance", password_hash=PASSWORDS.hash("TestOnly123"))
    )
    db.commit()
    response = client.post("/api/v1/auth/login", json={"username": "finance", "password": "TestOnly123"})
    client.headers["X-CSRF-Token"] = response.json()["csrf_token"]
    assert client.get("/api/v1/audit-events").status_code == 403
    assert client.get("/api/v1/users").status_code == 403
    assert create(client, "operators", {"name": "无权创建"}).status_code == 403
    assert create(client, "exports", {"resource": "ledger"}).status_code == 403
    assert client.get("/api/v1/user-options").status_code == 200
    entry = create(client, "ledger", ledger_row(account, subject, detail, today)).json()
    assert (
        client.patch(
            "/api/v1/ledger/" + entry["id"], json={"version": entry["version"], "content": "试图修改"}
        ).status_code
        == 403
    )
    assert client.post("/api/v1/ledger/" + entry["id"] + "/void", json={"version": entry["version"]}).status_code == 200


def test_bulk_partial_success_idempotency_balance_and_void(client, db, admin):
    _, _, account, subject, detail, today = setup_master(client)
    valid = ledger_row(account, subject, detail, today)
    good_key, bad_key = str(uuid4()), str(uuid4())
    response = client.post(
        "/api/v1/ledger/bulk",
        json={"rows": [{"key": good_key, "data": valid}, {"key": bad_key, "data": valid | {"income_amount": "1.234"}}]},
    )
    assert response.status_code == 200
    results = response.json()["results"]
    assert [row["success"] for row in results] == [True, False]
    retried = client.post(
        "/api/v1/ledger/bulk",
        json={"rows": [{"key": good_key, "data": valid}, {"key": bad_key, "data": valid | {"income_amount": "0"}}]},
    ).json()["results"]
    assert all(r["success"] for r in retried)
    assert client.get("/api/v1/ledger").json()["total"] == 2
    result = client.get(f"/api/v1/accounts/{account['id']}/balance", params={"date": today}).json()
    assert Decimal(result["balance"]) == Decimal("112.50")
    entry = results[0]["result"]
    assert client.post("/api/v1/ledger/" + entry["id"] + "/void", json={"version": entry["version"]}).status_code == 200
    result = client.get(f"/api/v1/accounts/{account['id']}/balance", params={"date": today}).json()
    assert Decimal(result["balance"]) == Decimal("100")
    yesterday = (datetime.now(TZ).date() - timedelta(days=1)).isoformat()
    assert create(client, "ledger", valid | {"actual_date": yesterday}).status_code == 422


def test_price_supplier_isolation_month_boundary_and_source_correction(client, db, admin):
    category, supplier, _, _, _, today = setup_master(client)
    other = create(
        client,
        "suppliers",
        {
            "name": "另一合成供应商",
            "supplier_code": "S2",
            "business_type_id": category["id"],
            "settlement_type": "月结",
        },
    ).json()
    current = datetime.now(TZ).date()
    previous = current.replace(day=1) - timedelta(days=1)
    for number, day in [(1, current), (2, previous)]:
        upsert_document(
            db,
            {
                "io_id": str(number),
                "io_date": day.isoformat(),
                "supplier_id": "S1",
                "status": "Confirmed",
                "items": [
                    {
                        "ioi_id": str(number),
                        "sku_id": "SKU1",
                        "i_id": "STYLE1",
                        "name": "合成服装",
                        "properties_value": "红;M",
                        "qty": Decimal("0.1234"),
                        "cost_price": Decimal("1.2345"),
                        "cost_amount": Decimal("0.15233730"),
                    }
                ],
            },
            {"SKU1": "SUPSTYLE"},
        )
    db.commit()
    data = client.get("/api/v1/purchase-in").json()["items"]
    assert all(Decimal(r["amount"]) == Decimal("0.15233730") for r in data)
    price = {
        "supplier_id": other["id"],
        "style_code": "STYLE1",
        "supplier_style_code": "SUPSTYLE",
        "properties_value": "红;M",
        "price": "99.00",
        "effective_date": previous.isoformat(),
    }
    assert create(client, "prices", price).status_code == 200
    assert all(r["price_source"] == "聚水潭接口" for r in client.get("/api/v1/purchase-in").json()["items"])
    assert create(client, "prices", price | {"supplier_id": supplier["id"], "price": "2.00"}).status_code == 200
    by_date = {r["io_date"]: r for r in client.get("/api/v1/purchase-in").json()["items"]}
    assert Decimal(by_date[today]["amount"]) == Decimal("0.246800")
    assert Decimal(by_date[previous.isoformat()]["amount"]) == Decimal("0.15233730")
    assert (
        client.patch(
            "/api/v1/suppliers/" + supplier["id"], json={"version": supplier["version"], "name": "已更名合成供应商"}
        ).status_code
        == 200
    )
    assert all(r["supplier_name"] == "已更名合成供应商" for r in client.get("/api/v1/purchase-in").json()["items"])
    # Source cancellation must update a historic record despite the price-change month restriction.
    payload = {
        "io_id": "2",
        "io_date": previous.isoformat(),
        "supplier_id": "S1",
        "status": "Delete",
        "items": [
            {
                "ioi_id": "2",
                "sku_id": "SKU1",
                "i_id": "STYLE1",
                "name": "合成服装",
                "properties_value": "红;M",
                "qty": Decimal("0.1234"),
                "cost_price": Decimal("1.2345"),
            }
        ],
    }
    upsert_document(db, payload, {"SKU1": "SUPSTYLE"})
    db.commit()
    old = next(r for r in client.get("/api/v1/purchase-in").json()["items"] if r["io_id"] == "2")
    assert old["counts_for_valuation"] is False
    assert old["source_changed"] is True
    count = len(list(db.scalars(select(Valuation))))
    upsert_document(db, payload, {"SKU1": "SUPSTYLE"})
    db.flush()
    assert len(list(db.scalars(select(Valuation)))) == count


def test_import_duplicate_order_bad_rows_stale_preview_and_export_literal(client, db, admin, monkeypatch, tmp_path):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["店铺名称"])
    sheet.append(["合成店铺"])
    sheet.append(["合成店铺"])
    sheet.append(["=1+1"])
    stream = BytesIO()
    workbook.save(stream)
    preview = client.post(
        "/api/v1/imports", data={"resource": "shops"}, files={"file": ("shops.xlsx", stream.getvalue())}
    )
    assert preview.status_code == 200
    batch = preview.json()
    assert [r.get("action") for r in batch["rows"][:2]] == ["新增", "更新"]
    committed = client.post(f"/api/v1/imports/{batch['id']}/commit").json()
    assert committed["status"] == "partial"
    assert [r["state"] for r in committed["rows"]] == ["success", "success", "error"]
    assert client.get("/api/v1/shops").json()["total"] == 1
    # Repeating a finished partial batch must not duplicate its successful rows.
    assert client.post(f"/api/v1/imports/{batch['id']}/commit").status_code == 200
    assert client.get("/api/v1/shops").json()["total"] == 1
    shop = client.get("/api/v1/shops").json()["items"][0]
    assert client.patch("/api/v1/shops/" + shop["id"], json={"name": "已改名", "version": 1}).status_code == 409
    from app.domains.files import build_export
    from app.db.models import ExportJob
    import app.domains.files as module

    monkeypatch.setattr(module, "PRIVATE", tmp_path)
    result = create(client, "exports", {"resource": "shops"}).json()
    job = db.get(ExportJob, result["id"])
    build_export(db, job)
    output = load_workbook(tmp_path / f"{job.id}.xlsx", data_only=False)
    assert output.active["A2"].data_type == "s"
    assert output.active["A2"].value == "合成店铺"
    output.close()
