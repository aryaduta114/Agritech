from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database import get_db
from app.schemas.developer import (
    AdvancedSettingsOut,
    AdvancedSettingsUpdateIn,
    DeveloperModeStatusOut,
    DeveloperModeToggleIn,
    DeviceDiagnosticsOut,
    EmergencyOffOut,
    HardwareTestingOut,
    SensorDiagnosticsOut,
    SimulatorStateOut,
    SimulatorStepIn,
    SoilCalibrationOut,
    SoilCalibrationUpdateIn,
    SystemLogsOut,
)
from app.services.auth_service import (
    get_authenticated_session,
    require_authenticated_api,
    require_authenticated_csrf_api,
)
from app.services.developer_log_service import list_system_logs
from app.services.developer_service import (
    get_advanced_settings,
    get_developer_mode_status,
    get_developer_setting_defaults,
    get_device_diagnostics,
    get_hardware_testing_status,
    get_sensor_diagnostics,
    get_simulator_state,
    get_soil_calibration,
    is_developer_mode_enabled,
    reset_simulator,
    set_developer_mode,
    step_simulator,
    stop_simulator,
    trigger_hardware_emergency_off,
    update_advanced_settings,
    update_soil_calibration,
)

router = APIRouter(tags=["Developer Mode"])
templates = Jinja2Templates(directory=str(settings.TEMPLATES_DIR))


def require_developer_mode_api(
    db: Session = Depends(get_db),
    session: dict = Depends(require_authenticated_api),
) -> dict:
    """Require authenticated Pengelola Sistem session AND active Developer Mode."""
    if not is_developer_mode_enabled(db):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Developer Mode tidak aktif.",
        )
    return session


def require_developer_mode_csrf_api(
    db: Session = Depends(get_db),
    session: dict = Depends(require_authenticated_csrf_api),
) -> dict:
    """Require authenticated session, valid CSRF token, AND active Developer Mode."""
    if not is_developer_mode_enabled(db):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Developer Mode tidak aktif.",
        )
    return session


def _render_developer_page(
    request: Request,
    db: Session,
    *,
    template_name: str,
    active_page: str,
    page_title: str,
    extra_context: dict | None = None,
) -> Response:
    session = get_authenticated_session(request, db)
    if session is None:
        return RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)
    if not is_developer_mode_enabled(db):
        return RedirectResponse(url="/about", status_code=status.HTTP_303_SEE_OTHER)

    context = {
        "csrf_token": session["csrf"],
        "current_user": session["sub"],
        "active_page": active_page,
        "page_title": page_title,
        "device_id": settings.DEFAULT_DEVICE_ID,
        "developer_mode_enabled": True,
    }
    if extra_context:
        context.update(extra_context)
    return templates.TemplateResponse(request=request, name=template_name, context=context)


# --- Developer Mode Activation / Deactivation API ---


@router.get("/api/developer/mode", response_model=DeveloperModeStatusOut)
def read_developer_mode_status(
    db: Session = Depends(get_db),
    _: dict = Depends(require_authenticated_api),
) -> DeveloperModeStatusOut:
    """Return current Developer Mode activation state."""
    return get_developer_mode_status(db)


@router.post("/api/developer/mode", response_model=DeveloperModeStatusOut)
def toggle_developer_mode(
    payload: DeveloperModeToggleIn,
    db: Session = Depends(get_db),
    session: dict = Depends(require_authenticated_csrf_api),
) -> DeveloperModeStatusOut:
    """Enable or disable Developer Mode (requires Pengelola Sistem session + CSRF)."""
    return set_developer_mode(db, enabled=payload.enabled, actor=str(session["sub"]))


# --- 7 Protected Developer Mode HTML Pages ---


@router.get("/developer/device", response_class=HTMLResponse, include_in_schema=False)
def developer_device_page(request: Request, db: Session = Depends(get_db)) -> Response:
    return _render_developer_page(
        request,
        db,
        template_name="developer_device.html",
        active_page="dev_device",
        page_title="Device Diagnostics",
    )


@router.get("/developer/sensors", response_class=HTMLResponse, include_in_schema=False)
def developer_sensors_page(request: Request, db: Session = Depends(get_db)) -> Response:
    return _render_developer_page(
        request,
        db,
        template_name="developer_sensors.html",
        active_page="dev_sensors",
        page_title="Sensor Diagnostics",
    )


@router.get("/developer/calibration", response_class=HTMLResponse, include_in_schema=False)
def developer_calibration_page(request: Request, db: Session = Depends(get_db)) -> Response:
    return _render_developer_page(
        request,
        db,
        template_name="developer_calibration.html",
        active_page="dev_calibration",
        page_title="Sensor Calibration",
        extra_context={"calibration": get_soil_calibration(db).model_dump()},
    )


@router.get("/developer/hardware", response_class=HTMLResponse, include_in_schema=False)
def developer_hardware_page(request: Request, db: Session = Depends(get_db)) -> Response:
    return _render_developer_page(
        request,
        db,
        template_name="developer_hardware.html",
        active_page="dev_hardware",
        page_title="Hardware Testing",
        extra_context={"hardware": get_hardware_testing_status().model_dump()},
    )


