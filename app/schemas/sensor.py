import math
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator

from app.core.config import settings


def _validate_finite_float(value: Any, allow_none: bool = False) -> float | None:
    """Reject booleans and non-finite numbers while accepting int/float/numeric strings."""
    if value is None:
        if allow_none:
            return None
        raise ValueError("Nilai sensor wajib diisi.")
    if isinstance(value, bool):
        raise ValueError("Nilai sensor harus berupa angka, bukan boolean.")
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("Nilai sensor harus berupa angka yang valid.") from exc
    if not math.isfinite(parsed):
        raise ValueError("Nilai sensor tidak boleh NaN atau Infinity.")
    return parsed


def _validate_optional_bool(value: Any) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(int(value))
    if isinstance(value, str):
        low = value.strip().lower()
        if low in ("true", "1", "yes", "ya"):
            return True
        if low in ("false", "0", "no", "tidak"):
            return False
    raise ValueError("Nilai status boolean harus berupa true/false atau 1/0.")


def format_utc_iso(dt: datetime) -> str:
    """Format a naive-UTC or aware datetime as an ISO-8601 UTC string."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.isoformat(timespec="seconds").replace("+00:00", "Z")


class SensorCreate(BaseModel):
    """Payload schema for incoming ESP32 or simulator sensor data."""

    device_id: str = settings.DEFAULT_DEVICE_ID
    suhu_udara: float
    kelembapan_udara: float
    kelembapan_tanah: float | None = None
    ph_air: float | None = None
    is_raining: bool | None = None
    pump_active: bool | None = None

    @field_validator("device_id", mode="before")
    @classmethod
    def normalize_device_id(cls, value: Any) -> str:
        if value is None:
            return settings.DEFAULT_DEVICE_ID
        cleaned = str(value).strip()
        return cleaned or settings.DEFAULT_DEVICE_ID

    @field_validator("suhu_udara", "kelembapan_udara", mode="before")
    @classmethod
    def validate_required_float(cls, value: Any) -> float:
        parsed = _validate_finite_float(value, allow_none=False)
        assert parsed is not None
        return parsed

    @field_validator("kelembapan_tanah", "ph_air", mode="before")
    @classmethod
    def validate_optional_float(cls, value: Any) -> float | None:
        return _validate_finite_float(value, allow_none=True)

    @field_validator("is_raining", "pump_active", mode="before")
    @classmethod
    def validate_bool_fields(cls, value: Any) -> bool | None:
        return _validate_optional_bool(value)


class SensorReadingOut(BaseModel):
    """Serialized sensor reading or snapshot record."""

    id: int
    device_id: str
    suhu_udara: float
    kelembapan_udara: float
    kelembapan_tanah: float | None = None
    ph_air: float | None = None
    is_raining: bool | None = None
    pump_active: bool | None = None
    created_at: str

    model_config = ConfigDict(from_attributes=True)


class SensorCreateResponse(BaseModel):
    """Response returned after storing a sensor payload."""

    status: str = "ok"
    data: SensorReadingOut
    history_recorded: bool = True


class SensorHistoryResponse(BaseModel):
    """Response containing the latest snapshot and recent history."""

    latest: SensorReadingOut | None
    history: list[SensorReadingOut]


class SensorLatestResponse(BaseModel):
    """Response containing only the latest sensor snapshot."""

    latest: SensorReadingOut | None


class ResetResponse(BaseModel):
    """Response returned after resetting sensor readings."""

    status: str = "ok"
    message: str