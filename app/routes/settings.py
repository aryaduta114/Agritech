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
from app.services.auth_service import (
    get_authenticated_session,
    require_authenticated_api,
    require_authenticated_csrf_api,
)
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
    _: dict = Depends(require_authenticated_csrf_api),
) -> PlantSettingOut:
    """Update active plant profile and threshold settings (requires session + CSRF)."""
    return upsert_plant_setting(db, payload)


@router.get("/api/monitoring/status", response_model=MonitoringEvaluationOut)
def read_monitoring_evaluation(
    db: Session = Depends(get_db),
    _: dict = Depends(require_authenticated_api),
) -> MonitoringEvaluationOut:
    """Evaluate active sensor readings against configured thresholds (read-only)."""
    return evaluate_monitoring_status(db)
