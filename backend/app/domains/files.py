from datetime import timedelta
from io import BytesIO
import hashlib
import os
from zipfile import ZipFile, BadZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.cell import WriteOnlyCell
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.config import PRIVATE
from app.core.errors import BusinessError, require
from app.db.models import ExportJob, ImportBatch, now
from app.domains import master_data
from app.domains.catalog import CATALOG
from app.domains.common import audit, get, manager, wire
from app.domains.queries import query_records


def resolve_row(db, resource, row):
    _, _, fields, _ = CATALOG[resource]
    values = {}
    for field in fields:
        value = row.get(field.label)
        if value is None:
            value = row.get(field.key)
        if value is not None and field.kind == "date":
            value = (
                value.date().isoformat()
                if hasattr(value, "date")
                else value.isoformat()
                if hasattr(value, "isoformat")
                else str(value)
            )
        elif value is not None:
            value = str(value).strip()
        if field.ref and value:
            model = CATALOG[field.ref][0]
            key_col = (
                "supplier_code" if field.ref == "suppliers" else "short_name" if field.ref == "accounts" else "name"
            )
            candidate = db.get(model, value)
            if candidate is None:
                candidate = db.scalar(select(model).where(getattr(model, key_col) == value))
            require(candidate is not None, f"{field.label}未匹配，请填写对应编码或名称")
            value = candidate.id
        values[field.key] = value
    return values


def preview_import(db, user, resource, file):
    require(resource in CATALOG, "仅基础资料支持 xlsx 导入")
    master_data.authorize(user, resource)
    require(file.filename and file.filename.lower().endswith(".xlsx"), "仅支持 .xlsx 文件")
    content = file.file.read(20 * 1024 * 1024 + 1)
    require(len(content) <= 20 * 1024 * 1024, "文件超过 20 MiB，请拆分后导入")
    try:
        with ZipFile(BytesIO(content)) as archive:
            require(sum(m.file_size for m in archive.infolist()) <= 100 * 1024 * 1024, "解压文件超过 100 MiB")
            require(
                not any("vbaProject" in m.filename or "/externalLinks/" in m.filename for m in archive.infolist()),
                "不支持宏或外部链接",
            )
        workbook = load_workbook(BytesIO(content), read_only=True, data_only=False, keep_links=False)
        worksheet = workbook.active
        rows = worksheet.iter_rows()
        header = next(rows, None)
        require(header is not None, "文件没有表头")
        headers = [str(c.value or "").strip() for c in header]
        require(len(headers) <= 50 and len(headers) == len(set(headers)), "表头不可重复且最多50列")
        fields = CATALOG[resource][2]
        for field in fields:
            require(not field.required or field.label in headers or field.key in headers, f"缺少表头：{field.label}")
        results = []
        expected = {}
        for line, cells in enumerate(rows, start=2):
            require(line <= 10002, "每个文件最多 10000 行，请拆分文件")
            if all(c.value is None for c in cells):
                continue
            result = {"row": line, "state": "pending"}
            try:
                require(len(results) < 10000, "每个文件最多 10000 行")
                require(not any(c.data_type == "f" for c in cells), "请将公式转换为字面值后导入")
                raw = dict(zip(headers, [c.value for c in cells]))
                values = resolve_row(db, resource, raw)
                clean = master_data.clean(db, resource, values)
                model, _, _, identity = CATALOG[resource]
                ident = tuple(str(clean[k]) for k in identity)
                target = db.scalar(select(model).where(*(getattr(model, k) == clean[k] for k in identity)))
                result.update(
                    data=wire(clean),
                    identity=list(ident),
                    target_id=target.id if target else None,
                    target_version=target.version if target else None,
                    action="更新" if target or ident in expected else "新增",
                )
                expected[ident] = True
            except BusinessError as exc:
                result.update(error=exc.message, state="error")
            results.append(result)
        workbook.close()
    except BusinessError:
        raise
    except (BadZipFile, ValueError, KeyError, OSError):
        raise BusinessError("无法读取 xlsx，请确认格式或另存为有效工作簿") from None
    require(results, "没有可导入的数据行")
    batch = ImportBatch(user_id=user.id, resource=resource, file_hash=hashlib.sha256(content).hexdigest(), rows=results)
    db.add(batch)
    db.flush()
    audit(db, user, "预览导入", resource, batch.id, after={"rows": len(results)})
    return wire(batch)


