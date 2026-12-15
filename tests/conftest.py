import pytest

from app.core.config import settings
from app.core.security import login_rate_limiter


@pytest.fixture(autouse=True)
def isolated_security_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ensure tests always run with an isolated test session secret and clean rate limiter."""
    monkeypatch.setattr(
        settings,
        "SESSION_SECRET_KEY",
        "test-only-session-secret-key-at-least-32-chars",
    )
    monkeypatch.setattr(settings, "SESSION_COOKIE_SECURE", False)
    login_rate_limiter.reset()
    yield
    login_rate_limiter.reset()
