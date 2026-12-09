from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, UploadFile, File, Form
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, text, func

from app.core.config import SECURE_COOKIE
from app.core.errors import require
from app.core.security import PASSWORDS, current_user, login, password_policy, revoke, verify_password
from app.db.models import (
    Audit,
    Idempotency,
    ImportBatch,
    Ledger,
    Notification,
    PurchaseDocument,
    PurchaseItem,
    Setting,
    SyncRun,
    User,
    Valuation,
)
from app.db.session import get_db
from app.domains import ledger, master_data
from app.domains.catalog import CATALOG, metadata
from app.domains.common import audit, check_version, digest, get, manager, wire
from app.domains.queries import query_records

router = APIRouter(prefix="/api/v1")
DB = Annotated[object, Depends(get_db)]
Actor = Annotated[User, Depends(current_user)]


class LoginInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str
    password: str


@router.post("/auth/login")
def sign_in(body: LoginInput, request: Request, response: Response, db: DB):
    user, session, token = login(db, request, body.username, body.password)
    response.set_cookie(
        "linlin_session", token, httponly=True, secure=SECURE_COOKIE, samesite="strict", max_age=28800, path="/"
    )
    return {"user": wire(user), "csrf_token": session.csrf_token}


@router.get("/auth/me")
def me(request: Request, db: DB, user: Actor):
    return {"user": wire(user), "csrf_token": request.state.login_session.csrf_token}


@router.post("/auth/logout")
def logout(request: Request, response: Response, db: DB, user: Actor):
    db.delete(request.state.login_session)
    response.delete_cookie("linlin_session", path="/")
    return {"ok": True}


@router.post("/auth/change-password")
def change_password(body: dict, db: DB, user: Actor):
    require(verify_password(user.password_hash, body.get("current_password", "")), "当前密码不正确")
    password_policy(body.get("new_password"))
    user.password_hash = PASSWORDS.hash(body["new_password"])
    revoke(db, user.id)
    audit(db, user, "修改密码", "users", user.id)
    return {"ok": True}


@router.get("/catalog")
def catalog(db: DB, user: Actor):
    return metadata()


@router.get("/source-options")
def source_options(db: DB, user: Actor, kind: str = "style_code", style_code: str = "", q: str = ""):
    require(kind in {"style_code", "properties_value"}, "选项类型无效")
    column = getattr(PurchaseItem, kind)
    query = select(column).where(column != "", column.ilike("%" + q[:100] + "%"))
    if kind == "properties_value":
        require(style_code, "请先选择款式编号")
        query = query.where(PurchaseItem.style_code == style_code)
    return {"items": list(db.scalars(query.distinct().order_by(column).limit(100)))}


@router.get("/user-options")
def user_options(db: DB, user: Actor, q: str = "", page_size: int = 50, active: str = ""):
    query = select(User).where(User.display_name.ilike("%" + q[:100] + "%"))
    items = db.scalars(query.order_by(User.display_name).limit(min(max(page_size, 1), 100)))
    return {"items": [{"id": row.id, "name": row.display_name} for row in items]}


@router.get("/user-options/{key}")
def user_option(key: str, db: DB, user: Actor):
    obj = get(db, User, key)
    return {"id": obj.id, "name": obj.display_name}


@router.get("/import-templates/{resource}")
def import_template(resource: str, db: DB, user: Actor):
    from io import BytesIO
    from openpyxl import Workbook
    from fastapi.responses import StreamingResponse

    require(resource in CATALOG, "资料类型不存在", 404)
    master_data.authorize(user, resource)
    workbook = Workbook()
    workbook.active.append([f.label for f in CATALOG[resource][2]])
    buffer = BytesIO()
    workbook.save(buffer)
    buffer.seek(0)
    return StreamingResponse(
        buffer,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{resource}-template.xlsx"'},
    )


@router.get("/settings")
def settings(db: DB, user: Actor):
    return {s.key: s.value for s in db.scalars(select(Setting))}


@router.patch("/settings/activation")
def activation(body: dict, db: DB, user: Actor):
    manager(user)
    try:
        value = date.fromisoformat(body.get("date", ""))
    except ValueError:
        require(False, "请填写系统启用日")
    from datetime import datetime
    from app.core.config import TZ

    require(value <= datetime.now(TZ).date(), "启用日不能为未来日期")
    old = db.scalar(select(Setting).where(Setting.key == "activation").with_for_update())
    count = db.scalar(select(func.count()).select_from(Ledger))
    require(not count or (old and old.value.get("date") == value.isoformat()), "已有流水后不可修改启用日")
    before = wire(old)
    if old:
        old.value = {"date": value.isoformat()}
    else:
        old = Setting(key="activation", value={"date": value.isoformat()})
        db.add(old)
    db.flush()
    audit(db, user, "设置启用日", "settings", old.id, before, wire(old))
    return old.value


