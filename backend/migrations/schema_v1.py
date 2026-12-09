"""Frozen model snapshot for migration 0001; do not edit after release."""

from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.core.config import SCHEMA


def now() -> datetime:
    return datetime.now(timezone.utc)


def fk(table: str, delete: str = "RESTRICT"):
    return ForeignKey(f"{SCHEMA}.{table}.id", ondelete=delete)


class Base(DeclarativeBase):
    metadata = MetaData(schema=SCHEMA)


class Record:
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)
    version: Mapped[int] = mapped_column(Integer, default=1)


class Active:
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class User(Record, Active, Base):
    __tablename__ = "users"
    username: Mapped[str] = mapped_column(String(80), unique=True)
    display_name: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(20))
    password_hash: Mapped[str] = mapped_column(Text)
    __table_args__ = (CheckConstraint("role IN ('supervisor','finance_manager','finance')"),)


class LoginSession(Record, Base):
    __tablename__ = "sessions"
    user_id: Mapped[str] = mapped_column(fk("users"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    csrf_token: Mapped[str] = mapped_column(String(80))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class BusinessType(Record, Active, Base):
    __tablename__ = "business_types"
    name: Mapped[str] = mapped_column(String(100), unique=True)


class Supplier(Record, Active, Base):
    __tablename__ = "suppliers"
    supplier_code: Mapped[str] = mapped_column(String(100), unique=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    settlement_type: Mapped[str] = mapped_column(String(10))
    business_type_id: Mapped[str] = mapped_column(fk("business_types"))
    source_supplier_id: Mapped[str | None] = mapped_column(String(100), unique=True)
    __table_args__ = (CheckConstraint("settlement_type IN ('现金','月结')"),)


class Account(Record, Active, Base):
    __tablename__ = "accounts"
    short_name: Mapped[str] = mapped_column(String(100), unique=True)
    type: Mapped[str] = mapped_column(String(100))
    holder: Mapped[str] = mapped_column(String(100))
    account_number: Mapped[str] = mapped_column(String(200), unique=True)
    bank_name: Mapped[str] = mapped_column(String(200))
    opening_balance: Mapped[Decimal] = mapped_column(Numeric())
    __table_args__ = (CheckConstraint("opening_balance=round(opening_balance,2)"),)


class Subject(Record, Active, Base):
    __tablename__ = "subjects"
    name: Mapped[str] = mapped_column(String(100), unique=True)


class SubjectDetail(Record, Active, Base):
    __tablename__ = "subject_details"
    name: Mapped[str] = mapped_column(String(100), unique=True)
    subject_id: Mapped[str] = mapped_column(fk("subjects", "CASCADE"))


class Shop(Record, Active, Base):
    __tablename__ = "shops"
    name: Mapped[str] = mapped_column(String(100), unique=True)


class Operator(Record, Active, Base):
    __tablename__ = "operators"
    name: Mapped[str] = mapped_column(String(100), unique=True)


class ShopOperator(Record, Active, Base):
    __tablename__ = "shop_operators"
    shop_id: Mapped[str] = mapped_column(fk("shops"))
    operator_id: Mapped[str] = mapped_column(fk("operators"))
    __table_args__ = (UniqueConstraint("shop_id", "operator_id"),)


class Price(Record, Active, Base):
    __tablename__ = "prices"
    supplier_id: Mapped[str] = mapped_column(fk("suppliers"))
    style_code: Mapped[str] = mapped_column(String(150))
    supplier_style_code: Mapped[str] = mapped_column(String(150))
    properties_value: Mapped[str] = mapped_column(String(250))
    effective_date: Mapped[date] = mapped_column(Date)
    price: Mapped[Decimal] = mapped_column(Numeric())
    __table_args__ = (
        UniqueConstraint("supplier_id", "style_code", "properties_value", "effective_date"),
        CheckConstraint("price>0 AND price=round(price,2)"),
    )


class PriceVersion(Record, Base):
    __tablename__ = "price_versions"
    price_id: Mapped[str] = mapped_column(fk("prices", "CASCADE"))
    snapshot: Mapped[dict] = mapped_column(JSONB)


class PurchaseDocument(Record, Base):
    __tablename__ = "purchase_in_documents"
    source_key: Mapped[str] = mapped_column(String(600), unique=True)
    io_id: Mapped[str] = mapped_column(String(150), index=True)
    io_date: Mapped[date] = mapped_column(Date, index=True)
    source_supplier_id: Mapped[str] = mapped_column(String(150), index=True)
    supplier_name: Mapped[str] = mapped_column(String(250))
    supplier_id: Mapped[str | None] = mapped_column(fk("suppliers"))
    source_status: Mapped[str] = mapped_column(String(60), index=True)
    source_modified: Mapped[str | None] = mapped_column(String(100))
    source_snapshot: Mapped[dict] = mapped_column(JSONB)
    source_hash: Mapped[str] = mapped_column(String(64))


class PurchaseItem(Record, Base):
    __tablename__ = "purchase_in_items"
    document_id: Mapped[str] = mapped_column(fk("purchase_in_documents"))
    ioi_id: Mapped[str] = mapped_column(String(150))
    sku_id: Mapped[str] = mapped_column(String(150), index=True)
    style_code: Mapped[str] = mapped_column(String(150), index=True)
    name: Mapped[str] = mapped_column(String(300))
    properties_value: Mapped[str] = mapped_column(String(250))
    supplier_style_code: Mapped[str | None] = mapped_column(String(150))
    qty: Mapped[Decimal] = mapped_column(Numeric())
    cost_price: Mapped[Decimal | None] = mapped_column(Numeric())
    cost_amount_source: Mapped[Decimal | None] = mapped_column(Numeric())
    source_hash: Mapped[str] = mapped_column(String(64))
    source_snapshot: Mapped[dict] = mapped_column(JSONB)
    source_changed: Mapped[bool] = mapped_column(Boolean, default=False)
    source_missing: Mapped[bool] = mapped_column(Boolean, default=False)
    __table_args__ = (UniqueConstraint("document_id", "ioi_id"),)


class Valuation(Record, Base):
    __tablename__ = "valuation_versions"
    item_id: Mapped[str] = mapped_column(fk("purchase_in_items"), index=True)
    price_version_id: Mapped[str | None] = mapped_column(fk("price_versions"))
    unit_price: Mapped[Decimal | None] = mapped_column(Numeric())
    amount: Mapped[Decimal | None] = mapped_column(Numeric())
    price_source: Mapped[str | None] = mapped_column(String(40))
    price_status: Mapped[str] = mapped_column(String(20))
    counts_for_valuation: Mapped[bool] = mapped_column(Boolean)
    source_version: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(100))


class SkuVersion(Record, Base):
    __tablename__ = "sku_source_versions"
    sku_id: Mapped[str] = mapped_column(String(150), index=True)
    snapshot: Mapped[dict] = mapped_column(JSONB)
    source_hash: Mapped[str] = mapped_column(String(64))


class Ledger(Record, Base):
    __tablename__ = "ledger_entries"
    account_id: Mapped[str] = mapped_column(fk("accounts"))
    subject_id: Mapped[str | None] = mapped_column(fk("subjects", "SET NULL"))
    detail_id: Mapped[str | None] = mapped_column(fk("subject_details", "SET NULL"))
    income_amount: Mapped[Decimal | None] = mapped_column(Numeric())
    expense_amount: Mapped[Decimal | None] = mapped_column(Numeric())
    entry_date: Mapped[date] = mapped_column(Date, index=True)
    actual_date: Mapped[date] = mapped_column(Date)
    expense_attribution: Mapped[str | None] = mapped_column(String(20))
    shop_id: Mapped[str | None] = mapped_column(fk("shops"))
    operator_id: Mapped[str | None] = mapped_column(fk("operators"))
    content: Mapped[str] = mapped_column(Text)
    reference_no: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="valid", index=True)
    created_by: Mapped[str] = mapped_column(fk("users"))
    __table_args__ = (
        CheckConstraint("(income_amount IS NULL) <> (expense_amount IS NULL)"),
        CheckConstraint("income_amount IS NULL OR income_amount=round(income_amount,2)"),
        CheckConstraint("expense_amount IS NULL OR expense_amount=round(expense_amount,2)"),
        Index("ix_ledger_account_actual", "account_id", "actual_date"),
    )


class Audit(Record, Base):
    __tablename__ = "audit_events"
    actor_id: Mapped[str | None] = mapped_column(fk("users"))
    actor_name: Mapped[str] = mapped_column(String(100))
    action: Mapped[str] = mapped_column(String(80))
    entity_type: Mapped[str] = mapped_column(String(100))
    entity_id: Mapped[str] = mapped_column(String(150), index=True)
    before: Mapped[dict | None] = mapped_column(JSONB)
    after: Mapped[dict | None] = mapped_column(JSONB)


class Idempotency(Record, Base):
    __tablename__ = "idempotency_keys"
    user_id: Mapped[str] = mapped_column(fk("users"))
    key: Mapped[str] = mapped_column(String(150))
    request_hash: Mapped[str] = mapped_column(String(64))
    response: Mapped[dict] = mapped_column(JSONB)
    __table_args__ = (UniqueConstraint("user_id", "key"),)


class ImportBatch(Record, Base):
    __tablename__ = "import_batches"
    user_id: Mapped[str] = mapped_column(fk("users"))
    resource: Mapped[str] = mapped_column(String(80))
    file_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(40), default="preview")
    rows: Mapped[list] = mapped_column(JSONB)


