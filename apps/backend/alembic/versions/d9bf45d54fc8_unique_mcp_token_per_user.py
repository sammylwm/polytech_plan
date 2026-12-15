from alembic import op

revision = "d9bf45d54fc8"
down_revision = "42b8fadc647f"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint("uq_mcp_tokens_user_id", "mcp_tokens", ["user_id"])
    op.drop_index("ix_mcp_tokens_user_id", table_name="mcp_tokens")


def downgrade() -> None:
    op.create_index("ix_mcp_tokens_user_id", "mcp_tokens", ["user_id"])
    op.drop_constraint("uq_mcp_tokens_user_id", "mcp_tokens", type_="unique")
