"""Repositories: when each was last checked for changes, and why that check failed

Revision ID: 0042
Revises: 0041
"""

import sqlalchemy as sa
from alembic import op

revision = "0042"
down_revision = "0041"
branch_labels = None
depends_on = None


def upgrade() -> None:
    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("repositories")}
    if "last_checked_at" not in cols:
        op.add_column("repositories", sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True))
    if "check_error" not in cols:
        op.add_column("repositories", sa.Column("check_error", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("repositories", "check_error")
    op.drop_column("repositories", "last_checked_at")
