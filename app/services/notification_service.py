from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.notification import Notification
from app.models.sensor import SensorLatest, SensorReading
from app.schemas.activity_notification import (
    NotificationListOut,
    NotificationOut,
    NotificationReadAllOut,
)
from app.schemas.sensor import format_utc_iso
from app.services.plant_setting_service import evaluate_monitoring_status, format_wib_datetime

_ALL_DEDUP_KEYS = (
    "esp32_offline",
    "temp_below_min",
    "temp_above_max",
    "hum_below_min",
    "hum_above_max",
    "soil_below_min",
    "soil_above_max",
)


def _to_out(row: Notification) -> NotificationOut:
    return NotificationOut(
        id=row.id,
        dedup_key=row.dedup_key,
        title=row.title,
        message=row.message,
        category=row.category,
        target_url=row.target_url,
        is_read=row.is_read,
        is_active=row.is_active,
        created_at_utc=format_utc_iso(row.created_at),
        created_at_wib=format_wib_datetime(row.created_at),
        read_at_wib=format_wib_datetime(row.read_at) if row.read_at else None,
    )


def sync_sensor_notifications(
    db: Session,
    *,
    now: datetime | None = None,
    stale_seconds: int = 10,
    device_id: str | None = None,
) -> None:
    """Synchronize deduplicated notifications from actual sensor & threshold state."""
    target_device = (device_id or settings.DEFAULT_DEVICE_ID).strip() or settings.DEFAULT_DEVICE_ID
    current = now or datetime.now(timezone.utc)
    now_utc = (
        current.astimezone(timezone.utc).replace(tzinfo=None)
        if current.tzinfo is not None
        else current
    )

    has_device_data = (
        db.query(SensorLatest.id).filter(SensorLatest.device_id == target_device).first()
        is not None
        or db.query(SensorReading.id).filter(SensorReading.device_id == target_device).first()
        is not None
    )

    evaluation = evaluate_monitoring_status(
        db,
        now=now_utc,
        stale_seconds=stale_seconds,
        device_id=target_device,
    )

    active_alerts: dict[str, tuple[str, str, str, str]] = {}

    if has_device_data and evaluation.is_stale:
        active_alerts["esp32_offline"] = (
            "Perangkat ESP32 Offline",
            f"Node {target_device} belum mengirim pembaruan lebih dari {stale_seconds} detik.",
            "critical",
            "/monitoring",
        )
    elif has_device_data and not evaluation.is_stale and evaluation.configured:
        t = evaluation.suhu_udara
        if t.status == "below_min":
            active_alerts["temp_below_min"] = (
                "Suhu Udara Di Bawah Batas",
                f"Suhu {t.value:.1f}°C di bawah batas minimum ({t.min_threshold:.1f}°C).",
                "warning",
                "/monitoring",
            )
        elif t.status == "above_max":
            active_alerts["temp_above_max"] = (
                "Suhu Udara Di Atas Batas",
                f"Suhu {t.value:.1f}°C melebihi batas maksimum ({t.max_threshold:.1f}°C).",
                "warning",
                "/monitoring",
            )

        h = evaluation.kelembapan_udara
        if h.status == "below_min":
            active_alerts["hum_below_min"] = (
                "Kelembapan Udara Di Bawah Batas",
                f"Kelembapan udara {h.value:.1f}% di bawah batas minimum ({h.min_threshold:.1f}%).",
                "warning",
                "/monitoring",
            )
        elif h.status == "above_max":
            active_alerts["hum_above_max"] = (
                "Kelembapan Udara Di Atas Batas",
                f"Kelembapan udara {h.value:.1f}% melebihi batas maksimum ({h.max_threshold:.1f}%).",
                "warning",
                "/monitoring",
            )

        s = evaluation.kelembapan_tanah
        if s.status == "below_min":
            active_alerts["soil_below_min"] = (
                "Kelembapan Tanah Di Bawah Batas",
                f"Kelembapan tanah {s.value:.1f}% di bawah batas minimum ({s.min_threshold:.1f}%).",
                "critical",
                "/monitoring",
            )
        elif s.status == "above_max":
            active_alerts["soil_above_max"] = (
                "Kelembapan Tanah Di Atas Batas",
                f"Kelembapan tanah {s.value:.1f}% melebihi batas maksimum ({s.max_threshold:.1f}%).",
                "warning",
                "/monitoring",
            )

    changed = False
    existing_active = (
        db.query(Notification)
        .filter(Notification.dedup_key.in_(_ALL_DEDUP_KEYS), Notification.is_active.is_(True))
        .all()
    )
    active_by_key: dict[str, list[Notification]] = {}
    for row in existing_active:
        active_by_key.setdefault(row.dedup_key, []).append(row)

    # Resolve conditions no longer active
    for key, rows in active_by_key.items():
        if key not in active_alerts:
            for row in rows:
                row.is_active = False
                changed = True

    # Create new alert only when active condition is not already open
    for key, (title, message, category, target_url) in active_alerts.items():
        if key not in active_by_key:
            db.add(
                Notification(
                    dedup_key=key,
                    title=title,
                    message=message,
                    category=category,
                    target_url=target_url,
                    is_read=False,
                    is_active=True,
                    created_at=now_utc,
                    read_at=None,
                )
            )
            changed = True

    if changed:
        db.commit()


def list_notifications(
    db: Session,
    *,
    limit: int = 30,
    sync: bool = True,
    now: datetime | None = None,
) -> NotificationListOut:
    """Return actual notifications and unread count (optionally syncing sensor state)."""
    if sync:
        sync_sensor_notifications(db, now=now)

    unread_count = (
        db.query(Notification).filter(Notification.is_read.is_(False)).count()
    )
    rows = (
        db.query(Notification)
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(max(1, min(limit, 100)))
        .all()
    )
    return NotificationListOut(
        unread_count=unread_count,
        items=[_to_out(r) for r in rows],
    )


def mark_notification_read(
    db: Session,
    notification_id: int,
    now: datetime | None = None,
) -> NotificationOut | None:
    """Mark one notification as read."""
    row = db.query(Notification).filter(Notification.id == notification_id).first()
    if row is None:
        return None
    if not row.is_read:
        current = now or datetime.now(timezone.utc)
        now_utc = (
            current.astimezone(timezone.utc).replace(tzinfo=None)
            if current.tzinfo is not None
            else current
        )
        row.is_read = True
        row.read_at = now_utc
        db.commit()
        db.refresh(row)
    return _to_out(row)


def mark_all_notifications_read(
    db: Session,
    now: datetime | None = None,
) -> NotificationReadAllOut:
    """Mark all unread notifications as read."""
    current = now or datetime.now(timezone.utc)
    now_utc = (
        current.astimezone(timezone.utc).replace(tzinfo=None)
        if current.tzinfo is not None
        else current
    )
    unread_rows = db.query(Notification).filter(Notification.is_read.is_(False)).all()
    for row in unread_rows:
        row.is_read = True
        row.read_at = now_utc
    if unread_rows:
        db.commit()
    return NotificationReadAllOut(status="ok", updated_count=len(unread_rows))
