from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base


class SensorLatest(Base):
    """Latest sensor snapshot per device, updated on every valid payload."""

    __tablename__ = "sensor_latest"
    __table_args__ = {
        "mysql_engine": "InnoDB",
        "mysql_charset": "utf8mb4",
        "mysql_collate": "utf8mb4_unicode_ci",
    }

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    device_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    suhu_udara: Mapped[float] = mapped_column(Float, nullable=False)
    kelembapan_udara: Mapped[float] = mapped_column(Float, nullable=False)
    kelembapan_tanah: Mapped[float | None] = mapped_column(Float, nullable=True)
    ph_air: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_raining: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    pump_active: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    sampled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class SensorReading(Base):
    """Append-only sensor history stored at most once per 60 seconds per device."""

    __tablename__ = "sensor_readings"
    __table_args__ = (
        Index("ix_sensor_readings_device_recorded", "device_id", "recorded_at"),
        {
            "mysql_engine": "InnoDB",
            "mysql_charset": "utf8mb4",
            "mysql_collate": "utf8mb4_unicode_ci",
        },
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    device_id: Mapped[str] = mapped_column(String(64), nullable=False)
    suhu_udara: Mapped[float] = mapped_column(Float, nullable=False)
    kelembapan_udara: Mapped[float] = mapped_column(Float, nullable=False)
    kelembapan_tanah: Mapped[float | None] = mapped_column(Float, nullable=True)
    ph_air: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_raining: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    pump_active: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    sampled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)