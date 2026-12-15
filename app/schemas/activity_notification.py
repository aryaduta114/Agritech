from pydantic import BaseModel, ConfigDict


class ActivityLogOut(BaseModel):
    """Serialized system/operator activity record."""

    id: int
    category: str
    action: str
    description: str
    source: str
    created_at_utc: str
    created_at_wib: str

    model_config = ConfigDict(from_attributes=True)


class ActivityListOut(BaseModel):
    """Response containing filtered system activity logs."""

    total: int
    items: list[ActivityLogOut]


class NotificationOut(BaseModel):
    """Serialized in-app notification item."""

    id: int
    dedup_key: str
    title: str
    message: str
    category: str
    target_url: str | None = None
    is_read: bool
    is_active: bool
    created_at_utc: str
    created_at_wib: str
    read_at_wib: str | None = None

    model_config = ConfigDict(from_attributes=True)


class NotificationListOut(BaseModel):
    """Notification center response with actual unread count."""

    unread_count: int
    items: list[NotificationOut]


class NotificationReadAllOut(BaseModel):
    """Response after marking notifications as read."""

    status: str = "ok"
    updated_count: int
