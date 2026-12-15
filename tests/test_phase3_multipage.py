import re
from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.database import Base, get_db
from app.main import app
from app.models.activity_log import ActivityLog
from app.models.notification import Notification
from app.services.auth_service import bootstrap_single_user


@pytest.fixture()
def db_session_factory(tmp_path: Path):
    """Provide an isolated temporary SQLite sessionmaker for Phase 3 tests."""
    db_file = tmp_path / "test_phase3.db"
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
    """Provide a TestClient backed by an isolated temporary SQLite database."""

    def override_get_db() -> Generator[Session, None, None]:
        db = db_session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def _login_operator(client: TestClient, db_session_factory) -> str:
    with db_session_factory() as db:
        bootstrap_single_user(db, "operator_p3", "Phase3SecurePass!")

    login_page = client.get("/login")
    assert login_page.status_code == 200
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', login_page.text)
    assert match is not None
    login_csrf = match.group(1)

    res = client.post(
        "/login",
        data={
            "username": "operator_p3",
            "password": "Phase3SecurePass!",
            "csrf_token": login_csrf,
        },
        follow_redirects=False,
    )
    assert res.status_code == 303

    home = client.get("/")
    assert home.status_code == 200
    meta_match = re.search(r'<meta name="csrf-token" content="([^"]*)"', home.text)
    assert meta_match is not None
    return meta_match.group(1)


ALL_AUTHENTICATED_PAGES = [
    ("/", "Dashboard"),
    ("/monitoring", "Monitoring"),
    ("/pump", "Kontrol Pompa"),
    ("/settings/thresholds", "Pengaturan Tanaman & Threshold"),
    ("/activities", "Riwayat Aktivitas"),
    ("/reports", "Laporan"),
    ("/about", "Tentang Sistem"),
]


def test_all_pages_require_authentication_and_obsolete_routes_404(
    client: TestClient,
) -> None:
    for path, _ in ALL_AUTHENTICATED_PAGES:
        res = client.get(path, follow_redirects=False)
        assert res.status_code == 303, f"Expected redirect for {path}"
        assert res.headers["location"] == "/login"

    for api_path in ("/api/activities", "/api/notifications"):
        res = client.get(api_path)
        assert res.status_code == 401

    for obsolete in ("/lands", "/users", "/register"):
        res = client.get(obsolete, follow_redirects=False)
        assert res.status_code == 404


def test_navigation_active_state_and_obsolete_menus_removed(
    client: TestClient,
    db_session_factory,
) -> None:
    _login_operator(client, db_session_factory)

    for path, label in ALL_AUTHENTICATED_PAGES:
        res = client.get(path)
        assert res.status_code == 200
        html = res.text

        # All 7 official sidebar links exist on every page
        for target_path, _ in ALL_AUTHENTICATED_PAGES:
            assert f'href="{target_path}"' in html

        # Active route marker points to current page
        escaped_path = re.escape(path)
        assert re.search(
            rf'href="{escaped_path}"[^>]*aria-current="page"',
            html,
        ), f"Expected aria-current='page' on {path} ({label})"

        # Obsolete v3.1 menu names must never appear
        assert "Manajemen Lahan" not in html
        assert "Manajemen Pengguna" not in html
        assert "Admin/Installer" not in html
        assert "Land Manager" not in html

        # Bell icon & theme toggle exist across all pages
        assert 'id="notifBtn"' in html
        assert 'id="themeToggle"' in html


def test_dashboard_summary_cleanup_and_dedicated_pages(
    client: TestClient,
    db_session_factory,
) -> None:
    _login_operator(client, db_session_factory)

    dash = client.get("/")
    assert dash.status_code == 200
    assert "Informasi Lahan" not in dash.text
    assert "Peringatan Penting" not in dash.text
    assert "Aktivitas Terakhir" not in dash.text
    assert "Development Tools" not in dash.text
    assert 'href="/monitoring"' in dash.text
    assert 'href="/pump"' in dash.text
    assert 'href="/reports"' in dash.text
    assert 'id="resetChartBtn"' in dash.text
    assert "Reset Grafik" in dash.text
    assert "bg-transparent" in dash.text
    assert "Menunggu data sensor baru..." in dash.text
    assert "/api/sensor/reset" not in dash.text

    mon = client.get("/monitoring")
    assert mon.status_code == 200
    assert "Monitoring Sensor Real-Time" in mon.text
    assert "Menunggu Integrasi Sensor" in mon.text
    assert "/api/monitoring/status" in mon.text
    assert 'id="resetChartBtn"' in mon.text
    assert "Reset Grafik" in mon.text
    assert "bg-transparent" in mon.text
    assert "Menunggu data sensor baru..." in mon.text
    assert "/api/sensor/reset" not in mon.text

    pump = client.get("/pump")
    assert pump.status_code == 200
    assert "Kontrol Pompa" in pump.text
    assert "Belum Terintegrasi" in pump.text
    assert "disabled" in pump.text
    assert "Mode AUTO" in pump.text
    assert "Mode MANUAL" in pump.text

    about = client.get("/about")
    assert about.status_code == 200
    assert "Tentang Sistem" in about.text
    assert "Developer Mode" in about.text
    assert "OFF (Default)" in about.text
    assert "7 kali" in about.text


