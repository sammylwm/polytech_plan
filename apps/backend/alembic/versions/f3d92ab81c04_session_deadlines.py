import sqlalchemy as sa
from alembic import op

revision = "f3d92ab81c04"
down_revision = "d864ea953c21"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "deadlines",
        sa.Column("session", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("deadlines", "session")
