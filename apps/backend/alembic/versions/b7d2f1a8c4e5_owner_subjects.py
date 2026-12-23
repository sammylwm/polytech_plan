"""owner subjects

Revision ID: b7d2f1a8c4e5
Revises: a1c4e2f9b6d3
Create Date: 2026-12-08 23:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b7d2f1a8c4e5"
down_revision: str | Sequence[str] | None = "a1c4e2f9b6d3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "owner_subjects",
        sa.Column("owner", sa.String(length=64), nullable=False),
        sa.Column("subjects", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner"),
    )
    op.drop_index(op.f("ix_group_subjects_group"), table_name="group_subjects")
    op.drop_table("group_subjects")


def downgrade() -> None:
    op.create_table(
        "group_subjects",
        sa.Column("group", sa.String(length=64), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("subjects", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("group", "kind"),
    )
    op.create_index(
        op.f("ix_group_subjects_group"), "group_subjects", ["group"], unique=False
    )
    op.drop_table("owner_subjects")
