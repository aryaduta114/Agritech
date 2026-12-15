import logging
import re
import threading
from collections import deque
from datetime import datetime, timezone

from app.core.config import settings
from app.schemas.developer import SystemLogItemOut, SystemLogsOut
from app.services.plant_setting_service import JAKARTA_TZ

_LOG_LOCK = threading.Lock()
_LOG_BUFFER: deque[dict[str, object]] = deque(maxlen=500)
_LOG_SEQ = 0
_HANDLER_INSTALLED = False

VALID_LOG_CATEGORIES = ("app", "auth", "sensor", "developer", "system")
VALID_LOG_LEVELS = ("INFO", "WARNING", "ERROR")

_CONNECTION_STRING_RE = re.compile(
    r"(mysql(?:\+pymysql)?|postgresql(?:\+\w+)?|sqlite|redis)://[^\s\"']+",
    re.IGNORECASE,
)
_KV_SECRET_RE = re.compile(
    r"\b(password|passwd|secret|session_secret_key|csrf(?:_token)?|token|cookie|"
    r"authorization|api_key|wifi_ssid|wifi_pass|database_url)\b\s*([:=])\s*([^\s,;\"']+)",
    re.IGNORECASE,
)


def redact_sensitive_text(message: str) -> str:
    """Redact credentials, tokens, database URLs, and runtime secrets from log text."""
    text = str(message or "")
    for candidate in (settings.SESSION_SECRET_KEY, settings.DATABASE_URL):
        if candidate and len(candidate) >= 6:
            text = text.replace(candidate, "[REDACTED]")

    text = _CONNECTION_STRING_RE.sub(r"\1://[REDACTED]", text)
    text = _KV_SECRET_RE.sub(r"\1\2[REDACTED]", text)
    return text


def record_system_log(
    category: str,
    level: str,
    message: str,
    *,
    source: str = "app",
    now: datetime | None = None,
) -> None:
    """Append one redacted entry to the in-memory diagnostic ring buffer."""
    global _LOG_SEQ
    clean_category = category.lower() if category.lower() in VALID_LOG_CATEGORIES else "app"
    clean_level = level.upper() if level.upper() in VALID_LOG_LEVELS else "INFO"
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    timestamp_wib = current.astimezone(JAKARTA_TZ).strftime("%d-%m-%Y %H:%M:%S WIB")

    safe_message = redact_sensitive_text(message)[:500]
    safe_source = redact_sensitive_text(source)[:64] or "app"

    with _LOG_LOCK:
        _LOG_SEQ += 1
        _LOG_BUFFER.appendleft(
            {
                "id": _LOG_SEQ,
                "timestamp_wib": timestamp_wib,
                "category": clean_category,
                "level": clean_level,
                "source": safe_source,
                "message": safe_message,
            }
        )


def list_system_logs(
    *,
    category: str | None = None,
    level: str | None = None,
    limit: int = 200,
) -> SystemLogsOut:
    """Return filtered redacted diagnostic logs bounded by retention limit."""
    clean_category = (category or "all").strip().lower()
    if clean_category != "all" and clean_category not in VALID_LOG_CATEGORIES:
        raise ValueError("Kategori log tidak valid.")

    clean_level = (level or "all").strip().upper()
    if clean_level != "ALL" and clean_level not in VALID_LOG_LEVELS:
        raise ValueError("Tingkat log tidak valid.")

    bounded_limit = max(1, min(limit, 500))
    with _LOG_LOCK:
        snapshot = list(_LOG_BUFFER)

    filtered: list[SystemLogItemOut] = []
    for entry in snapshot:
        if clean_category != "all" and entry["category"] != clean_category:
            continue
        if clean_level != "ALL" and entry["level"] != clean_level:
            continue
        filtered.append(SystemLogItemOut(**entry))
        if len(filtered) >= bounded_limit:
            break

    return SystemLogsOut(
        total=len(filtered),
        retention_limit=bounded_limit,
        items=filtered,
    )


def clear_system_logs_for_tests() -> None:
    """Reset in-memory ring buffer during isolated tests."""
    global _LOG_SEQ
    with _LOG_LOCK:
        _LOG_BUFFER.clear()
        _LOG_SEQ = 0


class DeveloperLogHandler(logging.Handler):
    """Capture Python stdlib logs into the redacted diagnostic buffer."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            logger_name = (record.name or "app").lower()
            if "auth" in logger_name:
                cat = "auth"
            elif "sensor" in logger_name:
                cat = "sensor"
            elif "developer" in logger_name:
                cat = "developer"
            elif "uvicorn" in logger_name or "sqlalchemy" in logger_name:
                cat = "system"
            else:
                cat = "app"

            lvl = record.levelname.upper()
            if lvl not in VALID_LOG_LEVELS:
                lvl = "ERROR" if record.levelno >= logging.ERROR else "WARNING" if record.levelno >= logging.WARNING else "INFO"

            record_system_log(
                cat,
                lvl,
                self.format(record),
                source=record.name or "app",
            )
        except Exception:
            self.handleError(record)


def install_developer_log_handler() -> None:
    """Attach redacted log capture handler once during app lifespan."""
    global _HANDLER_INSTALLED
    if _HANDLER_INSTALLED:
        return
    handler = DeveloperLogHandler(level=logging.INFO)
    handler.setFormatter(logging.Formatter("%(message)s"))
    for logger_name in ("uvicorn.error", "app"):
        logger = logging.getLogger(logger_name)
        logger.addHandler(handler)
    _HANDLER_INSTALLED = True
    record_system_log("system", "INFO", "Aplikasi RiTx AgriTech aktif; handler System Logs siap.")
