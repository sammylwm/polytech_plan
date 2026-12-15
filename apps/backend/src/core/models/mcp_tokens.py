from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, declared_attr, mapped_column

from .base import Base


class McpToken(Base):
    __table_args__ = (UniqueConstraint("user_id", name="uq_mcp_tokens_user_id"),)

    @declared_attr.directive
    def __tablename__(cls) -> str:
        return "mcp_tokens"

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
