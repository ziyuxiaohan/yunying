from datetime import date
from sqlalchemy import select, func

from app.core.errors import require, BusinessError
from app.db.models import PriceVersion, PurchaseDocument, Supplier
from app.domains.catalog import CATALOG
from app.domains.common import audit, check_version, decimal, get, manager, wire
from app.domains.pricing import pricing_lock, reprice_month


def resource_spec(resource):
    require(resource in CATALOG, "不存在此基础资料类型", 404)
    return CATALOG[resource]


def authorize(user, resource):
    if resource in {"operators", "shop-operators"}:
        manager(user)


def clean(db, resource, data, existing=None):
    _, _, fields, _ = resource_spec(resource)
    allowed = {field.key for field in fields} | {"is_active", "version"}
    require(not set(data) - allowed, "包含不允许修改的字段")
    result = {}
    for field in fields:
        value = data.get(field.key, getattr(existing, field.key, None) if existing else None)
        if value == "":
            value = None
        if field.required:
            require(value is not None, f"{field.label}为必填项")
        if value is not None:
            if field.kind == "money":
                value = decimal(value, 2)
            elif field.kind == "date":
                try:
                    value = date.fromisoformat(str(value))
                except ValueError:
                    raise BusinessError(f"{field.label}请使用 YYYY-MM-DD 日期") from None
            else:
                require(isinstance(value, str), f"{field.label}请使用文本")
                value = value.strip()
                max_length = getattr(model_column(resource, field.key).type, "length", None) or 250
                require(bool(value) and len(value) <= max_length, f"{field.label}不能为空且最多 {max_length} 字")
            if field.options:
                require(value in field.options, f"{field.label}不在允许选项中")
            if field.ref:
                ref_model = CATALOG[field.ref][0]
                # Previously selected inactive reference can remain on an unrelated edit.
                get(db, ref_model, value, active=not (existing and getattr(existing, field.key) == value))
        result[field.key] = value
    if "is_active" in data:
        require(type(data["is_active"]) is bool, "启停状态必须为布尔值")
        result["is_active"] = data["is_active"]
    if resource == "prices":
        require(result["price"] > 0, "采购价格必须大于 0")
        from app.db.models import PurchaseItem

        require(
            db.scalar(
                select(PurchaseItem.id)
                .where(
                    PurchaseItem.style_code == result["style_code"],
                    PurchaseItem.properties_value == result["properties_value"],
                )
                .limit(1)
            ),
            "款式编号与颜色及规格须来自已同步的聚水潭数据",
        )
    return result


def save(db, user, resource, data, key=None, importing=False):
    authorize(user, resource)
    model, _, _, identity = resource_spec(resource)
    if resource in {"prices", "suppliers"}:
        pricing_lock(db)
    obj = db.scalar(select(model).where(model.id == key).with_for_update()) if key else None
    if key:
        require(obj is not None, "记录不存在", 404)
        check_version(obj, data)
    values = clean(db, resource, data, obj)
    if not obj and (resource == "prices" or importing):
        obj = db.scalar(select(model).where(*(getattr(model, k) == values[k] for k in identity)).with_for_update())
    before = wire(obj) if obj else None
    if obj:
        # Natural price keys never change in place: historical valuation remains attributable.
        if resource == "prices":
            require(all(getattr(obj, k) == values[k] for k in identity), "价格识别键不可修改，请新增另一条价格")
        for k, value in values.items():
            setattr(obj, k, value)
        obj.version += 1
    else:
        obj = model(**values)
        db.add(obj)
    db.flush()
    affected = 0
    if resource == "prices":
        revision = PriceVersion(price_id=obj.id, snapshot=wire(obj))
        db.add(revision)
        db.flush()
        affected = reprice_month(db, obj.supplier_id, obj.style_code, obj.properties_value)
    if resource == "suppliers":
        # Explicit source identity, no fuzzy name joins; historic classification is a live relation.
        source_id = obj.source_supplier_id or obj.supplier_code
        collision = db.scalar(
            select(Supplier).where(
                func.coalesce(Supplier.source_supplier_id, Supplier.supplier_code) == source_id, Supplier.id != obj.id
            )
        )
        require(collision is None, "聚水潭供应商ID已关联其他供应商", 409)
        docs = db.scalars(
            select(PurchaseDocument).where(
                PurchaseDocument.source_supplier_id == source_id, PurchaseDocument.supplier_id.is_(None)
            )
        )
        for doc in docs:
            doc.supplier_id = obj.id
        if not before or before.get("source_supplier_id") != source_id:
            affected = reprice_month(db, obj.id)
    audit(db, user, "更新" if before else "新增", resource, obj.id, before, wire(obj))
    db.flush()
    return wire(obj) | {"affected_count": affected}


def remove(db, user, resource, key, version):
    authorize(user, resource)
    model = resource_spec(resource)[0]
    if resource == "prices":
        pricing_lock(db)
    obj = db.scalar(select(model).where(model.id == key).with_for_update())
    require(obj is not None, "记录不存在", 404)
    check_version(obj, {"version": version})
    before = wire(obj)
    # Foreign keys enforce referenced master restrictions; subjects intentionally SET NULL.
    db.delete(obj)
    db.flush()
    audit(db, user, "删除", resource, key, before)
    return {"id": key, "deleted": True}


def model_column(resource, key):
    return CATALOG[resource][0].__table__.columns[key]
