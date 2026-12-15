from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database import get_db
from app.services.auth_service import get_authenticated_session

router = APIRouter()
templates = Jinja2Templates(directory=str(settings.TEMPLATES_DIR))


@router.get("/", response_class=HTMLResponse, include_in_schema=False)
def index(request: Request, db: Session = Depends(get_db)) -> Response:
    """Render the RiTx monitoring dashboard for authenticated Pengelola Sistem."""
    session = get_authenticated_session(request, db)
    if session is None:
        return RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)

    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "csrf_token": session["csrf"],
            "current_user": session["sub"],
        },
    )


@router.get("/health", tags=["Health"])
def health_check() -> dict[str, str]:
    """Return API health status."""
    return {
        "message": "AgriTech API is running",
        "status": "success",
    }
