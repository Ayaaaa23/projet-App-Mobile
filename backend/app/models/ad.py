from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Enum as SqlEnum, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.models.base import Base
from backend.app.models.enums import AdLanguage, AdStatus
from backend.app.models.user import utc_now

if TYPE_CHECKING:
    from backend.app.models.brand import Brand
    from backend.app.models.user import User


def enum_values(enum_type: type[AdLanguage] | type[AdStatus]) -> list[str]:
    return [member.value for member in enum_type]


class Ad(Base):
    __tablename__ = "ads"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    brand_id: Mapped[int] = mapped_column(
        ForeignKey("brands.id", ondelete="CASCADE"), index=True
    )
    language: Mapped[AdLanguage] = mapped_column(
        SqlEnum(
            AdLanguage,
            values_callable=enum_values,
            native_enum=False,
            create_constraint=True,
            name="ad_language",
        )
    )
    slogan: Mapped[str | None] = mapped_column(String(500), nullable=True)
    script: Mapped[str | None] = mapped_column(String(10000), nullable=True)
    voice: Mapped[str | None] = mapped_column(String(120), nullable=True)
    music_style: Mapped[str | None] = mapped_column(String(120), nullable=True)
    music_prompt: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    voice_path: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    music_path: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    audio_path: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[AdStatus] = mapped_column(
        SqlEnum(
            AdStatus,
            values_callable=enum_values,
            native_enum=False,
            create_constraint=True,
            name="ad_status",
        ),
        default=AdStatus.DRAFT,
    )
    error_message: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    user: Mapped["User"] = relationship(back_populates="ads")
    brand: Mapped["Brand"] = relationship(back_populates="ads")
