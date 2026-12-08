from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.models.base import Base
from backend.app.models.user import utc_now

if TYPE_CHECKING:
    from backend.app.models.ad import Ad
    from backend.app.models.user import User


class Brand(Base):
    __tablename__ = "brands"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    sector: Mapped[str] = mapped_column(String(80))
    description: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    target: Mapped[str | None] = mapped_column(String(500), nullable=True)
    tone: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )

    user: Mapped["User"] = relationship(back_populates="brands")
    ads: Mapped[list["Ad"]] = relationship(
        back_populates="brand", cascade="all, delete-orphan"
    )
