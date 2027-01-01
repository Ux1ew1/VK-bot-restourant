"""Track guest review and automatic intake."""
import sqlalchemy as sa
from alembic import op

revision = "139caf3163ab"
down_revision = "8e7a7bffd68f"


def upgrade():
    op.add_column("booking_requests", sa.Column("status", sa.String(), nullable=False, server_default="legacy"))
    op.add_column("booking_requests", sa.Column("due_at", sa.Float()))
    op.add_column("booking_requests", sa.Column("notify", sa.Boolean(), nullable=False, server_default="0"))
    op.add_column("booking_requests", sa.Column("last_event", sa.BigInteger()))
    op.create_index("ix_booking_requests_due_at", "booking_requests", ["due_at"])


def downgrade():
    op.drop_index("ix_booking_requests_due_at", table_name="booking_requests")
    for column in ("last_event", "notify", "due_at", "status"):
        op.drop_column("booking_requests", column)
