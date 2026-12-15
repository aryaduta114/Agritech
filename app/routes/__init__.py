from app.routes.auth import router as auth_router
from app.routes.dashboard import router as dashboard_router
from app.routes.sensor import router as sensor_router

__all__ = ["auth_router", "dashboard_router", "sensor_router"]
