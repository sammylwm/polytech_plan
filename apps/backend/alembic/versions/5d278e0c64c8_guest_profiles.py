import sqlalchemy as sa
from alembic import op

revision = "5d278e0c64c8"
down_revision = "d9bf45d54fc8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("is_guest", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("users", "is_guest")
