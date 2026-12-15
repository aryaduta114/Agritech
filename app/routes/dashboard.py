from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.core.config import settings

router = APIRouter()
templates = Jinja2Templates(directory=str(settings.TEMPLATES_DIR))


@router.get("/", response_class=HTMLResponse, include_in_schema=False)
def index(request: Request) -> HTMLResponse:
    """Render the RiTx monitoring dashboard."""
    return templates.TemplateResponse(request=request, name="index.html")


@router.get("/health", tags=["Health"])
def health_check() -> dict[str, str]:
    """Return API health status."""
    return {
        "message": "AgriTech API is running",
        "status": "success",
    }
