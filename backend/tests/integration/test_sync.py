from datetime import datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.core.errors import BusinessError
from app.db.models import Notification, PurchaseDocument, PurchaseItem, Setting, SyncRun, Valuation, now
from app.jobs import worker


def test_page_checkpoint_resume_and_exact_source_value(db, admin, monkeypatch):
    from app.integrations.jushuitan import tokens

    monkeypatch.setattr(tokens, "ensure_token", lambda db: None)
    calls = []
    fail = [True]
    begin = now() - timedelta(days=1)
    run = SyncRun(begin_at=begin, end_at=now(), date_type=2)
    db.add(run)
    db.commit()

    def call(self, kind, biz):
        calls.append((kind, biz.get("page_index")))
        if kind == "sku":
            return {"datas": [{"sku_id": "SKU1", "supplier_i_id": "SUP1"}]}
        assert set(biz["statuss"]) == set(worker.STATUSES)
        if biz["page_index"] == 1:
            return {
                "has_next": True,
                "datas": [
                    {
                        "io_id": "SYNC1",
                        "io_date": begin.date().isoformat(),
                        "supplier_id": "S1",
                        "status": "Confirmed",
                        "items": [
                            {
                                "ioi_id": "ROW1",
                                "sku_id": "SKU1",
                                "i_id": "STYLE1",
                                "qty": Decimal("0.1234"),
                                "cost_price": Decimal("1.2345"),
                                "properties_value": "蓝;L",
                                "name": "合成服装",
                            }
                        ],
                    }
                ],
            }
        if fail[0]:
            raise BusinessError("模拟分页中断")
        return {"has_next": False, "datas": None}

    monkeypatch.setattr(worker.Client, "call", call)
    try:
        worker.run_sync(db, run)
    except BusinessError:
        db.rollback()
    assert db.scalar(select(Setting).where(Setting.key == "sync_checkpoint")) is None
    assert db.scalar(select(func.count()).select_from(PurchaseItem)) == 1
    fail[0] = False
    calls.clear()
    worker.run_sync(db, run)
    assert calls == [("purchase", 2)]
    assert run.status == "success"
    assert db.scalar(select(func.count()).select_from(PurchaseItem)) == 1
    assert db.scalar(select(func.count()).select_from(Valuation)) == 1
    assert db.scalar(select(Valuation.amount)) == Decimal("0.15233730")
    assert db.scalar(select(Setting).where(Setting.key == "sync_checkpoint")).value["at"] == run.end_at.isoformat()


def test_four_attempt_bound_retry_time_and_deduplicated_notifications(db, admin, monkeypatch):
    from app.integrations.jushuitan import tokens

    monkeypatch.setattr(tokens, "ensure_token", lambda db: None)

    def fail(self, kind, biz):
        raise BusinessError("合成平台失败")

    monkeypatch.setattr(worker.Client, "call", fail)
    monkeypatch.setitem(worker.ENV, "JST_SYNC_ENABLED", "false")
    run = SyncRun(begin_at=now() - timedelta(hours=1), end_at=now(), date_type=0)
    db.add(run)
    db.commit()
    for attempt in range(1, 5):
        before = datetime.now(run.next_retry_at.tzinfo)
        worker.tick("sync")
        db.expire_all()
        assert run.attempt == attempt
        assert run.next_retry_at >= before + timedelta(minutes=59)
        assert run.status == ("failed" if attempt == 4 else "incomplete")
        run.next_retry_at = now() - timedelta(seconds=1)
        db.commit()
    worker.tick("sync")
    db.expire_all()
    assert run.attempt == 4
    assert db.scalar(select(func.count()).select_from(Notification)) == 1


def test_void_document_with_null_items_survives_backfill(db, admin, monkeypatch):
    """接口实测（2026-12-12）：作废单据返回 items=null；批次不得崩溃，已存明细保留且不计价。"""
    from app.integrations.jushuitan import tokens

    monkeypatch.setattr(tokens, "ensure_token", lambda db: None)
    begin = now() - timedelta(hours=1)
    run = SyncRun(begin_at=begin, end_at=now(), date_type=2)
    db.add(run)
    db.commit()
    item = {
        "ioi_id": "ROW1",
        "sku_id": "SKU1",
        "i_id": "STYLE1",
        "qty": Decimal("2"),
        "cost_price": Decimal("3.5"),
        "properties_value": "蓝;L",
        "name": "合成服装",
    }

    def call(self, kind, biz):
        if kind == "sku":
            return {"datas": [{"sku_id": "SKU1", "supplier_i_id": "SUP1"}]}
        if biz["page_index"] == 1:
            return {
                "has_next": True,
                "datas": [
                    {
                        "io_id": "SYNC-VOID",
                        "io_date": begin.date().isoformat(),
                        "supplier_id": "S1",
                        "status": "Confirmed",
                        "items": [item],
                    }
                ],
            }
        return {
            "has_next": False,
            "datas": [
                {
                    "io_id": "SYNC-VOID",
                    "io_date": begin.date().isoformat(),
                    "supplier_id": "S1",
                    "status": "Delete",
                    "items": None,
                }
            ],
        }

    monkeypatch.setattr(worker.Client, "call", call)
    worker.run_sync(db, run)
    assert run.status == "success"
    document = db.scalar(select(PurchaseDocument).where(PurchaseDocument.io_id == "SYNC-VOID"))
    assert document.source_status == "Delete"
    assert db.scalar(select(func.count()).select_from(PurchaseItem)) == 1
    counts = db.scalars(
        select(Valuation.counts_for_valuation).where(Valuation.item_id == db.scalar(select(PurchaseItem.id)))
    ).all()
    assert sorted(counts, key=str) == [False, True]
    assert db.scalar(
        select(Valuation.amount).where(Valuation.counts_for_valuation.is_(True))
    ) == Decimal("7.0")


def test_confirmed_document_without_item_list_fails_batch(db, admin, monkeypatch):
    """非作废/取消状态缺明细集仍按规范 10.1 标记批次不完整，不静默入库。"""
    from app.integrations.jushuitan import tokens

    monkeypatch.setattr(tokens, "ensure_token", lambda db: None)
    run = SyncRun(begin_at=now() - timedelta(hours=1), end_at=now(), date_type=2)
    db.add(run)
    db.commit()

    def call(self, kind, biz):
        if kind == "sku":
            return {"datas": []}
        return {
            "has_next": False,
            "datas": [
                {
                    "io_id": "SYNC-BROKEN",
                    "io_date": now().date().isoformat(),
                    "supplier_id": "S1",
                    "status": "Confirmed",
                    "items": None,
                }
            ],
        }

    monkeypatch.setattr(worker.Client, "call", call)
    with pytest.raises(BusinessError):
        worker.run_sync(db, run)
    db.rollback()
    assert db.scalar(select(func.count()).select_from(PurchaseItem)) == 0
    assert db.scalar(select(func.count()).select_from(PurchaseDocument)) == 0
