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
from app.models.developer_setting import DeveloperSetting
from app.models.sensor import SensorLatest, SensorReading
from app.schemas.sensor import SensorCreate
from app.services.auth_service import bootstrap_single_user
from app.services.developer_log_service import (
    clear_system_logs_for_tests,
    record_system_log,
    redact_sensitive_text,
)
from app.services.developer_service import reset_simulator
from app.services.sensor_service import create_sensor_reading

DEV_HTML_PAGES = [
    ("/developer/device", "Device Diagnostics"),
    ("/developer/sensors", "Sensor Diagnostics"),
    ("/developer/calibration", "Sensor Calibration"),
    ("/developer/hardware", "Hardware Testing"),
    ("/developer/simulator", "Data Simulator"),
    ("/developer/logs", "System Logs"),
    ("/developer/settings", "Advanced Settings"),
]


@pytest.fixture()
def db_session_factory(tmp_path: Path):
    """Provide an isolated temporary SQLite sessionmaker for Phase 4 tests."""
    reset_simulator()
    clear_system_logs_for_tests()
    db_file = tmp_path / "test_phase4.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    yield TestingSessionLocal
    reset_simulator()
    clear_system_logs_for_tests()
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
        bootstrap_single_user(db, "operator_p4", "Phase4SecurePass!")

    login_page = client.get("/login")
    assert login_page.status_code == 200
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', login_page.text)
    assert match is not None
    login_csrf = match.group(1)

    res = client.post(
        "/login",
        data={
            "username": "operator_p4",
            "password": "Phase4SecurePass!",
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


def test_developer_mode_default_off_and_backend_guards(
    client: TestClient,
    db_session_factory,
) -> None:
    # Unauthenticated access is blocked
    assert client.get("/api/developer/mode").status_code == 401
    assert client.get("/api/developer/device").status_code == 401
    for path, _ in DEV_HTML_PAGES:
        res = client.get(path, follow_redirects=False)
        assert res.status_code == 303
        assert res.headers["location"] == "/login"

    _login_operator(client, db_session_factory)

    # Default OFF
    mode_res = client.get("/api/developer/mode")
    assert mode_res.status_code == 200
    assert mode_res.json()["enabled"] is False

    # Sidebar must NOT show Dev Mode menus or disable button when OFF
    about_res = client.get("/about")
    assert about_res.status_code == 200
    assert "OFF (Default)" in about_res.text
    assert 'id="appVersionLabel"' in about_res.text
    assert 'id="enableDevModeModal"' in about_res.text
    assert 'id="disableDevModeSidebarBtn"' not in about_res.text
    assert 'data-dev-sidebar-section="true"' not in about_res.text

    # All Developer Mode pages redirect to /about and APIs return 403 when OFF
    for path, _ in DEV_HTML_PAGES:
        res = client.get(path, follow_redirects=False)
        assert res.status_code == 303
        assert res.headers["location"] == "/about"

    for api_path in (
        "/api/developer/device",
        "/api/developer/sensors",
        "/api/developer/calibration",
        "/api/developer/hardware",
        "/api/developer/simulator",
        "/api/developer/logs",
        "/api/developer/settings",
    ):
        assert client.get(api_path).status_code == 403


def test_developer_mode_activation_sidebar_disable_and_cleanup(
    client: TestClient,
    db_session_factory,
) -> None:
    csrf = _login_operator(client, db_session_factory)

    # CSRF required
    assert client.post("/api/developer/mode", json={"enabled": True}).status_code == 403

    # Activate Developer Mode
    on_res = client.post(
        "/api/developer/mode",
        headers={"X-CSRF-Token": csrf},
        json={"enabled": True},
    )
    assert on_res.status_code == 200
    assert on_res.json()["enabled"] is True

    # Verify sidebar shows all 7 menus AND single footer disable button
    for path, title in DEV_HTML_PAGES:
        page = client.get(path)
        assert page.status_code == 200
        assert title in page.text
        assert 'data-dev-sidebar-section="true"' in page.text
        assert 'id="disableDevModeSidebarBtn"' in page.text
        assert "Nonaktifkan Mode Developer" in page.text
        assert re.search(rf'href="{re.escape(path)}"[^>]*aria-current="page"', page.text)

    # Disable button MUST appear ONLY once (in sidebar footer), NOT inside <main> of /about or /developer/settings
    about_on = client.get("/about").text
    assert about_on.count('id="disableDevModeSidebarBtn"') == 1
    about_main = about_on.split("<main", 1)[1].split("</main>", 1)[0]
    assert 'id="disableDevMode' not in about_main
    assert not any(
        "Nonaktifkan Mode Developer" in btn
        for btn in re.findall(r"<button\b[\s\S]*?</button>", about_main)
    )

    adv_on = client.get("/developer/settings").text
    assert adv_on.count('id="disableDevModeSidebarBtn"') == 1
    adv_main = adv_on.split("<main", 1)[1].split("</main>", 1)[0]
    assert 'id="disableDevMode' not in adv_main
    assert not any(
        "Nonaktifkan Mode Developer" in btn
        for btn in re.findall(r"<button\b[\s\S]*?</button>", adv_main)
    )

    # Start simulator step before disabling
    step_res = client.post(
        "/api/developer/simulator/step",
        headers={"X-CSRF-Token": csrf},
        json={
            "suhu_udara": 28.0,
            "kelembapan_udara": 70.0,
            "kelembapan_tanah": 25.0,
            "rain_detected": False,
        },
    )
    assert step_res.status_code == 200
    assert step_res.json()["running"] is True
    assert step_res.json()["step_count"] == 1

    # Deactivate via backend endpoint (triggered from sidebar footer confirmation)
    off_res = client.post(
        "/api/developer/mode",
        headers={"X-CSRF-Token": csrf},
        json={"enabled": False},
    )
    assert off_res.status_code == 200
    assert off_res.json()["enabled"] is False

    # Access immediately revoked + sidebar cleaned + simulator stopped & cleared
    assert client.get("/developer/device", follow_redirects=False).status_code == 303
    assert client.get("/api/developer/simulator").status_code == 403
    dash_after = client.get("/").text
    assert 'id="disableDevModeSidebarBtn"' not in dash_after
    assert 'data-dev-sidebar-section="true"' not in dash_after

    # Activity logs recorded enable & disable
    with db_session_factory() as db:
        row = db.query(DeveloperSetting).first()
        assert row is not None and row.developer_mode_enabled is False
        actions = [a.action for a in db.query(ActivityLog).all()]
        assert "developer_mode_enabled" in actions
        assert "developer_mode_disabled" in actions


def test_device_and_sensor_diagnostics_accuracy(
    client: TestClient,
    db_session_factory,
) -> None:
    csrf = _login_operator(client, db_session_factory)
    assert client.post(
        "/api/developer/mode",
        headers={"X-CSRF-Token": csrf},
        json={"enabled": True},
    ).status_code == 200

    # Empty state: unavailable, FC-37 unintegrated
    dev0 = client.get("/api/developer/device").json()
    assert dev0["device_id"] == settings.DEFAULT_DEVICE_ID
    assert dev0["is_online"] is False
    assert dev0["last_telemetry_wib"] is None

    sens0 = client.get("/api/developer/sensors").json()
    by_key0 = {s["key"]: s for s in sens0["sensors"]}
    assert by_key0["suhu_udara"]["status"] == "unavailable"
    assert by_key0["deteksi_hujan"]["status"] == "unintegrated"
    assert by_key0["deteksi_hujan"]["status_label"] == "Belum Terintegrasi"

    # Fresh telemetry -> valid & online
    with db_session_factory() as db:
        create_sensor_reading(
            db,
            SensorCreate(
                device_id=settings.DEFAULT_DEVICE_ID,
                suhu_udara=27.5,
                kelembapan_udara=72.0,
                kelembapan_tanah=48.0,
            ),
            now=datetime.now(timezone.utc),
        )

    dev1 = client.get("/api/developer/device").json()
    assert dev1["is_online"] is True
    assert dev1["connection_status"] == "ONLINE"
    assert dev1["total_history_rows"] == 1

    sens1 = client.get("/api/developer/sensors").json()
    by_key1 = {s["key"]: s for s in sens1["sensors"]}
    assert by_key1["suhu_udara"]["status"] == "valid"
    assert by_key1["kelembapan_udara"]["status"] == "valid"
    assert by_key1["kelembapan_tanah"]["status"] == "valid"
    assert by_key1["deteksi_hujan"]["status"] == "unintegrated"

    # Stale telemetry -> stale & offline
    with db_session_factory() as db:
        snap = db.query(SensorLatest).first()
        assert snap is not None
        snap.updated_at = (datetime.now(timezone.utc) - timedelta(seconds=60)).replace(tzinfo=None)
        db.commit()

    dev2 = client.get("/api/developer/device").json()
    assert dev2["is_online"] is False
    assert "OFFLINE" in dev2["connection_status"]
    sens2 = client.get("/api/developer/sensors").json()
    assert {s["key"]: s["status"] for s in sens2["sensors"]}["suhu_udara"] == "stale"


def test_calibration_hardware_and_simulator_isolation(
    client: TestClient,
    db_session_factory,
) -> None:
    csrf = _login_operator(client, db_session_factory)
    client.post("/api/developer/mode", headers={"X-CSRF-Token": csrf}, json={"enabled": True})

    firmware_before = Path("firmware/main.py").read_text(encoding="utf-8")

    # Calibration validation
    bad_cal = client.put(
        "/api/developer/calibration",
        headers={"X-CSRF-Token": csrf},
        json={"dry_val": 1600, "wet_val": 2600},
    )
    assert bad_cal.status_code == 422

    bad_bool = client.put(
        "/api/developer/calibration",
        headers={"X-CSRF-Token": csrf},
        json={"dry_val": True, "wet_val": 1500},
    )
    assert bad_bool.status_code == 422

    ok_cal = client.put(
        "/api/developer/calibration",
        headers={"X-CSRF-Token": csrf},
        json={"dry_val": 2700, "wet_val": 1550},
    )
    assert ok_cal.status_code == 200
    cal_data = ok_cal.json()
    assert cal_data["dry_val"] == 2700
    assert cal_data["wet_val"] == 1550
    assert cal_data["requires_firmware_upload"] is True
    assert cal_data["physical_test_verified"] is False
    assert Path("firmware/main.py").read_text(encoding="utf-8") == firmware_before

    # Hardware testing + Emergency OFF
    hw = client.get("/api/developer/hardware").json()
    assert hw["pump_integrated"] is False
    assert hw["fc37_integrated"] is False
    assert hw["command_channel_ready"] is False
    assert hw["gpio_direct_drive_forbidden"] is True

    em_off = client.post("/api/developer/hardware/emergency-off", headers={"X-CSRF-Token": csrf})
    assert em_off.status_code == 200
    assert em_off.json()["physical_pump_activated"] is False

    # Isolated simulator MUST NOT write to sensor_latest or sensor_readings
    s1 = client.post(
        "/api/developer/simulator/step",
        headers={"X-CSRF-Token": csrf},
        json={"suhu_udara": 31.0, "kelembapan_udara": 65.0, "kelembapan_tanah": 25.0, "rain_detected": False},
    ).json()
    assert s1["is_isolated"] is True
    assert s1["touches_physical_tables"] is False
    assert s1["current"]["pump_simulated_on"] is True  # < 30% & no rain

    # Rain overrides < 30% -> pump simulated OFF
    s2 = client.post(
        "/api/developer/simulator/step",
        headers={"X-CSRF-Token": csrf},
        json={"suhu_udara": 28.0, "kelembapan_udara": 88.0, "kelembapan_tanah": 20.0, "rain_detected": True},
    ).json()
    assert s2["current"]["pump_simulated_on"] is False

    # Physical sensor tables remain completely untouched (0 rows)
    with db_session_factory() as db:
        assert db.query(SensorLatest).count() == 0
        assert db.query(SensorReading).count() == 0

    reset_res = client.post("/api/developer/simulator/reset", headers={"X-CSRF-Token": csrf}).json()
    assert reset_res["step_count"] == 0
    assert reset_res["history"] == []


def test_system_logs_redaction_and_advanced_settings(
    client: TestClient,
    db_session_factory,
) -> None:
    csrf = _login_operator(client, db_session_factory)
    client.post("/api/developer/mode", headers={"X-CSRF-Token": csrf}, json={"enabled": True})

    # Verify redaction masks credentials, DB URL, tokens, and Wi-Fi passwords
    redacted = redact_sensitive_text(
        "Connect mysql+pymysql://root:SuperSecret@127.0.0.1/db_agri "
        "password=MyPass123 WIFI_PASS=WifiSecret99 token=TokAbc123"
    )
    assert "SuperSecret" not in redacted
    assert "MyPass123" not in redacted
    assert "WifiSecret99" not in redacted
    assert "TokAbc123" not in redacted
    assert "[REDACTED]" in redacted

    record_system_log(
        "auth",
        "WARNING",
        "Auth retry password=HiddenPassword123 DATABASE_URL=mysql+pymysql://user:pw@localhost/db_agri",
        source="auth_test",
    )

    logs_res = client.get("/api/developer/logs?category=auth&level=WARNING")
    assert logs_res.status_code == 200
    body = logs_res.text
    assert "HiddenPassword123" not in body
    assert "user:pw" not in body
    assert logs_res.json()["total"] >= 1

    assert client.get("/api/developer/logs?category=invalid_cat").status_code == 400

    # Advanced settings validation & update
    bad_adv = client.put(
        "/api/developer/settings",
        headers={"X-CSRF-Token": csrf},
        json={"stale_threshold_seconds": 1, "dashboard_poll_ms": 3000, "log_retention_limit": 200},
    )
    assert bad_adv.status_code == 422

    ok_adv = client.put(
        "/api/developer/settings",
        headers={"X-CSRF-Token": csrf},
        json={"stale_threshold_seconds": 15, "dashboard_poll_ms": 4000, "log_retention_limit": 150},
    )
    assert ok_adv.status_code == 200
    assert ok_adv.json()["stale_threshold_seconds"] == 15
    assert ok_adv.json()["dashboard_poll_ms"] == 4000
    assert ok_adv.json()["log_retention_limit"] == 150
