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

    TEMPLATES_DIR: Path = BASE_DIR / "templates"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
