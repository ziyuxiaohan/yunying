from datetime import datetime, timedelta
from sqlalchemy import select, text

from app.core.config import TZ, SCHEMA
from app.db.models import Price, PriceVersion, PurchaseDocument, PurchaseItem, Valuation
from app.domains.common import product, wire


def pricing_lock(db):
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": SCHEMA + ":pricing"})


def calculate(qty, api_price, source_status, candidates):
    if candidates:
        chosen = max(candidates, key=lambda p: (p["effective_date"], p.get("version", 0)))
        unit, source = chosen["price"], "价格表"
    elif api_price is not None and api_price != 0:
        unit, source = api_price, "聚水潭接口"
    else:
        return dict(unit_price=None, amount=None, price_source=None, price_status="待确认", counts_for_valuation=False)
    return dict(
        unit_price=unit,
        amount=product(qty, unit),
        price_source=source,
        price_status="已确认",
        counts_for_valuation=source_status == "Confirmed",
    )


def value_item(db, item, document, reason="来源同步"):
    price = None
    if document.supplier_id:
        price = db.scalar(
            select(Price)
            .where(
                Price.supplier_id == document.supplier_id,
                Price.style_code == item.style_code,
                Price.properties_value == item.properties_value,
                Price.effective_date <= document.io_date,
                Price.is_active.is_(True),
            )
            .order_by(Price.effective_date.desc(), Price.version.desc())
            .limit(1)
        )
    candidates = [dict(price=price.price, effective_date=price.effective_date, version=price.version)] if price else []
    result = calculate(item.qty, item.cost_price, document.source_status, candidates)
    if item.source_missing:
        result["counts_for_valuation"] = False
    revision = (
        db.scalar(
            select(PriceVersion)
            .where(PriceVersion.price_id == price.id)
            .order_by(PriceVersion.created_at.desc(), PriceVersion.id.desc())
            .limit(1)
        )
        if price
        else None
    )
    valuation = Valuation(
        item_id=item.id,
        price_version_id=revision.id if revision else None,
        source_version=item.version,
        reason=reason,
        **result,
    )
    db.add(valuation)
    return valuation


def reprice_month(db, supplier_id, style_code=None, properties_value=None):
    today = datetime.now(TZ).date()
    query = (
        select(PurchaseItem, PurchaseDocument)
        .join(PurchaseDocument)
        .where(
            PurchaseDocument.supplier_id == supplier_id,
            PurchaseDocument.io_date >= today.replace(day=1),
            PurchaseDocument.io_date < (today.replace(day=28) + timedelta(days=4)).replace(day=1),
            PurchaseItem.source_missing.is_(False),
        )
    )
    if style_code:
        query = query.where(PurchaseItem.style_code == style_code, PurchaseItem.properties_value == properties_value)
    count = 0
    for item, document in db.execute(query):
        value_item(db, item, document, "当前月价格表变更")
        count += 1
    return count


def purchase_view(db, item, document):
    from app.db.models import Supplier, BusinessType

    supplier = db.get(Supplier, document.supplier_id) if document.supplier_id else None
    category = db.get(BusinessType, supplier.business_type_id) if supplier else None
    valuation = db.scalar(
        select(Valuation)
        .where(Valuation.item_id == item.id)
        .order_by(Valuation.created_at.desc(), Valuation.id.desc())
        .limit(1)
    )
    data = wire(item) | {
        "io_id": document.io_id,
        "io_date": document.io_date.isoformat(),
        "supplier_id": document.supplier_id,
        "source_supplier_id": document.source_supplier_id,
        "supplier_name": supplier.name if supplier else document.supplier_name,
        "source_status": document.source_status,
        "business_type": category.name if category else None,
        "mapping_status": "已映射" if supplier else "待映射",
        "supplier_code": supplier.supplier_code if supplier else document.source_supplier_id,
    }
    data.pop("source_snapshot", None)
    valuation_data = (
        wire(valuation)
        if valuation
        else dict(price_status="待确认", amount=None, unit_price=None, counts_for_valuation=False, price_source=None)
    )
    for key in ["id", "version", "created_at", "updated_at", "item_id"]:
        valuation_data.pop(key, None)
    data.update(valuation_data)
    data["id"], data["version"] = item.id, item.version
    return data
