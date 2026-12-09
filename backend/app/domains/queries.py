from sqlalchemy import select, func, or_

from app.core.errors import require
from app.db.models import (
    Audit,
    ExportJob,
    ImportBatch,
    Ledger,
    Notification,
    PurchaseDocument,
    PurchaseItem,
    SyncRun,
    User,
    Valuation,
)
from app.domains.catalog import CATALOG
from app.domains.common import manager, wire
from app.domains.pricing import purchase_view

READ_MODELS = {
    "ledger": Ledger,
    "users": User,
    "sync-runs": SyncRun,
    "audit-events": Audit,
    "notifications": Notification,
    "imports": ImportBatch,
    "exports": ExportJob,
}


def query_records(db, user, resource, filters, unbounded=False):
    if resource in {"users", "audit-events", "exports"}:
        manager(user)
    require(resource in CATALOG or resource in READ_MODELS or resource == "purchase-in", "页面不存在", 404)
    allowed = {
        "page",
        "page_size",
        "q",
        "sort",
        "direction",
        "active",
        "status",
        "source_status",
        "price_status",
        "price_source",
        "supplier_id",
        "style_code",
        "account_id",
        "subject_id",
        "detail_id",
        "expense_attribution",
        "shop_id",
        "operator_id",
        "reference_no",
        "created_by",
        "entry_from",
        "entry_to",
        "date_from",
        "date_to",
        "amount_min",
        "amount_max",
        "direction_type",
        "is_read",
        "business_type_id",
        "action",
        "actor_id",
        "entity_type",
    }
    require(not set(filters) - allowed, "筛选包含不支持的字段")
    try:
        page, size = int(filters.get("page", 1)), int(filters.get("page_size", 20))
    except ValueError:
        require(False, "分页参数无效")
    require(page >= 1 and 1 <= size <= 100, "分页参数超出范围")
    purchase = resource == "purchase-in"
    model = PurchaseItem if purchase else CATALOG[resource][0] if resource in CATALOG else READ_MODELS[resource]
    query = select(PurchaseItem, PurchaseDocument).join(PurchaseDocument) if purchase else select(model)
    if resource in {"imports", "exports", "notifications"}:
        query = query.where(model.user_id == user.id)
    if resource == "ledger":
        # Deleted originals are audit-only, never leaked through an ordinary finance list or detail.
        query = query.where(Ledger.status != "deleted")
    q = str(filters.get("q", "")).strip()
    if q:
        fields = (
            ["style_code", "sku_id", "name", "properties_value"]
            if purchase
            else [
                k
                for k in [
                    "name",
                    "short_name",
                    "supplier_code",
                    "style_code",
                    "content",
                    "username",
                    "actor_name",
                    "message",
                ]
                if hasattr(model, k)
            ]
        )
        columns = [getattr(model, k) for k in fields]
        if purchase:
            columns += [PurchaseDocument.io_id, PurchaseDocument.supplier_name]
        if columns:
            query = query.where(
                or_(*(col.ilike("%" + q.replace("%", "\\%").replace("_", "\\_") + "%") for col in columns))
            )
    for key in ["supplier_id", "source_status"]:
        if filters.get(key) and purchase:
            query = query.where(getattr(PurchaseDocument, key) == filters[key])
    if purchase and filters.get("business_type_id"):
        from app.db.models import Supplier

        query = query.join(Supplier, PurchaseDocument.supplier_id == Supplier.id).where(
            Supplier.business_type_id == filters["business_type_id"]
        )
    if purchase:
        latest = (
            select(Valuation.id)
            .where(Valuation.item_id == PurchaseItem.id)
            .order_by(Valuation.created_at.desc(), Valuation.id.desc())
            .limit(1)
            .correlate(PurchaseItem)
            .scalar_subquery()
        )
        for key in ["price_status", "price_source"]:
            if filters.get(key):
                query = query.where(
                    select(Valuation.id).where(Valuation.id == latest, getattr(Valuation, key) == filters[key]).exists()
                )
    for key in [
        "style_code",
        "account_id",
        "subject_id",
        "detail_id",
        "expense_attribution",
        "shop_id",
        "operator_id",
        "reference_no",
        "created_by",
        "status",
        "action",
        "actor_id",
        "entity_type",
    ]:
        if filters.get(key) and hasattr(model, key):
            query = query.where(getattr(model, key) == filters[key])
    if resource == "operators" and filters.get("shop_id"):
        from app.db.models import ShopOperator

        query = query.where(
            select(ShopOperator.id)
            .where(
                ShopOperator.operator_id == model.id,
                ShopOperator.shop_id == filters["shop_id"],
                ShopOperator.is_active.is_(True),
            )
            .exists()
        )
    if filters.get("active") in {"true", "false"} and hasattr(model, "is_active"):
        query = query.where(model.is_active.is_(filters["active"] == "true"))
    if resource == "notifications" and filters.get("is_read") in {"true", "false"}:
        query = query.where(Notification.is_read.is_(filters["is_read"] == "true"))
    from datetime import date, datetime, timedelta, time
    from app.core.config import TZ

    date_col = (
        PurchaseDocument.io_date
        if purchase
        else Ledger.actual_date
        if resource == "ledger"
        else (model.created_at if resource in {"audit-events", "sync-runs", "imports", "exports"} else None)
    )
    for key, lower in [("date_from", True), ("date_to", False), ("entry_from", True), ("entry_to", False)]:
        if filters.get(key):
            col = Ledger.entry_date if key.startswith("entry") and resource == "ledger" else date_col
            require(col is not None, "该页面不支持此日期筛选")
            try:
                value = date.fromisoformat(filters[key])
            except ValueError:
                require(False, "日期筛选格式应为 YYYY-MM-DD")
            if resource in {"audit-events", "sync-runs", "imports", "exports"}:
                boundary = datetime.combine(value, time.min, tzinfo=TZ)
                query = query.where(col >= boundary if lower else col < boundary + timedelta(days=1))
            else:
                query = query.where(col >= value if lower else col <= value)
    if resource == "ledger":
        from app.domains.common import decimal

        if filters.get("direction_type") in {"income", "expense"}:
            query = query.where(
                (Ledger.income_amount if filters["direction_type"] == "income" else Ledger.expense_amount).is_not(None)
            )
        for key, lower in [("amount_min", True), ("amount_max", False)]:
            if filters.get(key):
                col = func.coalesce(Ledger.income_amount, Ledger.expense_amount)
                value = decimal(filters[key])
                query = query.where(col >= value if lower else col <= value)
    count = db.scalar(select(func.count()).select_from(query.subquery()))
    default = "io_date" if purchase else "actual_date" if resource == "ledger" else "created_at"
    sort = filters.get("sort", default)
    require(
        sort in {default, "created_at", "updated_at", "name", "short_name", "effective_date", "price", "style_code"},
        "不支持此排序字段",
    )
    col = PurchaseDocument.io_date if purchase and sort == "io_date" else getattr(model, sort, None)
    require(col is not None, "不支持此排序字段")
    query = query.order_by(col.asc() if filters.get("direction") == "asc" else col.desc(), model.id.desc())
    if not unbounded:
        query = query.offset((page - 1) * size).limit(size)
    else:
        require(count <= 100000, "单次导出最多 10 万行，请缩小筛选范围")
    if purchase:
        items = [purchase_view(db, item, document) for item, document in db.execute(query)]
    else:
        items = [wire(obj) for obj in db.scalars(query)]
    if resource == "imports":
        for item in items:
            rows = item.pop("rows")
            item["row_count"] = len(rows)
            item["success_count"] = sum(row.get("state") == "success" for row in rows)
            item["error_count"] = sum(bool(row.get("error")) for row in rows)
    if resource == "ledger":
        from app.db.models import Account, Subject, SubjectDetail, Shop, Operator

        for item in items:
            for attr, cls, name in [
                ("account_id", Account, "short_name"),
                ("subject_id", Subject, "name"),
                ("detail_id", SubjectDetail, "name"),
                ("shop_id", Shop, "name"),
                ("operator_id", Operator, "name"),
                ("created_by", User, "display_name"),
            ]:
                obj = db.get(cls, item[attr]) if item[attr] else None
                item[attr.removesuffix("_id") + "_name"] = getattr(obj, name) if obj else ""
    return {"items": items, "total": count, "page": page, "page_size": size}