def idempotent(db, user, request, body, operation):
    key = request.headers.get("idempotency-key")
    require(key and 8 <= len(key) <= 150, "提交缺少有效防重复标识，请刷新后重试")
    hashed = digest({"path": request.url.path, "body": body})
    from app.core.config import SCHEMA

    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": SCHEMA + user.id + key})
    previous = db.scalar(select(Idempotency).where(Idempotency.user_id == user.id, Idempotency.key == key))
    if previous:
        require(previous.request_hash == hashed, "相同提交标识不能用于不同内容", 409)
        return previous.response
    result = wire(operation())
    db.add(Idempotency(user_id=user.id, key=key, request_hash=hashed, response=result))
    db.flush()
    return result


@router.post("/users")
def add_user(body: dict, request: Request, db: DB, user: Actor):
    manager(user)

    def operation():
        require(body.get("role") in {"supervisor", "finance_manager", "finance"}, "角色无效")
        require(
            isinstance(body.get("username"), str) and 1 <= len(body["username"].strip()) <= 80,
            "请填写用户名（最多80字）",
        )
        require(
            isinstance(body.get("display_name"), str) and 1 <= len(body["display_name"].strip()) <= 100,
            "请填写姓名（最多100字）",
        )
        password_policy(body.get("password"))
        obj = User(
            username=body["username"].strip(),
            display_name=body["display_name"].strip(),
            role=body["role"],
            password_hash=PASSWORDS.hash(body["password"]),
        )
        db.add(obj)
        db.flush()
        audit(db, user, "创建账号", "users", obj.id, after=wire(obj))
        return wire(obj)

    return idempotent(db, user, request, body, operation)


@router.patch("/users/{key}")
def edit_user(key: str, body: dict, db: DB, user: Actor):
    manager(user)
    from app.core.config import SCHEMA

    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": SCHEMA + ":users"})
    obj = db.scalar(select(User).where(User.id == key).with_for_update())
    require(obj is not None, "账号不存在", 404)
    check_version(obj, body)
    require(not set(body) - {"version", "role", "is_active", "display_name"}, "账号字段不允许修改")
    before = wire(obj)
    new_role = body.get("role", obj.role)
    active = body.get("is_active", obj.is_active)
    require(new_role in {"supervisor", "finance_manager", "finance"} and type(active) is bool, "角色或启停状态无效")
    if obj.role != "finance" and (new_role == "finance" or not active):
        # Serialize role changes so two simultaneous requests cannot remove the last manager.
        count = db.scalar(
            select(func.count())
            .select_from(User)
            .where(User.role != "finance", User.is_active.is_(True), User.id != key)
        )
        require(count > 0, "至少保留一名启用的主管或财务负责人")
    if body.get("display_name") is not None:
        require(
            isinstance(body["display_name"], str) and 1 <= len(body["display_name"].strip()) <= 100,
            "姓名不能为空或超长",
        )
        obj.display_name = body["display_name"].strip()
    obj.role, obj.is_active, obj.version = new_role, active, obj.version + 1
    revoke(db, obj.id)
    audit(db, user, "修改账号", "users", key, before, wire(obj))
    return wire(obj)


@router.post("/users/{key}/reset-password")
def reset_password(key: str, body: dict, db: DB, user: Actor):
    manager(user)
    obj = get(db, User, key)
    password_policy(body.get("password"))
    obj.password_hash = PASSWORDS.hash(body["password"])
    revoke(db, key)
    audit(db, user, "重置密码", "users", key)
    return {"ok": True}


@router.post("/ledger/bulk")
def ledger_bulk(body: dict, request: Request, db: DB, user: Actor):
    rows = body.get("rows", [])
    require(isinstance(rows, list) and 1 <= len(rows) <= 100, "每批请录入 1–100 行")
    results = []
    from sqlalchemy.exc import IntegrityError
    from app.core.errors import BusinessError

    for index, row in enumerate(rows):
        try:
            with db.begin_nested():
                # A row's key survives a partial retry even if its index changes.
                require(isinstance(row, dict) and isinstance(row.get("key"), str), "每行缺少防重复标识")
                fake_body = row.get("data", {})
                key = row["key"]
                hashed = digest(fake_body)
                db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": user.id + key})
                old = db.scalar(select(Idempotency).where(Idempotency.user_id == user.id, Idempotency.key == key))
                if old:
                    require(old.request_hash == hashed, "本行标识已用于不同内容", 409)
                    result = old.response
                else:
                    result = ledger.save(db, user, fake_body)
                    db.add(Idempotency(user_id=user.id, key=key, request_hash=hashed, response=result))
                db.flush()
            db.commit()
            results.append({"row": index + 1, "key": key, "success": True, "result": result})
        except (BusinessError, IntegrityError) as exc:
            db.rollback()
            results.append(
                {
                    "row": index + 1,
                    "key": row.get("key") if isinstance(row, dict) else None,
                    "success": False,
                    "error": exc.message if isinstance(exc, BusinessError) else "资料关联或唯一键冲突",
                }
            )
    return {"results": results}


@router.get("/accounts/{key}/balance")
def account_balance(key: str, db: DB, user: Actor, date: date):
    return ledger.balance(db, key, date)


