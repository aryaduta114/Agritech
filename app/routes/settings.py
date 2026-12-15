from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database import get_db
from app.schemas.plant_setting import (
    MonitoringEvaluationOut,
    PlantSettingOut,
    PlantSettingUpdate,
)
from app.services.activity_service import record_activity
from app.services.auth_service import (
    get_authenticated_session,
    require_authenticated_api,
    require_authenticated_csrf_api,
)
from app.services.developer_service import is_developer_mode_enabled
from app.services.notification_service import sync_sensor_notifications
from app.services.plant_setting_service import (
    evaluate_monitoring_status,
    get_plant_setting,
    upsert_plant_setting,
)

router = APIRouter(tags=["Thresholds"])
templates = Jinja2Templates(directory=str(settings.TEMPLATES_DIR))


@router.get("/settings/thresholds", response_class=HTMLResponse, include_in_schema=False)
def thresholds_page(request: Request, db: Session = Depends(get_db)) -> Response:
    """Render Pengaturan Tanaman & Threshold page for authenticated Pengelola Sistem."""
    session = get_authenticated_session(request, db)
    if session is None:
        return RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)

    setting = get_plant_setting(db)
    return templates.TemplateResponse(
        request=request,
        name="thresholds.html",
        context={
            "csrf_token": session["csrf"],
            "current_user": session["sub"],
            "active_page": "thresholds",
            "page_title": "Pengaturan Tanaman & Threshold",
            "developer_mode_enabled": is_developer_mode_enabled(db),
            "setting": setting.model_dump(),
        },
    )


@router.get("/api/settings/thresholds", response_model=PlantSettingOut)
def read_plant_thresholds(
    db: Session = Depends(get_db),
    _: dict = Depends(require_authenticated_api),
) -> PlantSettingOut:
    """Return active plant profile and threshold settings (read-only)."""
    return get_plant_setting(db)


@router.put("/api/settings/thresholds", response_model=PlantSettingOut)
def update_plant_thresholds(
    payload: PlantSettingUpdate,
    db: Session = Depends(get_db),
    session: dict = Depends(require_authenticated_csrf_api),
) -> PlantSettingOut:
    """Update active plant profile and threshold settings (requires session + CSRF)."""
    was_configured = get_plant_setting(db).configured
    updated = upsert_plant_setting(db, payload)
    action = "threshold_updated" if was_configured else "threshold_created"
    verb = "memperbarui" if was_configured else "membuat"
    record_activity(
        db,
        category="threshold",
        action=action,
        description=(
            f"Pengelola Sistem {verb} profil tanaman '{updated.plant_name}' "
            f"(Suhu {updated.suhu_min}-{updated.suhu_max}°C, "
            f"Udara {updated.kelembapan_udara_min}-{updated.kelembapan_udara_max}%, "
            f"Tanah {updated.kelembapan_tanah_min}-{updated.kelembapan_tanah_max}%)."
        ),
        source=str(session["sub"]),
    )
    sync_sensor_notifications(db)
    return updated


@router.get("/api/monitoring/status", response_model=MonitoringEvaluationOut)
def read_monitoring_evaluation(
    db: Session = Depends(get_db),
    _: dict = Depends(require_authenticated_api),
) -> MonitoringEvaluationOut:
    """Evaluate active sensor readings against configured thresholds (read-only)."""
    return evaluate_monitoring_status(db)
