"""Persistent, serial, read-only integration worker. Run separately from the HTTP app."""

import calendar
from datetime import datetime, timedelta, timezone
import logging
import time
from sqlalchemy import select, text

from app.core.config import ENV, SCHEMA, TZ
from app.core.errors import BusinessError
from app.db.models import ExportJob, Notification, Setting, SyncPage, SyncRun, User, now
from app.db.session import SessionLocal, engine
from app.domains.common import digest, setting
from app.domains.files import build_export
from app.domains.sync import store_skus, upsert_document
from app.integrations.jushuitan.client import Client, STATUSES

LOG = logging.getLogger("linlin.worker")


def previous_month(value):
    year, month = (value.year - 1, 12) if value.month == 1 else (value.year, value.month - 1)
    return value.replace(year=year, month=month, day=min(value.day, calendar.monthrange(year, month)[1]))


def schedule(db):
    if ENV.get("JST_SYNC_ENABLED", "false").lower() != "true":
        return
    current = datetime.now(TZ)
    checkpoint = setting(db, "sync_checkpoint")
    active = db.scalar(select(SyncRun.id).where(SyncRun.status.in_(["pending", "running", "incomplete"])).limit(1))
    if active:
        return
    last = db.scalar(select(SyncRun).order_by(SyncRun.created_at.desc()).limit(1))
    if last and last.created_at.astimezone(TZ).date() == current.date():
        return
    end = current.replace(hour=0, minute=0, second=0, microsecond=0)
    begin = datetime.fromisoformat(checkpoint["at"]) - timedelta(minutes=5) if checkpoint else previous_month(end)
    db.add(SyncRun(begin_at=begin, end_at=end, date_type=0 if checkpoint else 2))
    db.commit()


def run_sync(db, run):
    from app.integrations.jushuitan.tokens import ensure_token

    client, requests = Client(), 0
    request_budget = int(ENV.get("JST_REQUEST_BUDGET", "20000"))
    run.status, run.attempt = "running", run.attempt + 1
    run.progress = dict(run.progress, attempt_requests=0)
    db.commit()
    ensure_token(db)
    # A PostgreSQL roundtrip uses the connection timezone. Cache keys must be canonical across restarts.
    begin, end = run.begin_at.astimezone(timezone.utc), run.end_at.astimezone(timezone.utc)
    while begin < end:
        window_end = min(begin + timedelta(days=6), end)
        page, hashes = 1, set()
        while True:
            previous = db.scalar(
                select(SyncPage).where(
                    SyncPage.run_id == run.id,
                    SyncPage.window_begin == begin.isoformat(),
                    SyncPage.page == page,
                    SyncPage.complete.is_(True),
                )
            )
            # Cached pages preserve has_next via run progress; replay safely if window ended previously.
            cached = run.progress.get("pages", {}).get(begin.isoformat() + ":" + str(page))
            if previous and cached is not None:
                hashes.add(previous.response_hash)
                if not cached:
                    break
                page += 1
                continue
            if requests >= request_budget:
                raise BusinessError("本批查询达到请求预算，批次不完整")
            data = client.call(
                "purchase",
                {
                    "modified_begin": begin.astimezone(TZ).strftime("%Y-%m-%d %H:%M:%S"),
                    "modified_end": window_end.astimezone(TZ).strftime("%Y-%m-%d %H:%M:%S"),
                    "date_type": run.date_type,
                    "page_index": page,
                    "page_size": 50,
                    "statuss": STATUSES,
                },
            )
            requests += 1
            if type(data.get("has_next")) is not bool or "datas" not in data:
                raise BusinessError("聚水潭分页结构无效，批次不完整")
            rows = data["datas"]
            if rows is None and data["has_next"] is False:
                rows = []
            if not isinstance(rows, list) or (not rows and data["has_next"]):
                raise BusinessError("聚水潭分页数据缺失，批次不完整")
            fingerprint = digest(rows)
            if rows and fingerprint in hashes:
                raise BusinessError("发现重复分页，批次不完整")
            hashes.add(fingerprint)
            skus = sorted(
                {
                    str(item["sku_id"])
                    for doc in rows
                    for item in (doc["items"] if isinstance(doc.get("items"), list) else [])
                    if isinstance(item, dict) and item.get("sku_id") is not None
                }
            )
            sku_map = {}
            for offset in range(0, len(skus), 20):
                if requests >= request_budget:
                    raise BusinessError("商品补全达到批次请求预算")
                sku_data = client.call(
                    "sku", {"sku_ids": ",".join(skus[offset : offset + 20]), "page_index": 1, "page_size": 50}
                )
                requests += 1
                sku_rows = sku_data.get("datas")
                if not isinstance(sku_rows, list):
                    raise BusinessError("商品查询响应不完整")
                sku_map.update(store_skus(db, sku_rows))
            for payload in rows:
                upsert_document(db, payload, sku_map)
            progress = dict(run.progress)
            pages = dict(progress.get("pages", {}))
            pages[begin.isoformat() + ":" + str(page)] = data["has_next"]
            progress.update(
                pages=pages,
                documents=progress.get("documents", 0) + len(rows),
                items=progress.get("items", 0) + sum(len(d["items"]) if isinstance(d.get("items"), list) else 0 for d in rows),
                requests=progress.get("requests", 0) + requests - progress.get("attempt_requests", 0),
                attempt_requests=requests,
                start_ts=data.get("start_ts"),
            )
            run.progress = progress
            db.add(
                SyncPage(
                    run_id=run.id, window_begin=begin.isoformat(), page=page, complete=True, response_hash=fingerprint
                )
            )
            db.commit()
            if not data["has_next"]:
                break
            page += 1
        begin = window_end
    run.status, run.error = "success", None
    checkpoint = db.scalar(select(Setting).where(Setting.key == "sync_checkpoint"))
    value = {"at": run.end_at.isoformat(), "run_id": run.id}
    if checkpoint:
        checkpoint.value = value
    else:
        db.add(Setting(key="sync_checkpoint", value=value))
    db.commit()


