"""Agent rules: review a pull request when it is merged, and from when

Revision ID: 0043
Revises: 0042
"""

import sqlalchemy as sa
from alembic import op

revision = "0043"
down_revision = "0042"
branch_labels = None
depends_on = None


def upgrade() -> None:
    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("agent_rules")}
    if "on_merge" not in cols:
        op.add_column("agent_rules", sa.Column("on_merge", sa.Boolean(), nullable=False, server_default=sa.false()))
    if "on_merge_since" not in cols:
        op.add_column("agent_rules", sa.Column("on_merge_since", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("agent_rules", "on_merge_since")
    op.drop_column("agent_rules", "on_merge")
