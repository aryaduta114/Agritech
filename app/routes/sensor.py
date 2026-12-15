from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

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
    reset_sensor_readings,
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
    """Receive sensor JSON payload from ESP32 or simulator and store in database."""
    snapshot_out, history_recorded = create_sensor_reading(db, payload)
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
) -> ResetResponse:
    """Clear all sensor readings from database to reset dashboard state."""
    return reset_sensor_readings(db)