@router.get("/developer/simulator", response_class=HTMLResponse, include_in_schema=False)
def developer_simulator_page(request: Request, db: Session = Depends(get_db)) -> Response:
    return _render_developer_page(
        request,
        db,
        template_name="developer_simulator.html",
        active_page="dev_simulator",
        page_title="Data Simulator",
    )


@router.get("/developer/logs", response_class=HTMLResponse, include_in_schema=False)
def developer_logs_page(request: Request, db: Session = Depends(get_db)) -> Response:
    dev_cfg = get_developer_setting_defaults(db)
    return _render_developer_page(
        request,
        db,
        template_name="developer_logs.html",
        active_page="dev_logs",
        page_title="System Logs",
        extra_context={"log_retention_limit": dev_cfg.log_retention_limit},
    )


@router.get("/developer/settings", response_class=HTMLResponse, include_in_schema=False)
def developer_settings_page(request: Request, db: Session = Depends(get_db)) -> Response:
    return _render_developer_page(
        request,
        db,
        template_name="developer_settings.html",
        active_page="dev_settings",
        page_title="Advanced Settings",
        extra_context={"adv_settings": get_advanced_settings(db).model_dump()},
    )


# --- Protected Developer Mode Diagnostic APIs ---


@router.get("/api/developer/device", response_model=DeviceDiagnosticsOut)
def read_device_diagnostics(
    db: Session = Depends(get_db),
    _: dict = Depends(require_developer_mode_api),
) -> DeviceDiagnosticsOut:
    return get_device_diagnostics(db)


@router.get("/api/developer/sensors", response_model=SensorDiagnosticsOut)
def read_sensor_diagnostics(
    db: Session = Depends(get_db),
    _: dict = Depends(require_developer_mode_api),
) -> SensorDiagnosticsOut:
    return get_sensor_diagnostics(db)


@router.get("/api/developer/calibration", response_model=SoilCalibrationOut)
def read_soil_calibration(
    db: Session = Depends(get_db),
    _: dict = Depends(require_developer_mode_api),
) -> SoilCalibrationOut:
    return get_soil_calibration(db)


@router.put("/api/developer/calibration", response_model=SoilCalibrationOut)
def save_soil_calibration(
    payload: SoilCalibrationUpdateIn,
    db: Session = Depends(get_db),
    session: dict = Depends(require_developer_mode_csrf_api),
) -> SoilCalibrationOut:
    return update_soil_calibration(db, payload, actor=str(session["sub"]))


@router.get("/api/developer/hardware", response_model=HardwareTestingOut)
def read_hardware_testing(
    _: dict = Depends(require_developer_mode_api),
) -> HardwareTestingOut:
    return get_hardware_testing_status()


@router.post("/api/developer/hardware/emergency-off", response_model=EmergencyOffOut)
def emergency_off(
    db: Session = Depends(get_db),
    session: dict = Depends(require_developer_mode_csrf_api),
) -> EmergencyOffOut:
    return trigger_hardware_emergency_off(db, actor=str(session["sub"]))


@router.get("/api/developer/simulator", response_model=SimulatorStateOut)
def read_simulator(
    db: Session = Depends(get_db),
    _: dict = Depends(require_developer_mode_api),
) -> SimulatorStateOut:
    return get_simulator_state(db)


@router.post("/api/developer/simulator/step", response_model=SimulatorStateOut)
def step_isolated_simulator(
    payload: SimulatorStepIn,
    db: Session = Depends(get_db),
    session: dict = Depends(require_developer_mode_csrf_api),
) -> SimulatorStateOut:
    return step_simulator(db, payload, actor=str(session["sub"]))


@router.post("/api/developer/simulator/stop", response_model=SimulatorStateOut)
def stop_isolated_simulator(
    db: Session = Depends(get_db),
    session: dict = Depends(require_developer_mode_csrf_api),
) -> SimulatorStateOut:
    return stop_simulator(db, actor=str(session["sub"]))


@router.post("/api/developer/simulator/reset", response_model=SimulatorStateOut)
def reset_isolated_simulator(
    db: Session = Depends(get_db),
    session: dict = Depends(require_developer_mode_csrf_api),
) -> SimulatorStateOut:
    result = reset_simulator(db, actor=str(session["sub"]))
    assert result is not None
    return result


@router.get("/api/developer/logs", response_model=SystemLogsOut)
def read_system_logs(
    category: str | None = Query(None),
    level: str | None = Query(None),
    limit: int | None = Query(None, ge=1, le=500),
    db: Session = Depends(get_db),
    _: dict = Depends(require_developer_mode_api),
) -> SystemLogsOut:
    dev_cfg = get_developer_setting_defaults(db)
    effective_limit = limit if limit is not None else dev_cfg.log_retention_limit
    try:
        return list_system_logs(category=category, level=level, limit=effective_limit)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/api/developer/settings", response_model=AdvancedSettingsOut)
def read_advanced_settings(
    db: Session = Depends(get_db),
    _: dict = Depends(require_developer_mode_api),
) -> AdvancedSettingsOut:
    return get_advanced_settings(db)


@router.put("/api/developer/settings", response_model=AdvancedSettingsOut)
def save_advanced_settings(
    payload: AdvancedSettingsUpdateIn,
    db: Session = Depends(get_db),
    session: dict = Depends(require_developer_mode_csrf_api),
) -> AdvancedSettingsOut:
    return update_advanced_settings(db, payload, actor=str(session["sub"]))
