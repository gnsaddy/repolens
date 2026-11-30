"""Agent rules: find failed CI runs by asking GitHub, and from when

Revision ID: 0044
Revises: 0043
"""

import sqlalchemy as sa
from alembic import op

revision = "0044"
down_revision = "0043"
branch_labels = None
depends_on = None


def upgrade() -> None:
    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("agent_rules")}
    if "watch_ci" not in cols:
        op.add_column("agent_rules", sa.Column("watch_ci", sa.Boolean(), nullable=False, server_default=sa.false()))
    if "watch_ci_since" not in cols:
        op.add_column("agent_rules", sa.Column("watch_ci_since", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("agent_rules", "watch_ci_since")
    op.drop_column("agent_rules", "watch_ci")
