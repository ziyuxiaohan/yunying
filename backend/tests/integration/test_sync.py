from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select

from app.core.errors import BusinessError
from app.db.models import Notification, PurchaseItem, Setting, SyncRun, Valuation, now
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
