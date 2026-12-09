"""Link business audit to request identifiers and add listing/version indexes."""

from alembic import op
import sqlalchemy as sa
from app.core.config import SCHEMA

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("audit_events", sa.Column("request_id", sa.String(36), nullable=True), schema=SCHEMA)
    op.create_index("ix_audit_created", "audit_events", ["created_at"], schema=SCHEMA)
    op.create_index("ix_valuation_item_created", "valuation_versions", ["item_id", "created_at", "id"], schema=SCHEMA)
    op.create_index("ix_price_version_created", "price_versions", ["price_id", "created_at", "id"], schema=SCHEMA)
    op.create_index("ix_purchase_date_supplier", "purchase_in_documents", ["io_date", "supplier_id"], schema=SCHEMA)


def downgrade():
    raise RuntimeError("Use a verified restore; destructive rollback is disabled")
