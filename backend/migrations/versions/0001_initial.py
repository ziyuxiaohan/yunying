"""Initial isolated operations schema; no pre-existing schema is modified."""

from alembic import op
from migrations.schema_v1 import Base

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    Base.metadata.create_all(op.get_bind())


def downgrade():
    raise RuntimeError("Destructive schema rollback is disabled; restore a verified isolated backup instead")
