"""The search model chosen in the app, and comparing two of them on a repository

Revision ID: 0041
Revises: 0040
"""

import sqlalchemy as sa
from alembic import op

from repolens import models  # noqa: F401
from repolens.db import Base

revision = "0041"
down_revision = "0040"
branch_labels = None
depends_on = None


def upgrade() -> None:
    Base.metadata.create_all(op.get_bind(), tables=[Base.metadata.tables["search_model"]])
    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("eval_runs")}
    if "kind" not in cols:
        op.add_column("eval_runs", sa.Column("kind", sa.String(length=10), nullable=True))


def downgrade() -> None:
    op.drop_column("eval_runs", "kind")
    op.drop_table("search_model")