def test_notifications_from_actual_data_dedup_and_mark_read_csrf(
    client: TestClient,
    db_session_factory,
) -> None:
    csrf = _login_operator(client, db_session_factory)

    # Empty initially when no sensor data exists
    res0 = client.get("/api/notifications")
    assert res0.status_code == 200
    data0 = res0.json()
    assert data0["unread_count"] == 0
    assert data0["items"] == []

    # Save plant threshold + ingest out-of-range reading
    put_res = client.put(
        "/api/settings/thresholds",
        headers={"X-CSRF-Token": csrf},
        json={
            "plant_name": "Cabai Rawit",
            "suhu_min": 22.0,
            "suhu_max": 30.0,
            "kelembapan_udara_min": 50.0,
            "kelembapan_udara_max": 80.0,
            "kelembapan_tanah_min": 40.0,
            "kelembapan_tanah_max": 75.0,
        },
    )
    assert put_res.status_code == 200

    ingest = client.post(
        "/api/sensor",
        json={
            "device_id": settings.DEFAULT_DEVICE_ID,
            "suhu_udara": 35.0,
            "kelembapan_udara": 65.0,
            "kelembapan_tanah": 25.0,
        },
    )
    assert ingest.status_code == 201

    # Poll /api/notifications multiple times -> must deduplicate!
    res1 = client.get("/api/notifications")
    assert res1.status_code == 200
    data1 = res1.json()
    assert data1["unread_count"] == 2
    dedup_keys = {item["dedup_key"] for item in data1["items"]}
    assert dedup_keys == {"temp_above_max", "soil_below_min"}

    res2 = client.get("/api/notifications")
    assert res2.status_code == 200
    assert res2.json()["unread_count"] == 2
    with db_session_factory() as db:
        assert db.query(Notification).count() == 2

    target_id = data1["items"][0]["id"]

    # Mark-as-read without CSRF must be rejected
    no_csrf = client.post(f"/api/notifications/{target_id}/read")
    assert no_csrf.status_code == 403

    # Mark-as-read with CSRF succeeds
    read_one = client.post(
        f"/api/notifications/{target_id}/read",
        headers={"X-CSRF-Token": csrf},
    )
    assert read_one.status_code == 200
    assert read_one.json()["is_read"] is True

    res3 = client.get("/api/notifications")
    assert res3.json()["unread_count"] == 1

    # Mark-all-read requires CSRF
    no_csrf_all = client.post("/api/notifications/read-all")
    assert no_csrf_all.status_code == 403

    read_all = client.post(
        "/api/notifications/read-all",
        headers={"X-CSRF-Token": csrf},
    )
    assert read_all.status_code == 200
    assert read_all.json()["updated_count"] == 1

    res4 = client.get("/api/notifications")
    assert res4.json()["unread_count"] == 0


def test_activity_logging_actual_events_no_secrets_and_polling_no_logs(
    client: TestClient,
    db_session_factory,
) -> None:
    csrf = _login_operator(client, db_session_factory)

    # Save threshold -> threshold activity recorded
    put_res = client.put(
        "/api/settings/thresholds",
        headers={"X-CSRF-Token": csrf},
        json={
            "plant_name": "Tomat",
            "suhu_min": 20.0,
            "suhu_max": 30.0,
            "kelembapan_udara_min": 50.0,
            "kelembapan_udara_max": 85.0,
            "kelembapan_tanah_min": 35.0,
            "kelembapan_tanah_max": 75.0,
        },
    )
    assert put_res.status_code == 200

    # Reset sensor -> system activity recorded
    reset_res = client.post("/api/sensor/reset", headers={"X-CSRF-Token": csrf})
    assert reset_res.status_code == 200

    with db_session_factory() as db:
        count_before_polling = db.query(ActivityLog).count()
    assert count_before_polling == 3  # login_success, threshold_created, sensor_reset

    # Dashboard / Monitoring polling must NOT create activity logs
    for _ in range(4):
        assert client.get("/api/sensor/latest").status_code == 200
        assert client.get("/api/sensor/history").status_code == 200
        assert client.get("/api/monitoring/status").status_code == 200
        assert client.get("/api/notifications").status_code == 200

    with db_session_factory() as db:
        assert db.query(ActivityLog).count() == count_before_polling

    # Verify /api/activities returns recorded events without secrets
    act_res = client.get("/api/activities")
    assert act_res.status_code == 200
    act_data = act_res.json()
    assert act_data["total"] == 3
    actions = {item["action"] for item in act_data["items"]}
    assert actions == {"login_success", "threshold_created", "sensor_reset"}
    serialized = act_res.text
    assert "Phase3SecurePass!" not in serialized
    assert csrf not in serialized

    # Category filter
    auth_only = client.get("/api/activities?category=auth").json()
    assert auth_only["total"] == 1
    assert auth_only["items"][0]["action"] == "login_success"

    # Invalid date range returns 400
    bad_dates = client.get("/api/activities?start_date=2026-12-20&end_date=2026-12-10")
    assert bad_dates.status_code == 400

    # Valid WIB today date filter includes today's logs
    wib_today = datetime.now(timezone.utc).astimezone(timezone(timedelta(hours=7))).date().isoformat()
    today_res = client.get(f"/api/activities?start_date={wib_today}&end_date={wib_today}")
    assert today_res.status_code == 200
    assert today_res.json()["total"] == 3

    # Logout records logout activity
    logout_res = client.post("/logout", data={"csrf_token": csrf}, follow_redirects=False)
    assert logout_res.status_code == 303
    with db_session_factory() as db:
        latest_log = db.query(ActivityLog).order_by(ActivityLog.id.desc()).first()
        assert latest_log is not None
        assert latest_log.action == "logout"
