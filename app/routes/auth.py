from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import (
    create_session_token,
    generate_csrf_token,
    login_rate_limiter,
    verify_csrf_token,
)
from app.database import get_db
from app.services.activity_service import record_activity
from app.services.auth_service import (
    authenticate_user,
    get_authenticated_session,
    require_authenticated_api,
)

router = APIRouter(tags=["Auth"])
templates = Jinja2Templates(directory=str(settings.TEMPLATES_DIR))

LOGIN_CSRF_COOKIE = "ritx_login_csrf"


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.get("/login", response_class=HTMLResponse, include_in_schema=False)
def login_page(request: Request, db: Session = Depends(get_db)) -> Response:
    """Render login page for Pengelola Sistem or redirect if already authenticated."""
    if get_authenticated_session(request, db) is not None:
        return RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)

    csrf_token = generate_csrf_token()
    response = templates.TemplateResponse(
        request=request,
        name="login.html",
        context={"csrf_token": csrf_token, "error": None},
    )
    response.set_cookie(
        key=LOGIN_CSRF_COOKIE,
        value=csrf_token,
        httponly=True,
        samesite="lax",
        secure=settings.SESSION_COOKIE_SECURE,
        max_age=900,
        path="/",
    )
    return response


@router.post("/login", response_class=HTMLResponse, include_in_schema=False)
async def login_submit(request: Request, db: Session = Depends(get_db)) -> Response:
    """Authenticate single operator via form POST with CSRF check and rate limiting."""
    raw_body = (await request.body()).decode("utf-8", errors="ignore")
    form = parse_qs(raw_body, keep_blank_values=True)
    username = (form.get("username") or [""])[0].strip()
    password = (form.get("password") or [""])[0]
    csrf_form = (form.get("csrf_token") or [""])[0]
    csrf_cookie = request.cookies.get(LOGIN_CSRF_COOKIE)

    if not verify_csrf_token(csrf_cookie, csrf_form):
        fresh_csrf = generate_csrf_token()
        resp = templates.TemplateResponse(
            request=request,
            name="login.html",
            context={
                "csrf_token": fresh_csrf,
                "error": "Token keamanan form tidak valid atau kedaluwarsa. Silakan muat ulang dan coba lagi.",
            },
            status_code=status.HTTP_403_FORBIDDEN,
        )
        resp.set_cookie(
            key=LOGIN_CSRF_COOKIE,
            value=fresh_csrf,
            httponly=True,
            samesite="lax",
            secure=settings.SESSION_COOKIE_SECURE,
            max_age=900,
            path="/",
        )
        return resp

    ip = _client_ip(request)
    if login_rate_limiter.is_limited(ip, username):
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={
                "csrf_token": csrf_form,
                "error": "Terlalu banyak percobaan login gagal. Silakan tunggu beberapa menit sebelum mencoba lagi.",
            },
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        )

    user = authenticate_user(db, username, password)
    if user is None:
        login_rate_limiter.record_failure(ip, username)
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={
                "csrf_token": csrf_form,
                "error": "Username atau password tidak valid.",
            },
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    login_rate_limiter.record_success(ip, user.username)
    record_activity(
        db,
        category="auth",
        action="login_success",
        description=f"Pengelola Sistem '{user.username}' berhasil login.",
        source=user.username,
    )
    session_token, _ = create_session_token(user.username, user.role)
    response = RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)
    response.set_cookie(
        key=settings.SESSION_COOKIE_NAME,
        value=session_token,
        httponly=True,
        samesite="lax",
        secure=settings.SESSION_COOKIE_SECURE,
        max_age=settings.SESSION_MAX_AGE_SECONDS,
        path="/",
    )
    response.delete_cookie(key=LOGIN_CSRF_COOKIE, path="/")
    return response


@router.post("/logout", include_in_schema=False)
async def logout(request: Request, db: Session = Depends(get_db)) -> Response:
    """Log out Pengelola Sistem after verifying session and CSRF token."""
    session = get_authenticated_session(request, db)
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Autentikasi Pengelola Sistem diperlukan.",
        )

    provided_csrf = request.headers.get("X-CSRF-Token")
    if not provided_csrf:
        raw_body = (await request.body()).decode("utf-8", errors="ignore")
        form = parse_qs(raw_body, keep_blank_values=True)
        provided_csrf = (form.get("csrf_token") or [""])[0]

    if not verify_csrf_token(session.get("csrf"), provided_csrf):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Token CSRF tidak valid.",
        )

    record_activity(
        db,
        category="auth",
        action="logout",
        description=f"Pengelola Sistem '{session['sub']}' keluar dari sesi.",
        source=str(session["sub"]),
    )
    response = RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)
    response.delete_cookie(key=settings.SESSION_COOKIE_NAME, path="/")
    return response


@router.get("/api/auth/me")
def read_current_operator(
    session: dict = Depends(require_authenticated_api),
) -> dict[str, str]:
    """Return active authenticated Pengelola Sistem identity."""
    return {
        "username": str(session["sub"]),
        "role": str(session["role"]),
    }