@router.post("/ledger/{key}/void")
def void_entry(key: str, body: dict, db: DB, user: Actor):
    return ledger.void(db, user, key, body.get("version"))


@router.get("/purchase-in/{key}")
def purchase_detail(key: str, db: DB, user: Actor):
    from app.domains.pricing import purchase_view

    item = get(db, PurchaseItem, key)
    doc = get(db, PurchaseDocument, item.document_id)
    return purchase_view(db, item, doc) | {
        "versions": [
            wire(v)
            for v in db.scalars(select(Valuation).where(Valuation.item_id == key).order_by(Valuation.created_at.desc()))
        ]
    }


@router.get("/audit-events/{key}")
def audit_detail(key: str, db: DB, user: Actor):
    manager(user)
    return wire(get(db, Audit, key))


@router.get("/sync-runs/{key}")
def run_detail(key: str, db: DB, user: Actor):
    return wire(get(db, SyncRun, key))


@router.post("/sync-runs/{key}/retry")
def retry_run(key: str, db: DB, user: Actor):
    manager(user)
    from app.core.config import SCHEMA

    require(
        db.scalar(text("SELECT pg_try_advisory_xact_lock(hashtext(:key))"), {"key": SCHEMA + ":worker:sync"}),
        "同步任务正在执行，请稍后再试",
        409,
    )
    from app.db.models import now

    obj = get(db, SyncRun, key)
    require(obj.status in {"failed", "incomplete"}, "只能重试未完成或失败任务")
    obj.status, obj.attempt, obj.next_retry_at = "pending", 0, now()
    audit(db, user, "重试同步", "sync-runs", key)
    return wire(obj)


@router.post("/imports")
def import_file(db: DB, user: Actor, resource: Annotated[str, Form()], file: Annotated[UploadFile, File()]):
    from app.domains.files import preview_import

    return preview_import(db, user, resource, file)


@router.get("/imports/{key}")
@router.get("/imports/{key}/preview")
def import_preview(key: str, db: DB, user: Actor):
    obj = get(db, ImportBatch, key)
    require(obj.user_id == user.id, "无权查看此导入批次", 403)
    return wire(obj)


@router.post("/imports/{key}/commit")
def commit_import(key: str, db: DB, user: Actor):
    from app.domains.files import commit_batch

    return commit_batch(db, user, key)


@router.post("/exports")
def export_file(body: dict, request: Request, db: DB, user: Actor):
    manager(user)
    from app.domains.files import create_export

    return idempotent(db, user, request, body, lambda: create_export(db, user, body))


@router.get("/exports/{key}")
def export_status(key: str, db: DB, user: Actor):
    from app.db.models import ExportJob

    manager(user)
    obj = get(db, ExportJob, key)
    require(obj.user_id == user.id, "无权查看此导出任务", 403)
    return wire(obj)


@router.get("/exports/{key}/download")
def export_download(key: str, db: DB, user: Actor):
    from app.core.config import PRIVATE
    from app.db.models import ExportJob, now

    manager(user)
    obj = get(db, ExportJob, key)
    require(
        obj.user_id == user.id and obj.status == "success" and obj.expires_at > now(),
        "文件未完成、已过期或无权下载",
        403,
    )
    path = PRIVATE / f"{obj.id}.xlsx"
    require(path.exists(), "导出文件已清理，请重新生成", 404)
    return FileResponse(path, filename=f"{obj.resource}-{obj.created_at.date()}.xlsx")


@router.patch("/notifications/{key}")
def notification_read(key: str, db: DB, user: Actor):
    obj = get(db, Notification, key)
    require(obj.user_id == user.id, "无权修改其他人的通知", 403)
    obj.is_read = True
    return wire(obj)


@router.get("/{resource}/{key}")
def master_detail(resource: str, key: str, db: DB, user: Actor):
    require(resource in CATALOG, "资料不存在", 404)
    return wire(get(db, CATALOG[resource][0], key))


@router.get("/{resource}")
def listing(resource: str, request: Request, db: DB, user: Actor):
    return query_records(db, user, resource, dict(request.query_params))


@router.post("/{resource}")
def create(resource: str, body: dict, request: Request, db: DB, user: Actor):
    if resource == "ledger":

        def operation():
            return ledger.save(db, user, body)
    else:
        require(resource in CATALOG, "不支持此新增操作", 404)

        def operation():
            return master_data.save(db, user, resource, body)

    return idempotent(db, user, request, body, operation)


@router.patch("/{resource}/{key}")
def update(resource: str, key: str, body: dict, db: DB, user: Actor):
    if resource == "ledger":
        return ledger.save(db, user, body, key)
    require(resource in CATALOG, "不支持此修改操作", 404)
    return master_data.save(db, user, resource, body, key)


@router.delete("/{resource}/{key}")
def remove(resource: str, key: str, db: DB, user: Actor, version: int):
    if resource == "ledger":
        return ledger.void(db, user, key, version, deleted=True)
    require(resource in CATALOG, "不支持此删除操作", 404)
    return master_data.remove(db, user, resource, key, version)
