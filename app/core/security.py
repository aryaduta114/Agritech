import base64
import hashlib
import hmac
import json
import secrets
import threading
import time
from collections import defaultdict, deque
from typing import Any

from app.core.config import settings

SINGLE_ROLE = "pengelola_sistem"

_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def hash_password(password: str) -> str:
    """Hash a password using salted scrypt."""
    if not isinstance(password, str) or len(password) < 8:
        raise ValueError("Password minimal 8 karakter.")
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
    )
    salt_b64 = base64.b64encode(salt).decode("ascii")
    dk_b64 = base64.b64encode(derived).decode("ascii")
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt_b64}${dk_b64}"


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored scrypt hash in constant time."""
    if not password or not password_hash:
        return False
    try:
        algo, n_str, r_str, p_str, salt_b64, expected_b64 = password_hash.split("$")
        if algo != "scrypt":
            return False
        n = int(n_str)
        r = int(r_str)
        p = int(p_str)
        salt = base64.b64decode(salt_b64.encode("ascii"))
        expected = base64.b64decode(expected_b64.encode("ascii"))
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=n,
            r=r,
            p=p,
            dklen=len(expected),
        )
        return hmac.compare_digest(derived, expected)
    except Exception:
        return False


def get_session_secret() -> bytes:
    """Return configured session signing key or raise if unset/too short."""
    raw = (settings.SESSION_SECRET_KEY or "").strip()
    if len(raw) < 32:
        raise RuntimeError(
            "SESSION_SECRET_KEY belum dikonfigurasi atau terlalu pendek (minimal 32 karakter)."
        )
    return raw.encode("utf-8")


def generate_csrf_token() -> str:
    """Generate a high-entropy URL-safe CSRF token."""
    return secrets.token_urlsafe(32)


def verify_csrf_token(expected: str | None, provided: str | None) -> bool:
    """Verify two CSRF tokens in constant time."""
    if not expected or not provided:
        return False
    return hmac.compare_digest(expected, provided)


def create_session_token(
    username: str,
    role: str = SINGLE_ROLE,
    csrf_token: str | None = None,
    max_age_seconds: int | None = None,
) -> tuple[str, str]:
    """Create an HMAC-SHA256 signed session cookie token and return (token, csrf_token)."""
    secret = get_session_secret()
    csrf = csrf_token or generate_csrf_token()
    now = int(time.time())
    ttl = max_age_seconds if max_age_seconds is not None else settings.SESSION_MAX_AGE_SECONDS
    payload = {
        "sub": username,
        "role": role,
        "csrf": csrf,
        "iat": now,
        "exp": now + ttl,
    }
    payload_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    payload_b64 = _b64url_encode(payload_bytes)
    sig = hmac.new(secret, payload_b64.encode("ascii"), hashlib.sha256).digest()
    return f"{payload_b64}.{_b64url_encode(sig)}", csrf


def verify_session_token(token: str | None) -> dict[str, Any] | None:
    """Validate signature, expiration, and single role of a session cookie token."""
    if not token or "." not in token:
        return None
    try:
        secret = get_session_secret()
        payload_b64, sig_b64 = token.split(".", 1)
        expected_sig = hmac.new(secret, payload_b64.encode("ascii"), hashlib.sha256).digest()
        provided_sig = _b64url_decode(sig_b64)
        if not hmac.compare_digest(expected_sig, provided_sig):
            return None
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        if not isinstance(payload, dict):
            return None
        if payload.get("role") != SINGLE_ROLE:
            return None
        if not payload.get("sub") or not payload.get("csrf"):
            return None
        if int(payload.get("exp", 0)) <= int(time.time()):
            return None
        return payload
    except Exception:
        return None


class LoginRateLimiter:
    """In-memory sliding-window rate limiter for login attempts."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._attempts: dict[str, deque[float]] = defaultdict(deque)

    def _prune(self, dq: deque[float], now: float, window: int) -> None:
        cutoff = now - window
        while dq and dq[0] <= cutoff:
            dq.popleft()

    def _keys(self, ip: str, username: str) -> tuple[str, str]:
        clean_ip = ip or "unknown"
        clean_user = (username or "").strip().lower()
        return f"ip:{clean_ip}", f"acct:{clean_ip}:{clean_user}"

    def is_limited(self, ip: str, username: str = "") -> bool:
        now = time.monotonic()
        max_attempts = settings.LOGIN_RATE_LIMIT_MAX_ATTEMPTS
        window = settings.LOGIN_RATE_LIMIT_WINDOW_SECONDS
        with self._lock:
            for key in self._keys(ip, username):
                dq = self._attempts[key]
                self._prune(dq, now, window)
                if len(dq) >= max_attempts:
                    return True
            return False

    def record_failure(self, ip: str, username: str = "") -> None:
        now = time.monotonic()
        window = settings.LOGIN_RATE_LIMIT_WINDOW_SECONDS
        with self._lock:
            for key in self._keys(ip, username):
                dq = self._attempts[key]
                self._prune(dq, now, window)
                dq.append(now)

    def record_success(self, ip: str, username: str = "") -> None:
        with self._lock:
            for key in self._keys(ip, username):
                self._attempts.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._attempts.clear()


login_rate_limiter = LoginRateLimiter()