def commit_batch(request_db, user, key):
    from app.core.config import SCHEMA
    from app.db.session import engine
    from sqlalchemy import text
    from sqlalchemy.orm import Session

    lock_key = SCHEMA + ":import:" + key
    # Pin the physical connection so the session lock survives per-row commits.
    with engine.connect() as connection:
        require(
            connection.scalar(text("SELECT pg_try_advisory_lock(hashtext(:key))"), {"key": lock_key}),
            "批次正在执行，请稍后查看",
            409,
        )
        connection.commit()
        try:
            with Session(bind=connection, expire_on_commit=False) as db:
                batch = get(db, ImportBatch, key)
                require(batch.user_id == user.id, "无权提交此批次", 403)
                master_data.authorize(user, batch.resource)
                if batch.status == "success":
                    return wire(batch)
                resource, rows = batch.resource, [dict(r) for r in batch.rows]
                model, _, _, identity = CATALOG[resource]
                changed = {}
                for row in rows:
                    if row.get("state") in {"success", "error"}:
                        if row.get("state") == "success":
                            changed[tuple(row["identity"])] = row["result_id"]
                        continue
                    try:
                        with db.begin_nested():
                            clean = master_data.clean(db, resource, row["data"])
                            ident = tuple(row["identity"])
                            target = db.scalar(
                                select(model)
                                .where(*(getattr(model, k) == clean[k] for k in identity))
                                .with_for_update()
                            )
                            if ident not in changed:
                                require(
                                    (target is None and row["target_id"] is None)
                                    or (
                                        target
                                        and target.id == row["target_id"]
                                        and target.version == row["target_version"]
                                    ),
                                    "资料在预览后已变化，请重新上传预览",
                                    409,
                                )
                            result = master_data.save(db, user, resource, clean | {"is_active": True}, importing=True)
                            row.update(state="success", result_id=result["id"])
                            changed[ident] = result["id"]
                    except (BusinessError, IntegrityError) as exc:
                        row.update(
                            state="error",
                            error=exc.message if isinstance(exc, BusinessError) else "唯一键或资料引用冲突",
                        )
                    batch.rows = [dict(r) for r in rows]
                    batch.status = "running"
                    db.commit()
                batch.rows = rows
                batch.status = "partial" if any(r.get("error") for r in rows) else "success"
                audit(db, user, "完成导入", resource, batch.id, after={"status": batch.status})
                db.commit()
                return wire(batch)
        finally:
            connection.execute(text("SELECT pg_advisory_unlock(hashtext(:key))"), {"key": lock_key})
            connection.commit()


def create_export(db, user, body):
    manager(user)
    resource = body.get("resource")
    require(resource in CATALOG or resource in {"ledger", "purchase-in"}, "此类数据不支持导出")
    filters = body.get("filters", {})
    require(isinstance(filters, dict), "筛选参数无效")
    query_records(db, user, resource, filters)
    job = ExportJob(user_id=user.id, resource=resource, filters=filters, expires_at=now() + timedelta(hours=24))
    db.add(job)
    db.flush()
    audit(db, user, "创建导出", resource, job.id, after={"filters": filters})
    return wire(job)


PURCHASE_COLUMNS = [
    ("io_id", "入仓单号"),
    ("supplier_name", "供应商"),
    ("style_code", "款式编号"),
    ("io_date", "入库日期"),
    ("source_status", "来源状态"),
    ("sku_id", "商品编码"),
    ("name", "商品名称"),
    ("properties_value", "颜色及规格"),
    ("qty", "数量"),
    ("supplier_code", "供应商编码"),
    ("supplier_style_code", "供应商款号"),
    ("business_type", "业务类型"),
    ("cost_price", "接口单价"),
    ("unit_price", "最终单价"),
    ("price_source", "价格来源"),
    ("price_status", "价格确认状态"),
    ("amount", "计价金额"),
    ("counts_for_valuation", "是否参与计价"),
]
LEDGER_COLUMNS = [
    ("entry_date", "入账日期"),
    ("actual_date", "实际日期"),
    ("account_name", "账户"),
    ("subject_name", "会计科目"),
    ("detail_name", "二级明细"),
    ("income_amount", "收入金额"),
    ("expense_amount", "支出金额"),
    ("expense_attribution", "费用归属"),
    ("shop_name", "店铺"),
    ("operator_name", "运营"),
    ("content", "内容"),
    ("reference_no", "单据号"),
    ("status", "状态"),
    ("created_by_name", "录入人"),
]


def build_export(db, job):
    from app.db.models import User

    user = get(db, User, job.user_id, active=True)
    manager(user)
    data = query_records(db, user, job.resource, job.filters, unbounded=True)["items"]
    resource = job.resource
    columns = (
        PURCHASE_COLUMNS
        if resource == "purchase-in"
        else LEDGER_COLUMNS
        if resource == "ledger"
        else [(f.key, f.label) for f in CATALOG[resource][2]] + [("is_active", "启用状态")]
    )
    workbook = Workbook(write_only=True)
    sheet = workbook.create_sheet("数据（原值文本）")
    sheet.append([label for _, label in columns])
    for record in data:
        if resource in CATALOG:
            for field in CATALOG[resource][2]:
                if field.ref and record.get(field.key):
                    ref = db.get(CATALOG[field.ref][0], record[field.key])
                    record[field.key] = (
                        getattr(ref, "supplier_code", getattr(ref, "short_name", getattr(ref, "name", "")))
                        if ref
                        else ""
                    )
        row = []
        for key, _ in columns:
            cell = WriteOnlyCell(sheet, value="" if record.get(key) is None else str(record[key]))
            cell.data_type = "s"
            row.append(cell)
        sheet.append(row)
    path = PRIVATE / f"{job.id}.xlsx"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as handle:
        workbook.save(handle)
    job.status = "success"
