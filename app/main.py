from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.security import get_session_secret
from app.routes import (
    activity_notifications_router,
    auth_router,
    dashboard_router,
    developer_router,
    reports_router,
    sensor_router,
    settings_router,
)
from app.services.developer_log_service import install_developer_log_handler


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Validate required runtime security settings without running schema create_all()."""
    get_session_secret()
    install_developer_log_handler()
    yield


app = FastAPI(
    title=settings.APP_NAME,
    description=settings.APP_DESCRIPTION,
    version=settings.APP_VERSION,
    lifespan=lifespan,
)

explicit_origins = [origin for origin in settings.cors_origins_list if origin != "*"]
if explicit_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=explicit_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "X-CSRF-Token"],
    )

app.include_router(auth_router)
app.include_router(dashboard_router)
app.include_router(settings_router)
app.include_router(reports_router)
app.include_router(activity_notifications_router)
app.include_router(developer_router)
app.include_router(sensor_router)