def notify_failure(db, run):
    run.status = "failed"
    for user in db.scalars(select(User).where(User.role != "finance", User.is_active.is_(True))):
        if not db.scalar(select(Notification.id).where(Notification.user_id == user.id, Notification.run_id == run.id)):
            db.add(Notification(user_id=user.id, run_id=run.id, message="采购同步四次尝试仍未完成，请查看任务并处理"))


def tick(kind="all"):
    # Distinct locks let export work continue while serial JST synchronization is running.
    with engine.connect() as lock:
        if not lock.scalar(text("SELECT pg_try_advisory_lock(hashtext(:key))"), {"key": SCHEMA + ":worker:" + kind}):
            return
        try:
            with SessionLocal() as db:
                if kind in {"all", "exports"}:
                    export_one(db)
                if kind in {"all", "sync"}:
                    schedule(db)
                    # The lock proves a running task was abandoned by the previous owner.
                    for abandoned in db.scalars(select(SyncRun).where(SyncRun.status == "running")):
                        abandoned.error = "同步执行中断，保留成功页检查点；失败后 1 小时重试"
                        abandoned.status = "incomplete"
                        abandoned.next_retry_at = now() + timedelta(hours=1)
                        if abandoned.attempt >= 4:
                            notify_failure(db, abandoned)
                    db.commit()
                    run = db.scalar(
                        select(SyncRun)
                        .where(
                            SyncRun.status.in_(["pending", "incomplete", "running"]),
                            SyncRun.next_retry_at <= now(),
                            SyncRun.attempt < 4,
                        )
                        .order_by(SyncRun.created_at)
                        .limit(1)
                    )
                    if run:
                        key = run.id
                        try:
                            run_sync(db, run)
                        except Exception as exc:
                            db.rollback()
                            run = db.get(SyncRun, key)
                            run.error = (
                                exc.message if isinstance(exc, BusinessError) else "同步未完成，请保留批次编号并重试"
                            )
                            run.status = "incomplete"
                            run.next_retry_at = now() + timedelta(hours=1)
                            if run.attempt >= 4:
                                notify_failure(db, run)
                            db.commit()
                            LOG.error("sync_failed run_id=%s type=%s", key, type(exc).__name__)
        finally:
            lock.execute(text("SELECT pg_advisory_unlock(hashtext(:key))"), {"key": SCHEMA + ":worker:" + kind})
            lock.commit()


def export_one(db):
    job = db.scalar(
        select(ExportJob).where(ExportJob.status.in_(["pending", "running"])).order_by(ExportJob.created_at).limit(1)
    )
    if not job:
        return
    key = job.id
    try:
        job.status = "running"
        db.commit()
        from app.core.config import PRIVATE

        (PRIVATE / f"{job.id}.xlsx").unlink(missing_ok=True)
        build_export(db, job)
        db.commit()
    except Exception as exc:
        db.rollback()
        job = db.get(ExportJob, key)
        job.status, job.error = "failed", "导出未完成，请调整筛选后重新生成"
        db.commit()
        LOG.error("export_failed job_id=%s type=%s", key, type(exc).__name__)


def main():
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["sync", "exports"], required=True)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    while True:
        try:
            tick(args.mode)
        except Exception as exc:
            LOG.error("worker_tick_failed type=%s", type(exc).__name__)
        time.sleep(10)


if __name__ == "__main__":
    main()
