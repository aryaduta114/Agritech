import math
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator


def _reject_bool_int(value: Any, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{field_name} harus berupa bilangan bulat valid.")
    return value


def _reject_non_finite_float(value: Any, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field_name} harus berupa angka valid.")
    num = float(value)
    if not math.isfinite(num):
        raise ValueError(f"{field_name} harus berupa angka finite.")
    return num


class DeveloperModeToggleIn(BaseModel):
    """Payload to enable or disable Developer Mode."""

    enabled: bool


class DeveloperModeStatusOut(BaseModel):
    """Current persisted Developer Mode status."""

    enabled: bool
    updated_at_wib: str | None = None


class DeviceDiagnosticsOut(BaseModel):
    """Safe technical diagnostics for the configured ESP32 prototype node."""

    device_id: str
    connection_status: str
    is_online: bool
    last_telemetry_utc: str | None = None
    last_telemetry_wib: str | None = None
    seconds_since_last_telemetry: int | None = None
    stale_threshold_seconds: int
    total_history_rows: int
    firmware_interval_seconds: int
    firmware_http_timeout_seconds: int
    history_interval_seconds: int
    dashboard_poll_ms: int
    ingest_endpoint: str
    transport_mode: str
    command_channel_status: str
    note: str


class SensorDiagnosticItemOut(BaseModel):
    """Status and reading summary for one monitoring sensor."""

    key: str
    name: str
    hardware: str
    gpio: str
    status: str
    status_label: str
    value_display: str
    unit: str
    last_updated_wib: str | None = None
    note: str


class SensorDiagnosticsOut(BaseModel):
    """Diagnostics for all 4 prototype monitoring sensors."""

    device_id: str
    stale_threshold_seconds: int
    sensors: list[SensorDiagnosticItemOut]


class SoilCalibrationUpdateIn(BaseModel):
    """Validated capacitive soil moisture calibration constants (DRY_VAL / WET_VAL)."""

    dry_val: int = Field(..., ge=1, le=4095)
    wet_val: int = Field(..., ge=0, le=4094)

    @field_validator("dry_val", "wet_val", mode="before")
    @classmethod
    def validate_int(cls, v: Any, info) -> int:
        return _reject_bool_int(v, info.field_name)

    @model_validator(mode="after")
    def validate_calibration_span(self) -> "SoilCalibrationUpdateIn":
        if self.wet_val >= self.dry_val:
            raise ValueError("WET_VAL harus lebih kecil daripada DRY_VAL.")
        if (self.dry_val - self.wet_val) < 50:
            raise ValueError("Selisih DRY_VAL dan WET_VAL minimal 50 agar pembacaan stabil.")
        return self


class SoilCalibrationOut(BaseModel):
    """Stored soil calibration parameters and firmware synchronization note."""

    dry_val: int
    wet_val: int
    firmware_default_dry_val: int
    firmware_default_wet_val: int
    requires_firmware_upload: bool
    physical_test_verified: bool
    firmware_note: str
    updated_at_wib: str | None = None


class HardwareTestingOut(BaseModel):
    """Readiness and safety status for prototype hardware testing."""

    pump_status: str
    pump_integrated: bool
    fc37_status: str
    fc37_integrated: bool
    command_channel_ready: bool
    gpio_direct_drive_forbidden: bool
    planned_pump_gpio: int
    planned_fc37_gpio: int
    emergency_off_count: int
    last_emergency_off_wib: str | None = None
    safety_warnings: list[str]


class EmergencyOffOut(BaseModel):
    """Response for safe Emergency OFF action."""

    status: str
    message: str
    physical_pump_activated: bool
    recorded_at_wib: str


class SimulatorStepIn(BaseModel):
    """Synthetic sensor frame for isolated software-only simulator."""

    suhu_udara: float = Field(..., ge=-20.0, le=80.0)
    kelembapan_udara: float = Field(..., ge=0.0, le=100.0)
    kelembapan_tanah: float = Field(..., ge=0.0, le=100.0)
    rain_detected: bool = False

    @field_validator("suhu_udara", "kelembapan_udara", "kelembapan_tanah", mode="before")
    @classmethod
    def validate_finite(cls, v: Any, info) -> float:
        return _reject_non_finite_float(v, info.field_name)


class SimulatorPointOut(BaseModel):
    """One synthetic point inside isolated in-memory simulator buffer."""

    step: int
    timestamp_wib: str
    suhu_udara: float
    kelembapan_udara: float
    kelembapan_tanah: float
    rain_detected: bool
    pump_simulated_on: bool


class SimulatorStateOut(BaseModel):
    """Complete isolated simulator state (never touches physical sensor tables)."""

    is_isolated: bool
    touches_physical_tables: bool
    running: bool
    step_count: int
    current: SimulatorPointOut | None = None
    pump_rule_reason: str
    threshold_statuses: dict[str, str]
    history: list[SimulatorPointOut]


class SystemLogItemOut(BaseModel):
    """One redacted application diagnostic log item."""

    id: int
    timestamp_wib: str
    category: str
    level: str
    source: str
    message: str


class SystemLogsOut(BaseModel):
    """Filtered redacted diagnostic system logs."""

    total: int
    retention_limit: int
    items: list[SystemLogItemOut]


class AdvancedSettingsUpdateIn(BaseModel):
    """Safe diagnostic timing settings (no secrets, no .env, no destructive operations)."""

    stale_threshold_seconds: int = Field(..., ge=5, le=120)
    dashboard_poll_ms: int = Field(..., ge=1000, le=30000)
    log_retention_limit: int = Field(..., ge=50, le=500)

    @field_validator(
        "stale_threshold_seconds",
        "dashboard_poll_ms",
        "log_retention_limit",
        mode="before",
    )
    @classmethod
    def validate_int(cls, v: Any, info) -> int:
        return _reject_bool_int(v, info.field_name)


class AdvancedSettingsOut(BaseModel):
    """Current safe advanced diagnostic settings."""

    stale_threshold_seconds: int
    dashboard_poll_ms: int
    log_retention_limit: int
    updated_at_wib: str | None = None