class ExportJob(Record, Base):
    __tablename__ = "export_jobs"
    user_id: Mapped[str] = mapped_column(fk("users"))
    resource: Mapped[str] = mapped_column(String(80))
    filters: Mapped[dict] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(40), default="pending")
    error: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SyncRun(Record, Base):
    __tablename__ = "sync_runs"
    begin_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    date_type: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(40), default="pending", index=True)
    attempt: Mapped[int] = mapped_column(Integer, default=0)
    next_retry_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    progress: Mapped[dict] = mapped_column(JSONB, default=dict)
    error: Mapped[str | None] = mapped_column(Text)


class SyncPage(Record, Base):
    __tablename__ = "sync_pages"
    run_id: Mapped[str] = mapped_column(fk("sync_runs"))
    window_begin: Mapped[str] = mapped_column(String(50))
    page: Mapped[int] = mapped_column(Integer)
    complete: Mapped[bool] = mapped_column(Boolean, default=False)
    response_hash: Mapped[str] = mapped_column(String(64))
    __table_args__ = (UniqueConstraint("run_id", "window_begin", "page"),)


class Notification(Record, Base):
    __tablename__ = "notifications"
    user_id: Mapped[str] = mapped_column(fk("users"))
    message: Mapped[str] = mapped_column(Text)
    run_id: Mapped[str | None] = mapped_column(fk("sync_runs"))
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
    __table_args__ = (UniqueConstraint("user_id", "run_id"),)


class Setting(Record, Base):
    __tablename__ = "system_settings"
    key: Mapped[str] = mapped_column(String(100), unique=True)
    value: Mapped[dict] = mapped_column(JSONB)


class LoginAttempt(Record, Base):
    __tablename__ = "login_attempts"
    source_hash: Mapped[str] = mapped_column(String(64), index=True)
