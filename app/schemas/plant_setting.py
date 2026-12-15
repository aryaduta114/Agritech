from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from app.schemas.sensor import _validate_finite_float

EvaluationCode = Literal["normal", "below_min", "above_max", "not_configured", "unavailable"]


class PlantSettingUpdate(BaseModel):
    """Payload schema for updating the single active plant profile & thresholds."""

    plant_name: str
    suhu_min: float
    suhu_max: float
    kelembapan_udara_min: float
    kelembapan_udara_max: float
    kelembapan_tanah_min: float
    kelembapan_tanah_max: float

    @field_validator("plant_name", mode="before")
    @classmethod
    def validate_plant_name(cls, value: Any) -> str:
        if not isinstance(value, str):
            raise ValueError("Nama/jenis tanaman wajib berupa teks.")
        cleaned = " ".join(value.strip().split())
        if not cleaned or len(cleaned) > 120:
            raise ValueError("Nama/jenis tanaman harus diisi (maksimal 120 karakter).")
        return cleaned

    @field_validator(
        "suhu_min",
        "suhu_max",
        "kelembapan_udara_min",
        "kelembapan_udara_max",
        "kelembapan_tanah_min",
        "kelembapan_tanah_max",
        mode="before",
    )
    @classmethod
    def validate_finite_threshold(cls, value: Any) -> float:
        parsed = _validate_finite_float(value, allow_none=False)
        assert parsed is not None
        return round(parsed, 2)

    @model_validator(mode="after")
    def validate_ranges(self) -> "PlantSettingUpdate":
        if self.suhu_min < -50.0 or self.suhu_max > 100.0:
            raise ValueError("Rentang suhu udara harus berada antara -50°C hingga 100°C.")
        if self.suhu_min >= self.suhu_max:
            raise ValueError("Suhu minimum harus lebih kecil daripada suhu maksimum.")

        for label, low, high in (
            ("Kelembapan udara", self.kelembapan_udara_min, self.kelembapan_udara_max),
            ("Kelembapan tanah", self.kelembapan_tanah_min, self.kelembapan_tanah_max),
        ):
            if low < 0.0 or high > 100.0:
                raise ValueError(f"{label} harus berada dalam rentang 0% hingga 100%.")
            if low >= high:
                raise ValueError(
                    f"{label} minimum harus lebih kecil daripada nilai maksimum."
                )
        return self


class PlantSettingOut(BaseModel):
    """Serialized active plant profile & threshold configuration."""

    configured: bool
    status_label: str
    plant_name: str | None = None
    suhu_min: float | None = None
    suhu_max: float | None = None
    kelembapan_udara_min: float | None = None
    kelembapan_udara_max: float | None = None
    kelembapan_tanah_min: float | None = None
    kelembapan_tanah_max: float | None = None
    updated_at: str | None = None
    updated_at_wib: str | None = None

    model_config = ConfigDict(from_attributes=True)


class ParameterStatusOut(BaseModel):
    """Threshold evaluation result for a single monitoring parameter."""

    status: EvaluationCode
    status_label: str
    value: float | None = None
    min_threshold: float | None = None
    max_threshold: float | None = None


class MonitoringEvaluationOut(BaseModel):
    """Current threshold evaluation for the three active numeric parameters."""

    device_id: str
    configured: bool
    plant_name: str | None = None
    is_stale: bool
    suhu_udara: ParameterStatusOut
    kelembapan_udara: ParameterStatusOut
    kelembapan_tanah: ParameterStatusOut
