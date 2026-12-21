from datetime import time

from sqlalchemy import BigInteger, Boolean, String, Time, false
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class User(Base):
    tg_uid: Mapped[int] = mapped_column(BigInteger, unique=True)
    group: Mapped[str] = mapped_column(String(64))
    reminder_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    reminder_time: Mapped[time] = mapped_column(Time, default=time(8, 0))
    is_guest: Mapped[bool] = mapped_column(Boolean, server_default=false())
    fio: Mapped[str] = mapped_column(String)
