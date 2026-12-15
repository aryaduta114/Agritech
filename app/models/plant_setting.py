from datetime import datetime

from sqlalchemy import DateTime, Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base

ACTIVE_SINGLETON_KEY = "active"


class PlantSetting(Base):
    """Singleton active plant profile and monitoring threshold configuration."""

    __tablename__ = "plant_settings"
    __table_args__ = {
        "mysql_engine": "InnoDB",
        "mysql_charset": "utf8mb4",
        "mysql_collate": "utf8mb4_unicode_ci",
    }

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    singleton_key: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        unique=True,
        index=True,
        default=ACTIVE_SINGLETON_KEY,
    )
    plant_name: Mapped[str] = mapped_column(String(120), nullable=False)
    suhu_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    suhu_max: Mapped[float | None] = mapped_column(Float, nullable=True)
    kelembapan_udara_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    kelembapan_udara_max: Mapped[float | None] = mapped_column(Float, nullable=True)
    kelembapan_tanah_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    kelembapan_tanah_max: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
