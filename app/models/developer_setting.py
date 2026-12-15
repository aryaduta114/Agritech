from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base

DEVELOPER_SINGLETON_KEY = "active"


class DeveloperSetting(Base):
    """Singleton Developer Mode state, calibration parameters, and safe diagnostic settings."""

    __tablename__ = "developer_settings"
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
        default=DEVELOPER_SINGLETON_KEY,
    )
    developer_mode_enabled: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
    )
    soil_dry_val: Mapped[int] = mapped_column(Integer, nullable=False, default=2615)
    soil_wet_val: Mapped[int] = mapped_column(Integer, nullable=False, default=1600)
    stale_threshold_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    dashboard_poll_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=3000)
    log_retention_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=200)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
