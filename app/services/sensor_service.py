from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.sensor import SensorLatest, SensorReading
from app.schemas.sensor import (
    ResetResponse,
    SensorCreate,
    SensorHistoryResponse,
    SensorLatestResponse,
    SensorReadingOut,
    format_utc_iso,
)


def _snapshot_to_out(snapshot: SensorLatest) -> SensorReadingOut:
    """Serialize a SensorLatest row to SensorReadingOut."""
    return SensorReadingOut(
        id=snapshot.id,
        device_id=snapshot.device_id,
        suhu_udara=snapshot.suhu_udara,
        kelembapan_udara=snapshot.kelembapan_udara,
        kelembapan_tanah=snapshot.kelembapan_tanah,
        ph_air=snapshot.ph_air,
        is_raining=snapshot.is_raining,
        pump_active=snapshot.pump_active,
        created_at=format_utc_iso(snapshot.updated_at),
    )


def _reading_to_out(reading: SensorReading) -> SensorReadingOut:
    """Serialize a SensorReading history row to SensorReadingOut."""
    return SensorReadingOut(
        id=reading.id,
        device_id=reading.device_id,
        suhu_udara=reading.suhu_udara,
        kelembapan_udara=reading.kelembapan_udara,
        kelembapan_tanah=reading.kelembapan_tanah,
        ph_air=reading.ph_air,
        is_raining=reading.is_raining,
        pump_active=reading.pump_active,
        created_at=format_utc_iso(reading.recorded_at),
    )


def create_sensor_reading(
    db: Session,
    payload: SensorCreate,
    now: datetime | None = None,
) -> tuple[SensorReadingOut, bool]:
    """Upsert sensor_latest and append sensor_readings at most once per 60s per device."""
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is not None:
        server_now = current.astimezone(timezone.utc).replace(tzinfo=None)
    else:
        server_now = current

    snapshot = (
        db.query(SensorLatest)
        .filter(SensorLatest.device_id == payload.device_id)
        .first()
    )
    if snapshot is None:
        snapshot = SensorLatest(
            device_id=payload.device_id,
            suhu_udara=payload.suhu_udara,
            kelembapan_udara=payload.kelembapan_udara,
            kelembapan_tanah=payload.kelembapan_tanah,
            ph_air=payload.ph_air,
            is_raining=payload.is_raining,
            pump_active=payload.pump_active,
            updated_at=server_now,
        )
        db.add(snapshot)
    else:
        snapshot.suhu_udara = payload.suhu_udara
        snapshot.kelembapan_udara = payload.kelembapan_udara
        snapshot.kelembapan_tanah = payload.kelembapan_tanah
        snapshot.ph_air = payload.ph_air
        snapshot.is_raining = payload.is_raining
        snapshot.pump_active = payload.pump_active
        snapshot.updated_at = server_now

    last_history = (
        db.query(SensorReading)
        .filter(SensorReading.device_id == payload.device_id)
        .order_by(SensorReading.recorded_at.desc(), SensorReading.id.desc())
        .first()
    )
    should_record = (
        last_history is None
        or (server_now - last_history.recorded_at).total_seconds()
        >= settings.HISTORY_INTERVAL_SECONDS
    )

    if should_record:
        db.add(
            SensorReading(
                device_id=payload.device_id,
                suhu_udara=payload.suhu_udara,
                kelembapan_udara=payload.kelembapan_udara,
                kelembapan_tanah=payload.kelembapan_tanah,
                ph_air=payload.ph_air,
                is_raining=payload.is_raining,
                pump_active=payload.pump_active,
                recorded_at=server_now,
            )
        )

    db.commit()
    db.refresh(snapshot)
    return _snapshot_to_out(snapshot), should_record


def get_latest_sensor_snapshot(
    db: Session,
    device_id: str | None = None,
) -> SensorLatestResponse:
    """Return only the latest sensor snapshot for the configured device (read-only)."""
    target_device = (device_id or settings.DEFAULT_DEVICE_ID).strip() or settings.DEFAULT_DEVICE_ID
    latest_snapshot = (
        db.query(SensorLatest)
        .filter(SensorLatest.device_id == target_device)
        .order_by(SensorLatest.updated_at.desc(), SensorLatest.id.desc())
        .first()
    )
    if latest_snapshot is not None:
        return SensorLatestResponse(latest=_snapshot_to_out(latest_snapshot))

    latest_history = (
        db.query(SensorReading)
        .filter(SensorReading.device_id == target_device)
        .order_by(SensorReading.id.desc())
        .first()
    )
    return SensorLatestResponse(
        latest=_reading_to_out(latest_history) if latest_history is not None else None
    )


def get_sensor_history(
    db: Session,
    limit: int = settings.HISTORY_LIMIT,
    device_id: str | None = None,
) -> SensorHistoryResponse:
    """Return latest snapshot and recent history for the configured device (read-only)."""
    target_device = (device_id or settings.DEFAULT_DEVICE_ID).strip() or settings.DEFAULT_DEVICE_ID
    latest_snapshot = (
        db.query(SensorLatest)
        .filter(SensorLatest.device_id == target_device)
        .order_by(SensorLatest.updated_at.desc(), SensorLatest.id.desc())
        .first()
    )
    rows = (
        db.query(SensorReading)
        .filter(SensorReading.device_id == target_device)
        .order_by(SensorReading.id.desc())
        .limit(limit)
        .all()
    )
    ordered_rows = list(reversed(rows))
    history = [_reading_to_out(row) for row in ordered_rows]
    latest = (
        _snapshot_to_out(latest_snapshot)
        if latest_snapshot is not None
        else (history[-1] if history else None)
    )
    return SensorHistoryResponse(latest=latest, history=history)


def reset_sensor_readings(db: Session) -> ResetResponse:
    """Clear both sensor_latest and sensor_readings."""
    db.query(SensorLatest).delete()
    db.query(SensorReading).delete()
    db.commit()
    return ResetResponse(
        status="ok",
        message="Semua data sensor berhasil direset.",
    )