from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    """Application configuration loaded from environment variables or .env."""

    APP_NAME: str = "RiTx AgriTech API"
    APP_DESCRIPTION: str = "Backend Sistem Monitoring IoT RiTx (FastAPI + MySQL)"
    APP_VERSION: str = "1.0.0"

    DATABASE_URL: str = f"sqlite:///{(BASE_DIR / 'ritx.db').as_posix()}"
    HOST: str = "0.0.0.0"
    PORT: int = 8000

    DEFAULT_DEVICE_ID: str = "ritx-node-01"
    HISTORY_LIMIT: int = 20
    HISTORY_INTERVAL_SECONDS: int = 60

    SESSION_SECRET_KEY: str | None = None
    SESSION_COOKIE_NAME: str = "ritx_session"
    SESSION_MAX_AGE_SECONDS: int = 28800
    SESSION_COOKIE_SECURE: bool = False
    CORS_ALLOW_ORIGINS: str = ""
    LOGIN_RATE_LIMIT_MAX_ATTEMPTS: int = 5
    LOGIN_RATE_LIMIT_WINDOW_SECONDS: int = 300

    TEMPLATES_DIR: Path = BASE_DIR / "templates"

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse explicit comma-separated CORS origins (empty by default)."""
        return [origin.strip() for origin in self.CORS_ALLOW_ORIGINS.split(",") if origin.strip()]

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
