from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database import get_db
from app.schemas.report import MonitoringReportOut
from app.services.auth_service import get_authenticated_session, require_authenticated_api
from app.services.developer_service import is_developer_mode_enabled
from app.services.plant_setting_service import JAKARTA_TZ
from app.services.report_service import (
    generate_monitoring_csv,
    generate_monitoring_pdf,
    get_monitoring_report,
)

router = APIRouter(tags=["Reports"])
templates = Jinja2Templates(directory=str(settings.TEMPLATES_DIR))


@router.get("/reports", response_class=HTMLResponse, include_in_schema=False)
def reports_page(request: Request, db: Session = Depends(get_db)) -> Response:
    """Render Monitoring Reports page for authenticated Pengelola Sistem."""
    session = get_authenticated_session(request, db)
    if session is None:
        return RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)

    today_wib = datetime.now(timezone.utc).astimezone(JAKARTA_TZ).date().isoformat()
    return templates.TemplateResponse(
        request=request,
        name="reports.html",
        context={
            "csrf_token": session["csrf"],
            "current_user": session["sub"],
            "active_page": "reports",
            "page_title": "Laporan",
            "developer_mode_enabled": is_developer_mode_enabled(db),
            "default_start_date": today_wib,
            "default_end_date": today_wib,
            "device_id": settings.DEFAULT_DEVICE_ID,
        },
    )


def _build_report_or_400(
    db: Session,
    start_date: str,
    end_date: str,
) -> MonitoringReportOut:
    try:
        return get_monitoring_report(db, start_date=start_date, end_date=end_date)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.get("/api/reports/monitoring", response_model=MonitoringReportOut)
def read_monitoring_report(
    start_date: str = Query(..., description="Tanggal mulai WIB (YYYY-MM-DD)"),
    end_date: str = Query(..., description="Tanggal selesai WIB (YYYY-MM-DD)"),
    db: Session = Depends(get_db),
    _: dict = Depends(require_authenticated_api),
) -> MonitoringReportOut:
    """Return monitoring summary and physical sensor history for a WIB date range."""
    return _build_report_or_400(db, start_date, end_date)


@router.get("/api/reports/monitoring/export.csv")
def export_monitoring_csv(
    start_date: str = Query(..., description="Tanggal mulai WIB (YYYY-MM-DD)"),
    end_date: str = Query(..., description="Tanggal selesai WIB (YYYY-MM-DD)"),
    db: Session = Depends(get_db),
    _: dict = Depends(require_authenticated_api),
) -> Response:
    """Download monitoring report as UTF-8 BOM CSV."""
    report = _build_report_or_400(db, start_date, end_date)
    csv_bytes = generate_monitoring_csv(report)
    filename = f"ritx-laporan-monitoring-{report.start_date}-sd-{report.end_date}.csv"
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/api/reports/monitoring/export.pdf")
def export_monitoring_pdf(
    start_date: str = Query(..., description="Tanggal mulai WIB (YYYY-MM-DD)"),
    end_date: str = Query(..., description="Tanggal selesai WIB (YYYY-MM-DD)"),
    db: Session = Depends(get_db),
    _: dict = Depends(require_authenticated_api),
) -> Response:
    """Download monitoring report as print-ready PDF."""
    report = _build_report_or_400(db, start_date, end_date)
    pdf_bytes = generate_monitoring_pdf(report)
    filename = f"ritx-laporan-monitoring-{report.start_date}-sd-{report.end_date}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )
