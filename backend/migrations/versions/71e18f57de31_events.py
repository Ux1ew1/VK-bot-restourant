"""Dated venue announcements and closures."""
import sqlalchemy as sa
from alembic import op

revision = "71e18f57de31"
down_revision = "139caf3163ab"


def upgrade():
    op.create_table(
        "events",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("venue_id", sa.Integer, sa.ForeignKey("venues.id"), nullable=False),
        sa.Column("start", sa.Date, nullable=False),
        sa.Column("end", sa.Date, nullable=False),
        sa.Column("since", sa.String),
        sa.Column("until", sa.String),
        sa.Column("message", sa.String, nullable=False),
        sa.Column("closed", sa.Boolean, nullable=False),
    )


def downgrade():
    op.drop_table("events")
