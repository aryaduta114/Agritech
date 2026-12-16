from datetime import datetime, timezone

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database import get_db
from app.models.sensor import SensorLatest
from app.schemas.sensor import (
    ResetResponse,
    SensorCreate,
    SensorCreateResponse,
    SensorHistoryResponse,
    SensorLatestResponse,
)
from app.services import (
    create_sensor_reading,
    get_latest_sensor_snapshot,
    get_sensor_history,
    record_activity,
    require_authenticated_csrf_api,
    reset_sensor_readings,
    sync_sensor_notifications,
)

router = APIRouter(prefix="/api/sensor", tags=["Sensor"])

# State kontrol pompa in-memory per device (AUTO / MANUAL)
PUMP_CONTROL_STATE: dict[str, dict] = {
    settings.DEFAULT_DEVICE_ID: {
        "mode": "AUTO",
        "manual_on": False,
    }
}


class PumpCommandIn(BaseModel):
    device_id: str = settings.DEFAULT_DEVICE_ID
    mode: str = "AUTO"
    manual_on: bool = False


def _get_pump_state(device_id: str | None = None) -> dict:
    target = (device_id or settings.DEFAULT_DEVICE_ID).strip() or settings.DEFAULT_DEVICE_ID
    if target not in PUMP_CONTROL_STATE:
        PUMP_CONTROL_STATE[target] = {"mode": "AUTO", "manual_on": False}
    return {"device_id": target, **PUMP_CONTROL_STATE[target]}


@router.get("/pump/command")
def get_pump_command(device_id: str | None = None) -> dict:
    """Return active pump control mode and manual state for ESP32 & dashboard."""
    return _get_pump_state(device_id)


@router.post("/pump/command")
def set_pump_command(
    payload: PumpCommandIn,
    db: Session = Depends(get_db),
) -> dict:
    """Update pump mode (AUTO / MANUAL) and sync pump_active immediately in DB."""
    target = (payload.device_id or settings.DEFAULT_DEVICE_ID).strip() or settings.DEFAULT_DEVICE_ID
    normalized_mode = payload.mode.strip().upper()
    if normalized_mode not in ("AUTO", "MANUAL"):
        normalized_mode = "AUTO"

    manual_state = bool(payload.manual_on) if normalized_mode == "MANUAL" else False
    PUMP_CONTROL_STATE[target] = {
        "mode": normalized_mode,
        "manual_on": manual_state,
    }

    # Langsung perbarui pump_active di sensor_latest agar semua halaman web langsung sinkron
    snapshot = db.query(SensorLatest).filter(SensorLatest.device_id == target).first()
    if snapshot is not None:
        if normalized_mode == "MANUAL":
            snapshot.pump_active = manual_state
        else:
            # Kembalikan evaluasi langsung sesuai aturan AUTO (rain-cut + threshold 30%)
            if snapshot.is_raining is True:
                snapshot.pump_active = False
            elif snapshot.kelembapan_tanah is not None and snapshot.kelembapan_tanah < 30.0:
                snapshot.pump_active = True
            elif snapshot.kelembapan_tanah is not None and snapshot.kelembapan_tanah >= 50.0:
                snapshot.pump_active = False
        snapshot.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
        db.commit()

    return {"status": "ok", **_get_pump_state(target)}


@router.post(
    "",
    response_model=SensorCreateResponse,
    status_code=status.HTTP_201_CREATED,
)
def receive_sensor_data(
    payload: SensorCreate,
    db: Session = Depends(get_db),
) -> SensorCreateResponse:
    """Receive sensor JSON payload from ESP32 on trusted local network without browser session."""
    cmd = _get_pump_state(payload.device_id)
    if cmd["mode"] == "MANUAL":
        payload.pump_active = bool(cmd["manual_on"])

    snapshot_out, history_recorded = create_sensor_reading(db, payload)
    if payload.device_id == settings.DEFAULT_DEVICE_ID:
        sync_sensor_notifications(db)
    return SensorCreateResponse(
        status="ok",
        data=snapshot_out,
        history_recorded=history_recorded,
    )


@router.get("/latest", response_model=SensorLatestResponse)
def read_latest_sensor(
    db: Session = Depends(get_db),
) -> SensorLatestResponse:
    """Return only the latest sensor snapshot (read-only)."""
    res = get_latest_sensor_snapshot(db)
    if res.latest is not None:
        cmd = _get_pump_state(res.latest.device_id)
        if cmd["mode"] == "MANUAL":
            res.latest.pump_active = bool(cmd["manual_on"])
    return res


@router.get("/history", response_model=SensorHistoryResponse)
def read_sensor_history(
    db: Session = Depends(get_db),
) -> SensorHistoryResponse:
    """Return the latest snapshot and the last 20 readings ordered oldest to newest."""
    return get_sensor_history(db)


@router.post("/reset", response_model=ResetResponse)
def reset_sensor_data(
    db: Session = Depends(get_db),
    session: dict = Depends(require_authenticated_csrf_api),
) -> ResetResponse:
    """Clear all sensor readings from database (requires Pengelola Sistem session + CSRF)."""
    result = reset_sensor_readings(db)
    record_activity(
        db,
        category="system",
        action="sensor_reset",
        description="Data sensor_latest dan sensor_readings direset oleh Pengelola Sistem.",
        source=str(session["sub"]),
    )
    return result