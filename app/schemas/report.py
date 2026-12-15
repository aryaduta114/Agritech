from pydantic import BaseModel


class ParameterSummaryOut(BaseModel):
    """Statistical summary for one monitoring parameter across a period."""

    min: float | None = None
    max: float | None = None
    avg: float | None = None
    valid_count: int = 0


class ReportRowOut(BaseModel):
    """Single physical sensor reading row formatted for monitoring reports."""

    no: int
    recorded_at_utc: str
    recorded_at_wib: str
    suhu_udara: float
    kelembapan_udara: float
    kelembapan_tanah: float | None = None


class MonitoringReportOut(BaseModel):
    """Complete monitoring report payload for UI, CSV, and PDF exports."""

    app_name: str
    title: str
    device_id: str
    start_date: str
    end_date: str
    generated_at_wib: str
    total_readings: int
    suhu_udara: ParameterSummaryOut
    kelembapan_udara: ParameterSummaryOut
    kelembapan_tanah: ParameterSummaryOut
    rows: list[ReportRowOut]
