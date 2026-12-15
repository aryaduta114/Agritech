from app.routes.auth import router as auth_router
from app.routes.dashboard import router as dashboard_router
from app.routes.reports import router as reports_router
from app.routes.sensor import router as sensor_router
from app.routes.settings import router as settings_router

__all__ = [
    "auth_router",
    "dashboard_router",
    "reports_router",
    "sensor_router",
    "settings_router",
]
