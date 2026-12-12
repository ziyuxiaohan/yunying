from datetime import datetime
from sqlalchemy import select

from app.core.errors import require
from app.db.models import PurchaseDocument, PurchaseItem, SkuVersion, Supplier
from app.domains.common import audit, decimal, digest, wire
from app.domains.pricing import pricing_lock, value_item


def optional_decimal(value):
    return None if value is None or value == "" else decimal(value)


# 规范 9.3：作废/取消不可计价；接口实测（2026-12-12 回补窗口）作废单据返回 items=null。
VOID_STATUSES = frozenset({"Delete", "Cancelled"})


def upsert_document(db, payload, sku_map):
    require(isinstance(payload, dict) and payload.get("io_id") is not None, "来源缺少单据身份，批次未完成")
    head = {k: v for k, v in payload.items() if k != "items"}
    scope = [str(payload.get(k, "<missing>")) for k in ["co_id", "wms_co_id", "owner_co_id", "io_id"]]
    source_key = digest(scope)
    pricing_lock(db)
    doc = db.scalar(select(PurchaseDocument).where(PurchaseDocument.source_key == source_key).with_for_update())
    supplier_source = str(payload.get("supplier_id", ""))
    supplier = db.scalar(select(Supplier).where(Supplier.source_supplier_id == supplier_source))
    if not supplier:
        supplier = db.scalar(
            select(Supplier).where(Supplier.supplier_code == supplier_source, Supplier.source_supplier_id.is_(None))
        )
    changed_head = doc is not None and doc.source_hash != digest(head)
    before = wire(doc) if changed_head else None
    fields = dict(
        io_id=str(payload["io_id"]),
        io_date=datetime.fromisoformat(str(payload["io_date"])).date(),
        source_supplier_id=supplier_source,
        supplier_name=str(payload.get("supplier_name") or ""),
        supplier_id=supplier.id if supplier else None,
        source_status=str(payload.get("status") or "Unknown"),
        source_modified=str(payload.get("modified", "")),
        source_snapshot=wire(head),
        source_hash=digest(head),
    )
    if doc:
        for k, value in fields.items():
            setattr(doc, k, value)
        if changed_head:
            doc.version += 1
    else:
        doc = PurchaseDocument(source_key=source_key, **fields)
        db.add(doc)
    db.flush()
    if changed_head:
        audit(db, None, "来源单据更正", "purchase-in", doc.id, before, wire(doc))
    from app.integrations.jushuitan.client import STATUSES

    if doc.source_status not in STATUSES:
        from app.db.models import Notification, User

        message = "采购入库出现未知来源状态：" + doc.source_status[:60] + "，已保留原值且不计价，请核对来源枚举"
        for recipient in db.scalars(select(User).where(User.role != "finance", User.is_active.is_(True))):
            if not db.scalar(
                select(Notification.id).where(Notification.user_id == recipient.id, Notification.message == message)
            ):
                db.add(Notification(user_id=recipient.id, message=message))
    rows = payload.get("items")
    if not isinstance(rows, list):
        # 作废/取消单据没有可对照的完整明细集：保留单据头与已存明细，不推断删除语义；
        # 仅当单据头变化时为已存明细生成不计价版本（撤销计价资格，规范 9.3、10.3）。
        require(doc.source_status in VOID_STATUSES, "来源单据明细缺失，无法确定完整明细集")
        if changed_head:
            for existing_item in db.scalars(select(PurchaseItem).where(PurchaseItem.document_id == doc.id)):
                value_item(db, existing_item, doc, "来源作废")
        return 0
    seen = set()
    for row in rows:
        require(row.get("ioi_id") is not None and row.get("sku_id") is not None, "来源缺少明细ID或商品编码")
        identity, sku = str(row["ioi_id"]), str(row["sku_id"])
        require(identity not in seen, "同一单据明细ID重复")
        seen.add(identity)
        item = db.scalar(
            select(PurchaseItem).where(PurchaseItem.document_id == doc.id, PurchaseItem.ioi_id == identity)
        )
        source_changed = item is not None and (item.source_hash != digest(row) or changed_head or item.source_missing)
        old_item = wire(item) if source_changed else None
        new_item = item is None
        values = dict(
            sku_id=sku,
            style_code=str(row.get("i_id") or ""),
            name=str(row.get("name") or ""),
            properties_value=str(row.get("properties_value") or ""),
            qty=decimal(row.get("qty")),
            cost_price=optional_decimal(row.get("cost_price")),
            cost_amount_source=optional_decimal(row.get("cost_amount")),
            supplier_style_code=sku_map.get(sku),
            source_hash=digest(row),
            source_snapshot=wire(row),
            source_missing=False,
        )
        if item:
            for k, value in values.items():
                setattr(item, k, value)
            if source_changed:
                item.version += 1
                item.source_changed = True
        else:
            item = PurchaseItem(document_id=doc.id, ioi_id=identity, **values)
            db.add(item)
        db.flush()
        if new_item or source_changed:
            value_item(db, item, doc, "来源更正" if source_changed else "首次同步")
        if source_changed:
            audit(db, None, "来源明细更正", "purchase-in", item.id, old_item, wire(item))
    # Missing-row semantics are unresolved: keep evidence and fail the batch rather than guess deletion.
    existing = set(db.scalars(select(PurchaseItem.ioi_id).where(PurchaseItem.document_id == doc.id)))
    require(not (existing - seen), "完整单据中发现消失明细，需要核对聚水潭删除语义后处理；水位未推进")
    return len(rows)


def store_skus(db, rows):
    result = {}
    for row in rows:
        sku = str(row.get("sku_id") or "")
        if not sku:
            continue
        fingerprint = digest(row)
        old = db.scalar(
            select(SkuVersion).where(SkuVersion.sku_id == sku).order_by(SkuVersion.created_at.desc()).limit(1)
        )
        if not old or old.source_hash != fingerprint:
            db.add(SkuVersion(sku_id=sku, snapshot=wire(row), source_hash=fingerprint))
        result[sku] = str(row["supplier_i_id"]) if row.get("supplier_i_id") else None
    return result
