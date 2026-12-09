"""Bounded retention cleanup. Run with the maintenance/migration credential, never on page requests."""

import calendar
from datetime import datetime, timedelta
from sqlalchemy import delete
from app.core.config import PRIVATE, TZ
from app.db.models import Audit, ExportJob, Idempotency, ImportBatch, Ledger, LoginAttempt, LoginSession, now


def six_months_before(value):
    absolute = value.year * 12 + value.month - 1 - 6
    year, month = divmod(absolute, 12)
    month += 1
    return value.replace(year=year, month=month, day=min(value.day, calendar.monthrange(year, month)[1]))


def clean(db):
    current = now()
    cutoff = six_months_before(current)
    db.execute(delete(LoginAttempt).where(LoginAttempt.created_at < current - timedelta(days=1)))
    db.execute(delete(LoginSession).where(LoginSession.expires_at < current))
    db.execute(delete(Idempotency).where(Idempotency.created_at < current - timedelta(days=1)))
    db.execute(delete(ImportBatch).where(ImportBatch.updated_at < cutoff))
    db.execute(delete(Ledger).where(Ledger.status.in_(["deleted", "void"]), Ledger.updated_at < cutoff))
    db.execute(delete(Audit).where(Audit.created_at < cutoff))
    for job in db.query(ExportJob).filter(ExportJob.expires_at < current):
        (PRIVATE / f"{job.id}.xlsx").unlink(missing_ok=True)
        db.delete(job)
    db.commit()


def main():
    from sqlalchemy.orm import Session
    from app.db.session import make_engine

    engine = make_engine(migration=True)
    with Session(engine) as db:
        clean(db)
    engine.dispose()
    print("到期审计、作废/删除原内容及临时任务已清理：" + datetime.now(TZ).date().isoformat())


if __name__ == "__main__":
    main()
