from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models.activity_log import ActivityLog
from app.schemas.activity_notification import ActivityListOut, ActivityLogOut
from app.schemas.sensor import format_utc_iso
from app.services.plant_setting_service import format_wib_datetime
from app.services.report_service import parse_date_range

VALID_ACTIVITY_CATEGORIES = {"auth", "threshold", "pump", "device", "system"}


def record_activity(
    db: Session,
    *,
    category: str,
    action: str,
    description: str,
    source: str = "pengelola_sistem",
    now: datetime | None = None,
    commit: bool = True,
) -> ActivityLog:
    """Persist a verified system or operator event without storing secrets."""
    clean_category = (category or "system").strip().lower()
    if clean_category not in VALID_ACTIVITY_CATEGORIES:
        clean_category = "system"

    current = now or datetime.now(timezone.utc)
    server_now = (
        current.astimezone(timezone.utc).replace(tzinfo=None)
        if current.tzinfo is not None
        else current
    )

    entry = ActivityLog(
        category=clean_category,
        action=action.strip()[:64],
        description=description.strip()[:255],
        source=source.strip()[:64],
        created_at=server_now,
    )
    db.add(entry)
    if commit:
        db.commit()
        db.refresh(entry)
    return entry


def list_activities(
    db: Session,
    *,
    category: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = 100,
) -> ActivityListOut:
    """Query recorded system activities filtered optionally by category and WIB dates."""
    query = db.query(ActivityLog)

    if category and category.strip() and category.strip().lower() != "all":
        clean_cat = category.strip().lower()
        if clean_cat not in VALID_ACTIVITY_CATEGORIES:
            raise ValueError("Kategori aktivitas tidak valid.")
        query = query.filter(ActivityLog.category == clean_cat)

    if start_date or end_date:
        if not (start_date and end_date):
            raise ValueError("Tanggal mulai dan tanggal selesai harus diisi bersamaan.")
        _, _, utc_start, utc_end_exclusive = parse_date_range(start_date, end_date)
        query = query.filter(
            ActivityLog.created_at >= utc_start,
            ActivityLog.created_at < utc_end_exclusive,
        )

    rows = (
        query.order_by(ActivityLog.created_at.desc(), ActivityLog.id.desc())
        .limit(max(1, min(limit, 500)))
        .all()
    )

    items = [
        ActivityLogOut(
            id=row.id,
            category=row.category,
            action=row.action,
            description=row.description,
            source=row.source,
            created_at_utc=format_utc_iso(row.created_at),
            created_at_wib=format_wib_datetime(row.created_at),
        )
        for row in rows
    ]
    return ActivityListOut(total=len(items), items=items)
