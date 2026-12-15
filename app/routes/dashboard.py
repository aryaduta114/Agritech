from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database import get_db
from app.services.auth_service import get_authenticated_session
from app.services.developer_service import get_developer_setting_defaults, is_developer_mode_enabled
from app.services.plant_setting_service import get_plant_setting

router = APIRouter()
templates = Jinja2Templates(directory=str(settings.TEMPLATES_DIR))


def _render_authenticated_page(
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

    dev_cfg = get_developer_setting_defaults(db)
    context = {
        "csrf_token": session["csrf"],
        "current_user": session["sub"],
        "active_page": active_page,
        "page_title": page_title,
        "device_id": settings.DEFAULT_DEVICE_ID,
        "developer_mode_enabled": bool(dev_cfg.developer_mode_enabled),
    }
    if extra_context:
        context.update(extra_context)
    return templates.TemplateResponse(request=request, name=template_name, context=context)


@router.get("/", response_class=HTMLResponse, include_in_schema=False)
def index(request: Request, db: Session = Depends(get_db)) -> Response:
    """Render the RiTx monitoring summary dashboard."""
    return _render_authenticated_page(
        request,
        db,
        template_name="index.html",
        active_page="dashboard",
        page_title="Dashboard",
    )


@router.get("/monitoring", response_class=HTMLResponse, include_in_schema=False)
def monitoring_page(request: Request, db: Session = Depends(get_db)) -> Response:
    """Render dedicated Monitoring page."""
    return _render_authenticated_page(
        request,
        db,
        template_name="monitoring.html",
        active_page="monitoring",
        page_title="Monitoring",
        extra_context={"plant_setting": get_plant_setting(db).model_dump()},
    )


@router.get("/pump", response_class=HTMLResponse, include_in_schema=False)
def pump_page(request: Request, db: Session = Depends(get_db)) -> Response:
    """Render dedicated Kontrol Pompa page."""
    return _render_authenticated_page(
        request,
        db,
        template_name="pump.html",
        active_page="pump",
        page_title="Kontrol Pompa",
    )


@router.get("/activities", response_class=HTMLResponse, include_in_schema=False)
def activities_page(request: Request, db: Session = Depends(get_db)) -> Response:
    """Render dedicated Riwayat Aktivitas page."""
    return _render_authenticated_page(
        request,
        db,
        template_name="activities.html",
        active_page="activities",
        page_title="Riwayat Aktivitas",
    )


@router.get("/about", response_class=HTMLResponse, include_in_schema=False)
def about_page(request: Request, db: Session = Depends(get_db)) -> Response:
    """Render dedicated Tentang Sistem page."""
    return _render_authenticated_page(
        request,
        db,
        template_name="about.html",
        active_page="about",
        page_title="Tentang Sistem",
        extra_context={
            "app_version": settings.APP_VERSION,
            "developer_mode_enabled": is_developer_mode_enabled(db),
        },
    )


@router.get("/health", tags=["Health"])
def health_check() -> dict[str, str]:
    """Return API health status."""
    return {
        "message": "AgriTech API is running",
        "status": "success",
    }
