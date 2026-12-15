from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database import get_db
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
    return get_latest_sensor_snapshot(db)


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
