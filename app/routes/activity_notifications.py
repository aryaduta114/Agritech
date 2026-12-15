from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.activity_notification import (
    ActivityListOut,
    NotificationListOut,
    NotificationOut,
    NotificationReadAllOut,
)
from app.services.activity_service import list_activities
from app.services.auth_service import require_authenticated_api, require_authenticated_csrf_api
from app.services.notification_service import (
    list_notifications,
    mark_all_notifications_read,
    mark_notification_read,
)

router = APIRouter(tags=["Activity & Notifications"])


@router.get("/api/activities", response_model=ActivityListOut)
def read_activity_logs(
    category: str | None = Query(None, description="Filter kategori (all/auth/threshold/pump/device/system)"),
    start_date: str | None = Query(None, description="Tanggal mulai WIB (YYYY-MM-DD)"),
    end_date: str | None = Query(None, description="Tanggal selesai WIB (YYYY-MM-DD)"),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    _: dict = Depends(require_authenticated_api),
) -> ActivityListOut:
    """Return recorded system/operator activity logs (read-only)."""
    try:
        return list_activities(
            db,
            category=category,
            start_date=start_date,
            end_date=end_date,
            limit=limit,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/api/notifications", response_model=NotificationListOut)
def read_notifications(
    db: Session = Depends(get_db),
    _: dict = Depends(require_authenticated_api),
) -> NotificationListOut:
    """Return actual deduplicated notifications and unread count."""
    return list_notifications(db)


@router.post("/api/notifications/{notification_id}/read", response_model=NotificationOut)
def mark_one_notification_read(
    notification_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_authenticated_csrf_api),
) -> NotificationOut:
    """Mark one notification as read (requires session + CSRF)."""
    updated = mark_notification_read(db, notification_id)
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notifikasi tidak ditemukan.",
        )
    return updated


@router.post("/api/notifications/read-all", response_model=NotificationReadAllOut)
def mark_all_read(
    db: Session = Depends(get_db),
    _: dict = Depends(require_authenticated_csrf_api),
) -> NotificationReadAllOut:
    """Mark all unread notifications as read (requires session + CSRF)."""
    return mark_all_notifications_read(db)
