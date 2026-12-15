from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.plant_setting import ACTIVE_SINGLETON_KEY, PlantSetting
from app.models.sensor import SensorLatest, SensorReading
from app.schemas.plant_setting import (
    MonitoringEvaluationOut,
    ParameterStatusOut,
    PlantSettingOut,
    PlantSettingUpdate,
)
from app.schemas.sensor import format_utc_iso

JAKARTA_TZ = timezone(timedelta(hours=7))


def format_wib_datetime(dt: datetime) -> str:
    """Format naive-UTC or aware datetime into Asia/Jakarta WIB display string."""
    if dt.tzinfo is None:
        dt_utc = dt.replace(tzinfo=timezone.utc)
    else:
        dt_utc = dt.astimezone(timezone.utc)
    dt_wib = dt_utc.astimezone(JAKARTA_TZ)
    return dt_wib.strftime("%d-%m-%Y %H:%M:%S WIB")


def _is_setting_complete(row: PlantSetting | None) -> bool:
    if row is None or not (row.plant_name or "").strip():
        return False
    fields = (
        row.suhu_min,
        row.suhu_max,
        row.kelembapan_udara_min,
        row.kelembapan_udara_max,
        row.kelembapan_tanah_min,
        row.kelembapan_tanah_max,
    )
    return all(val is not None for val in fields)


def _row_to_out(row: PlantSetting | None) -> PlantSettingOut:
    if not _is_setting_complete(row):
        return PlantSettingOut(
            configured=False,
            status_label="Belum Dikonfigurasi",
            plant_name=row.plant_name if row and row.plant_name else None,
            suhu_min=row.suhu_min if row else None,
            suhu_max=row.suhu_max if row else None,
            kelembapan_udara_min=row.kelembapan_udara_min if row else None,
            kelembapan_udara_max=row.kelembapan_udara_max if row else None,
            kelembapan_tanah_min=row.kelembapan_tanah_min if row else None,
            kelembapan_tanah_max=row.kelembapan_tanah_max if row else None,
            updated_at=format_utc_iso(row.updated_at) if row else None,
            updated_at_wib=format_wib_datetime(row.updated_at) if row else None,
        )
    assert row is not None
    return PlantSettingOut(
        configured=True,
        status_label="Terkonfigurasi",
        plant_name=row.plant_name,
        suhu_min=row.suhu_min,
        suhu_max=row.suhu_max,
        kelembapan_udara_min=row.kelembapan_udara_min,
        kelembapan_udara_max=row.kelembapan_udara_max,
        kelembapan_tanah_min=row.kelembapan_tanah_min,
        kelembapan_tanah_max=row.kelembapan_tanah_max,
        updated_at=format_utc_iso(row.updated_at),
        updated_at_wib=format_wib_datetime(row.updated_at),
    )


def get_plant_setting(db: Session) -> PlantSettingOut:
    """Return the active plant profile & threshold configuration without fabricated defaults."""
    row = (
        db.query(PlantSetting)
        .filter(PlantSetting.singleton_key == ACTIVE_SINGLETON_KEY)
        .first()
    )
    return _row_to_out(row)


def upsert_plant_setting(
    db: Session,
    payload: PlantSettingUpdate,
    now: datetime | None = None,
) -> PlantSettingOut:
    """Save or update the singleton active plant profile & thresholds."""
    current = now or datetime.now(timezone.utc)
    server_now = (
        current.astimezone(timezone.utc).replace(tzinfo=None)
        if current.tzinfo is not None
        else current
    )

    row = (
        db.query(PlantSetting)
        .filter(PlantSetting.singleton_key == ACTIVE_SINGLETON_KEY)
        .first()
    )
    if row is None:
        row = PlantSetting(
            singleton_key=ACTIVE_SINGLETON_KEY,
            plant_name=payload.plant_name,
            suhu_min=payload.suhu_min,
            suhu_max=payload.suhu_max,
            kelembapan_udara_min=payload.kelembapan_udara_min,
            kelembapan_udara_max=payload.kelembapan_udara_max,
            kelembapan_tanah_min=payload.kelembapan_tanah_min,
            kelembapan_tanah_max=payload.kelembapan_tanah_max,
            created_at=server_now,
            updated_at=server_now,
        )
        db.add(row)
    else:
        row.plant_name = payload.plant_name
        row.suhu_min = payload.suhu_min
        row.suhu_max = payload.suhu_max
        row.kelembapan_udara_min = payload.kelembapan_udara_min
        row.kelembapan_udara_max = payload.kelembapan_udara_max
        row.kelembapan_tanah_min = payload.kelembapan_tanah_min
        row.kelembapan_tanah_max = payload.kelembapan_tanah_max
        row.updated_at = server_now

    db.commit()
    db.refresh(row)
    return _row_to_out(row)


def _evaluate_param(
    value: float | None,
    min_val: float | None,
    max_val: float | None,
    is_stale: bool,
) -> ParameterStatusOut:
    if min_val is None or max_val is None:
        return ParameterStatusOut(
            status="not_configured",
            status_label="Belum dikonfigurasi",
            value=value,
            min_threshold=min_val,
            max_threshold=max_val,
        )
    if is_stale or value is None:
        return ParameterStatusOut(
            status="unavailable",
            status_label="Data tidak tersedia",
            value=None if is_stale else value,
            min_threshold=min_val,
            max_threshold=max_val,
        )
    if value < min_val:
        return ParameterStatusOut(
            status="below_min",
            status_label="Di bawah batas",
            value=value,
            min_threshold=min_val,
            max_threshold=max_val,
        )
    if value > max_val:
        return ParameterStatusOut(
            status="above_max",
            status_label="Di atas batas",
            value=value,
            min_threshold=min_val,
            max_threshold=max_val,
        )
    return ParameterStatusOut(
        status="normal",
        status_label="Normal",
        value=value,
        min_threshold=min_val,
        max_threshold=max_val,
    )


def evaluate_monitoring_status(
    db: Session,
    now: datetime | None = None,
    stale_seconds: int = 10,
    device_id: str | None = None,
) -> MonitoringEvaluationOut:
    """Evaluate active sensor values for DEFAULT_DEVICE_ID against stored thresholds."""
    target_device = (device_id or settings.DEFAULT_DEVICE_ID).strip() or settings.DEFAULT_DEVICE_ID
    setting = get_plant_setting(db)

    current = now or datetime.now(timezone.utc)
    now_utc = (
        current.astimezone(timezone.utc).replace(tzinfo=None)
        if current.tzinfo is not None
        else current
    )

    snapshot = (
        db.query(SensorLatest)
        .filter(SensorLatest.device_id == target_device)
        .order_by(SensorLatest.updated_at.desc(), SensorLatest.id.desc())
        .first()
    )
    if snapshot is not None:
        suhu = snapshot.suhu_udara
        hum = snapshot.kelembapan_udara
        soil = snapshot.kelembapan_tanah
        ts = snapshot.updated_at
    else:
        latest_reading = (
            db.query(SensorReading)
            .filter(SensorReading.device_id == target_device)
            .order_by(SensorReading.id.desc())
            .first()
        )
        if latest_reading is not None:
            suhu = latest_reading.suhu_udara
            hum = latest_reading.kelembapan_udara
            soil = latest_reading.kelembapan_tanah
            ts = latest_reading.recorded_at
        else:
            suhu = None
            hum = None
            soil = None
            ts = None

    is_stale = ts is None or (now_utc - ts).total_seconds() > stale_seconds

    return MonitoringEvaluationOut(
        device_id=target_device,
        configured=setting.configured,
        plant_name=setting.plant_name,
        is_stale=is_stale,
        suhu_udara=_evaluate_param(suhu, setting.suhu_min, setting.suhu_max, is_stale),
        kelembapan_udara=_evaluate_param(
            hum,
            setting.kelembapan_udara_min,
            setting.kelembapan_udara_max,
            is_stale,
        ),
        kelembapan_tanah=_evaluate_param(
            soil,
            setting.kelembapan_tanah_min,
            setting.kelembapan_tanah_max,
            is_stale,
        ),
    )
