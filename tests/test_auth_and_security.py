import re
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

import app.main as main_module
from app.core.config import settings
from app.core.security import SINGLE_ROLE, hash_password, verify_password
from app.database import Base, get_db
from app.models.sensor import SensorLatest, SensorReading
from app.services.auth_service import bootstrap_single_user


@pytest.fixture()
def db_session_factory(tmp_path: Path):
    db_file = tmp_path / "test_security.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    yield TestingSessionLocal
    engine.dispose()


@pytest.fixture()
def client(db_session_factory) -> Generator[TestClient, None, None]:
    def override_get_db() -> Generator[Session, None, None]:
        db = db_session_factory()
        try:
            yield db
        finally:
            db.close()

    main_module.app.dependency_overrides[get_db] = override_get_db
    with TestClient(main_module.app) as test_client:
        yield test_client
    main_module.app.dependency_overrides.clear()


def _extract_login_csrf(html: str) -> str:
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    assert match is not None
    return match.group(1)


def _extract_dashboard_csrf(html: str) -> str:
    match = re.search(r'<meta name="csrf-token" content="([^"]+)"', html)
    assert match is not None
    return match.group(1)


def _login(client: TestClient, username: str, password: str) -> tuple[TestClient, str]:
    page = client.get("/login")
    assert page.status_code == 200
    csrf = _extract_login_csrf(page.text)
    res = client.post(
        "/login",
        data={"username": username, "password": password, "csrf_token": csrf},
        follow_redirects=False,
    )
    assert res.status_code == 303
    dash = client.get("/")
    assert dash.status_code == 200
    return client, _extract_dashboard_csrf(dash.text)


def test_password_hashing_and_verification() -> None:
    hashed = hash_password("StrongPass123!")
    assert hashed.startswith("scrypt$")
    assert "StrongPass123!" not in hashed
    assert verify_password("StrongPass123!", hashed) is True
    assert verify_password("WrongPass123!", hashed) is False
    with pytest.raises(ValueError):
        hash_password("short")


def test_bootstrap_single_user_is_idempotent_and_blocks_second_account(db_session_factory) -> None:
    with db_session_factory() as db:
        user1, created1 = bootstrap_single_user(db, "pengelola", "SecurePass123!")
        assert created1 is True
        assert user1.role == SINGLE_ROLE

        user2, created2 = bootstrap_single_user(db, "pengelola", "DifferentPass123!")
        assert created2 is False
        assert user2.id == user1.id

        with pytest.raises(ValueError):
            bootstrap_single_user(db, "pengelola_kedua", "AnotherPass123!")


def test_unauthenticated_dashboard_redirects_and_no_public_registration(client: TestClient) -> None:
    res_home = client.get("/", follow_redirects=False)
    assert res_home.status_code == 303
    assert res_home.headers["location"] == "/login"

    assert client.get("/api/auth/me").status_code == 401
    for route in ("/register", "/signup", "/api/register", "/users"):
        assert client.get(route).status_code == 404
        assert client.post(route).status_code == 404


def test_login_success_failure_cookie_flags_and_logout(
    client: TestClient,
    db_session_factory,
) -> None:
    with db_session_factory() as db:
        bootstrap_single_user(db, "pengelola", "SecurePass123!")

    login_page = client.get("/login")
    csrf = _extract_login_csrf(login_page.text)

    bad_login = client.post(
        "/login",
        data={"username": "pengelola", "password": "WrongPassword", "csrf_token": csrf},
        follow_redirects=False,
    )
    assert bad_login.status_code == 401

    ok_login = client.post(
        "/login",
        data={"username": "pengelola", "password": "SecurePass123!", "csrf_token": csrf},
        follow_redirects=False,
    )
    assert ok_login.status_code == 303
    assert ok_login.headers["location"] == "/"
    set_cookie = ok_login.headers.get("set-cookie", "").lower()
    assert f"{settings.SESSION_COOKIE_NAME}=" in set_cookie
    assert "httponly" in set_cookie
    assert "samesite=lax" in set_cookie

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json() == {"username": "pengelola", "role": SINGLE_ROLE}

    dash = client.get("/")
    dash_csrf = _extract_dashboard_csrf(dash.text)

    bad_logout = client.post("/logout", data={"csrf_token": "invalid-csrf"}, follow_redirects=False)
    assert bad_logout.status_code == 403

    good_logout = client.post("/logout", data={"csrf_token": dash_csrf}, follow_redirects=False)
    assert good_logout.status_code == 303
    assert good_logout.headers["location"] == "/login"
    assert client.get("/api/auth/me").status_code == 401


