"""Store the party size separately from public announcements."""
import sqlalchemy as sa
from alembic import op

revision = "48ca95a7102e"
down_revision = "71e18f57de31"


def upgrade():
    op.add_column("events", sa.Column("guests", sa.Integer(), nullable=True))


def downgrade():
    op.drop_column("events", "guests")