def test_login_csrf_rejection_and_rate_limiting(
    client: TestClient,
    db_session_factory,
) -> None:
    with db_session_factory() as db:
        bootstrap_single_user(db, "pengelola", "SecurePass123!")

    login_page = client.get("/login")
    csrf = _extract_login_csrf(login_page.text)

    csrf_fail = client.post(
        "/login",
        data={"username": "pengelola", "password": "SecurePass123!", "csrf_token": "tampered"},
        follow_redirects=False,
    )
    assert csrf_fail.status_code == 403

    # Re-fetch valid CSRF and exceed max attempts (5)
    login_page = client.get("/login")
    csrf = _extract_login_csrf(login_page.text)
    for _ in range(settings.LOGIN_RATE_LIMIT_MAX_ATTEMPTS):
        res = client.post(
            "/login",
            data={"username": "pengelola", "password": "wrong-password", "csrf_token": csrf},
            follow_redirects=False,
        )
        assert res.status_code == 401

    limited = client.post(
        "/login",
        data={"username": "pengelola", "password": "SecurePass123!", "csrf_token": csrf},
        follow_redirects=False,
    )
    assert limited.status_code == 429


def test_reset_endpoint_protection_and_esp32_ingest_without_session(
    client: TestClient,
    db_session_factory,
) -> None:
    # ESP32 telemetry works without browser session or CSRF
    esp_res = client.post(
        "/api/sensor",
        json={
            "device_id": settings.DEFAULT_DEVICE_ID,
            "suhu_udara": 28.4,
            "kelembapan_udara": 73.0,
            "kelembapan_tanah": 45.0,
        },
    )
    assert esp_res.status_code == 201

    # Reset rejected without session
    assert client.post("/api/sensor/reset").status_code == 401

    # Authenticate
    with db_session_factory() as db:
        bootstrap_single_user(db, "pengelola", "SecurePass123!")
    _, dash_csrf = _login(client, "pengelola", "SecurePass123!")

    # Reset rejected without CSRF header
    assert client.post("/api/sensor/reset").status_code == 403

    # Reset succeeds with session + CSRF
    ok_reset = client.post("/api/sensor/reset", headers={"X-CSRF-Token": dash_csrf})
    assert ok_reset.status_code == 200


def test_latest_and_history_filter_by_default_device_id_and_polling_readonly(
    client: TestClient,
    db_session_factory,
) -> None:
    # Default device sends reading
    res1 = client.post(
        "/api/sensor",
        json={
            "device_id": settings.DEFAULT_DEVICE_ID,
            "suhu_udara": 27.0,
            "kelembapan_udara": 75.0,
            "kelembapan_tanah": 40.0,
        },
    )
    assert res1.status_code == 201

    # Different device sends reading after default device
    res2 = client.post(
        "/api/sensor",
        json={
            "device_id": "ritx-node-02",
            "suhu_udara": 39.9,
            "kelembapan_udara": 30.0,
            "kelembapan_tanah": 10.0,
        },
    )
    assert res2.status_code == 201

    # latest and history must only return DEFAULT_DEVICE_ID
    for _ in range(3):
        latest = client.get("/api/sensor/latest").json()["latest"]
        assert latest is not None
        assert latest["device_id"] == settings.DEFAULT_DEVICE_ID
        assert latest["suhu_udara"] == 27.0

        hist = client.get("/api/sensor/history").json()
        assert len(hist["history"]) == 1
        assert hist["history"][0]["device_id"] == settings.DEFAULT_DEVICE_ID

    # Polling did not create extra readings for DEFAULT_DEVICE_ID
    with db_session_factory() as db:
        assert (
            db.query(SensorReading)
            .filter(SensorReading.device_id == settings.DEFAULT_DEVICE_ID)
            .count()
            == 1
        )
        assert db.query(SensorLatest).count() == 2


def test_simulator_isolated_in_ui_and_cors_wildcard_removed(
    client: TestClient,
    db_session_factory,
) -> None:
    with db_session_factory() as db:
        bootstrap_single_user(db, "pengelola", "SecurePass123!")
    _, _ = _login(client, "pengelola", "SecurePass123!")

    dash = client.get("/")
    assert dash.status_code == 200
    assert 'id="simulateBtn"' not in dash.text
    assert "Development Tools" not in dash.text
    assert "fetch('/api/sensor'" not in dash.text

    mon = client.get("/monitoring")
    assert mon.status_code == 200
    assert "fetch('/api/sensor'" not in mon.text

    # No wildcard CORS header returned on cross-origin request
    cors_res = client.get("/health", headers={"Origin": "https://evil.example.com"})
    assert cors_res.status_code == 200
    assert "access-control-allow-origin" not in {k.lower() for k in cors_res.headers}


def test_lifespan_does_not_call_create_all(monkeypatch: pytest.MonkeyPatch) -> None:
    called = False

    def fail_create_all(*args, **kwargs):
        nonlocal called
        called = True
        raise AssertionError("Base.metadata.create_all() must not run on startup!")

    monkeypatch.setattr(Base.metadata, "create_all", fail_create_all)
    with TestClient(main_module.app) as test_client:
        res = test_client.get("/health")
        assert res.status_code == 200
    assert called is False
