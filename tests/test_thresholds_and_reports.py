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
from app.models.sensor import SensorReading
from app.schemas.sensor import SensorCreate
from app.services.auth_service import bootstrap_single_user
from app.services.plant_setting_service import evaluate_monitoring_status
from app.services.report_service import sanitize_csv_cell
from app.services.sensor_service import create_sensor_reading


@pytest.fixture()
def db_session_factory(tmp_path: Path):
    db_file = tmp_path / "test_phase2.db"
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

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def _login_operator(client: TestClient, db_session_factory) -> str:
    with db_session_factory() as db:
        bootstrap_single_user(db, "operator_p2", "OperatorPass123!")

    login_page = client.get("/login")
    assert login_page.status_code == 200
    csrf_match = re.search(r'name="csrf_token"\s+value="([^"]+)"', login_page.text)
    assert csrf_match is not None

    res = client.post(
        "/login",
        data={
            "username": "operator_p2",
            "password": "OperatorPass123!",
            "csrf_token": csrf_match.group(1),
        },
        follow_redirects=False,
    )
    assert res.status_code == 303
    dash = client.get("/")
    assert dash.status_code == 200
    meta_match = re.search(r'<meta name="csrf-token" content="([^"]+)"', dash.text)
    assert meta_match is not None
    return meta_match.group(1)


def test_threshold_and_report_routes_require_login(client: TestClient) -> None:
    for page_url in ("/settings/thresholds", "/reports"):
        res = client.get(page_url, follow_redirects=False)
        assert res.status_code == 303
        assert res.headers["location"] == "/login"

    for api_url in (
        "/api/settings/thresholds",
        "/api/monitoring/status",
        "/api/reports/monitoring?start_date=2026-12-01&end_date=2026-12-07",
        "/api/reports/monitoring/export.csv?start_date=2026-12-01&end_date=2026-12-07",
        "/api/reports/monitoring/export.pdf?start_date=2026-12-01&end_date=2026-12-07",
    ):
        assert client.get(api_url).status_code == 401

    assert client.put("/api/settings/thresholds", json={}).status_code == 401


def test_threshold_crud_csrf_and_validation(client: TestClient, db_session_factory) -> None:
    csrf = _login_operator(client, db_session_factory)

    # Initial unconfigured state (no fabricated agronomic defaults)
    init_res = client.get("/api/settings/thresholds")
    assert init_res.status_code == 200
    init_body = init_res.json()
    assert init_body["configured"] is False
    assert init_body["status_label"] == "Belum Dikonfigurasi"
    assert init_body["plant_name"] is None

    valid_payload = {
        "plant_name": "Cabai Rawit",
        "suhu_min": 20.0,
        "suhu_max": 32.0,
        "kelembapan_udara_min": 55.0,
        "kelembapan_udara_max": 85.0,
        "kelembapan_tanah_min": 40.0,
        "kelembapan_tanah_max": 75.0,
    }

    # Missing CSRF token rejected with 403
    no_csrf = client.put("/api/settings/thresholds", json=valid_payload)
    assert no_csrf.status_code == 403

    # Valid save persists singleton active config
    save_res = client.put(
        "/api/settings/thresholds",
        json=valid_payload,
        headers={"X-CSRF-Token": csrf},
    )
    assert save_res.status_code == 200
    saved = save_res.json()
    assert saved["configured"] is True
    assert saved["status_label"] == "Terkonfigurasi"
    assert saved["plant_name"] == "Cabai Rawit"
    assert saved["suhu_min"] == 20.0
    assert saved["kelembapan_tanah_max"] == 75.0
    assert saved["updated_at_wib"].endswith("WIB")

    # Updating plant name overwrites singleton rather than creating multiple records
    updated_payload = {**valid_payload, "plant_name": "Tomat", "suhu_max": 30.5}
    upd_res = client.put(
        "/api/settings/thresholds",
        json=updated_payload,
        headers={"X-CSRF-Token": csrf},
    )
    assert upd_res.status_code == 200
    assert upd_res.json()["plant_name"] == "Tomat"
    assert upd_res.json()["suhu_max"] == 30.5

    # Invalid ranges / non-finite / out-of-bounds rejected
    bad_payloads = [
        {**valid_payload, "plant_name": "   "},
        {**valid_payload, "suhu_min": 32.0, "suhu_max": 20.0},
        {**valid_payload, "kelembapan_udara_min": 85.0, "kelembapan_udara_max": 85.0},
        {**valid_payload, "kelembapan_tanah_min": -1.0},
        {**valid_payload, "kelembapan_tanah_max": 101.0},
        {**valid_payload, "suhu_min": True},
        {**valid_payload, "suhu_max": "nan"},
    ]
    for bad in bad_payloads:
        r = client.put("/api/settings/thresholds", json=bad, headers={"X-CSRF-Token": csrf})
        assert r.status_code == 422


def test_monitoring_evaluation_statuses(client: TestClient, db_session_factory) -> None:
    csrf = _login_operator(client, db_session_factory)
    base = datetime(2026, 12, 15, 4, 0, 0, tzinfo=timezone.utc)

    # 1. Before thresholds configured -> Belum dikonfigurasi
    with db_session_factory() as db:
        create_sensor_reading(
            db,
            SensorCreate(
                device_id=settings.DEFAULT_DEVICE_ID,
                suhu_udara=28.0,
                kelembapan_udara=70.0,
                kelembapan_tanah=None,
            ),
            now=base,
        )
        ev1 = evaluate_monitoring_status(db, now=base + timedelta(seconds=3))
        assert ev1.configured is False
        assert ev1.suhu_udara.status == "not_configured"
        assert ev1.kelembapan_tanah.status == "not_configured"

    # 2. Configure thresholds
    res = client.put(
        "/api/settings/thresholds",
        json={
            "plant_name": "Selada",
            "suhu_min": 20.0,
            "suhu_max": 30.0,
            "kelembapan_udara_min": 60.0,
            "kelembapan_udara_max": 80.0,
            "kelembapan_tanah_min": 45.0,
            "kelembapan_tanah_max": 75.0,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert res.status_code == 200

    # 3. Null soil => unavailable; temperature normal; humidity below_min
    with db_session_factory() as db:
        create_sensor_reading(
            db,
            SensorCreate(
                device_id=settings.DEFAULT_DEVICE_ID,
                suhu_udara=25.0,
                kelembapan_udara=50.0,
                kelembapan_tanah=None,
            ),
            now=base + timedelta(seconds=70),
        )
        ev2 = evaluate_monitoring_status(db, now=base + timedelta(seconds=72))
        assert ev2.is_stale is False
        assert ev2.suhu_udara.status == "normal"
        assert ev2.kelembapan_udara.status == "below_min"
        assert ev2.kelembapan_tanah.status == "unavailable"

        # 4. Above max soil & stale reading (>10s)
        create_sensor_reading(
            db,
            SensorCreate(
                device_id=settings.DEFAULT_DEVICE_ID,
                suhu_udara=35.0,
                kelembapan_udara=70.0,
                kelembapan_tanah=85.0,
            ),
            now=base + timedelta(seconds=140),
        )
        ev3 = evaluate_monitoring_status(db, now=base + timedelta(seconds=145))
        assert ev3.suhu_udara.status == "above_max"
        assert ev3.kelembapan_udara.status == "normal"
        assert ev3.kelembapan_tanah.status == "above_max"

        ev_stale = evaluate_monitoring_status(db, now=base + timedelta(seconds=160))
        assert ev_stale.is_stale is True
        assert ev_stale.suhu_udara.status == "unavailable"
        assert ev_stale.kelembapan_tanah.status == "unavailable"


def test_monitoring_report_wib_filtering_csv_and_pdf(
    client: TestClient,
    db_session_factory,
) -> None:
    _login_operator(client, db_session_factory)

    # Seed readings across WIB boundary (2026-12-10 WIB = 2026-12-09 17:00 UTC .. 2026-12-10 16:59:59 UTC)
    with db_session_factory() as db:
        # 2026-12-09 16:55 UTC == 2026-12-09 23:55 WIB (excluded from 2026-12-10)
        create_sensor_reading(
            db,
            SensorCreate(
                device_id=settings.DEFAULT_DEVICE_ID,
                suhu_udara=22.0,
                kelembapan_udara=80.0,
                kelembapan_tanah=50.0,
                ph_air=6.5,
            ),
            now=datetime(2026, 12, 9, 16, 55, 0, tzinfo=timezone.utc),
        )
        # 2026-12-09 17:05 UTC == 2026-12-10 00:05 WIB (included!)
        create_sensor_reading(
            db,
            SensorCreate(
                device_id=settings.DEFAULT_DEVICE_ID,
                suhu_udara=26.0,
                kelembapan_udara=70.0,
                kelembapan_tanah=None,
                ph_air=6.8,
            ),
            now=datetime(2026, 12, 9, 17, 5, 0, tzinfo=timezone.utc),
        )
        # 2026-12-10 16:50 UTC == 2026-12-10 23:50 WIB (included!)
        create_sensor_reading(
            db,
            SensorCreate(
                device_id=settings.DEFAULT_DEVICE_ID,
                suhu_udara=30.0,
                kelembapan_udara=60.0,
                kelembapan_tanah=40.0,
            ),
            now=datetime(2026, 12, 10, 16, 50, 0, tzinfo=timezone.utc),
        )
        # Different device ID on 2026-12-10 WIB (must be filtered out!)
        create_sensor_reading(
            db,
            SensorCreate(
                device_id="ritx-node-99",
                suhu_udara=49.0,
                kelembapan_udara=10.0,
                kelembapan_tanah=5.0,
            ),
            now=datetime(2026, 12, 10, 5, 0, 0, tzinfo=timezone.utc),
        )

    # Invalid date queries -> 400
    assert (
        client.get("/api/reports/monitoring?start_date=2026-12-11&end_date=2026-12-10").status_code
        == 400
    )
    assert (
        client.get("/api/reports/monitoring?start_date=2026-01-01&end_date=2026-06-01").status_code
        == 400
    )
    assert (
        client.get("/api/reports/monitoring?start_date=invalid&end_date=2026-12-10").status_code
        == 400
    )

    # Valid period 2026-12-10..2026-12-10 WIB
    rep_res = client.get("/api/reports/monitoring?start_date=2026-12-10&end_date=2026-12-10")
    assert rep_res.status_code == 200
    rep = rep_res.json()
    assert rep["device_id"] == settings.DEFAULT_DEVICE_ID
    assert rep["total_readings"] == 2
    assert rep["suhu_udara"] == {"min": 26.0, "max": 30.0, "avg": 28.0, "valid_count": 2}
    assert rep["kelembapan_tanah"] == {"min": 40.0, "max": 40.0, "avg": 40.0, "valid_count": 1}
    assert rep["rows"][0]["recorded_at_wib"] == "10-12-2026 00:05:00 WIB"
    assert rep["rows"][0]["kelembapan_tanah"] is None
    assert "ph_air" not in rep["rows"][0]

    # CSV export: UTF-8 BOM, headers, WIB timestamp, '--' for null soil
    csv_res = client.get(
        "/api/reports/monitoring/export.csv?start_date=2026-12-10&end_date=2026-12-10"
    )
    assert csv_res.status_code == 200
    assert csv_res.content.startswith(b"\xef\xbb\xbf")
    csv_text = csv_res.content.decode("utf-8-sig")
    assert "10-12-2026 00:05:00 WIB" in csv_text
    assert ",--" in csv_text
    assert "ph_air" not in csv_text.lower()
    assert sanitize_csv_cell("=CMD()") == "'=CMD()"
    assert sanitize_csv_cell("+1+1") == "'+1+1"

    # PDF export: valid %PDF- signature
    pdf_res = client.get(
        "/api/reports/monitoring/export.pdf?start_date=2026-12-10&end_date=2026-12-10"
    )
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"
    assert pdf_res.content.startswith(b"%PDF-")
    assert len(pdf_res.content) > 1000

    # Empty period still exports valid CSV & PDF with explicit empty notice
    empty_rep = client.get("/api/reports/monitoring?start_date=2025-01-01&end_date=2025-01-01")
    assert empty_rep.status_code == 200
    assert empty_rep.json()["total_readings"] == 0

    empty_csv = client.get(
        "/api/reports/monitoring/export.csv?start_date=2025-01-01&end_date=2025-01-01"
    )
    assert empty_csv.status_code == 200
    assert "Tidak ada data pembacaan sensor fisik" in empty_csv.content.decode("utf-8-sig")

    empty_pdf = client.get(
        "/api/reports/monitoring/export.pdf?start_date=2025-01-01&end_date=2025-01-01"
    )
    assert empty_pdf.status_code == 200
    assert empty_pdf.content.startswith(b"%PDF-")

    # Report queries must remain read-only (total rows in DB unchanged = 4)
    with db_session_factory() as db:
        assert db.query(SensorReading).count() == 4


def test_multipage_pdf_export_handles_many_rows(client: TestClient, db_session_factory) -> None:
    _login_operator(client, db_session_factory)
    base = datetime(2026, 12, 11, 1, 0, 0, tzinfo=timezone.utc)
    with db_session_factory() as db:
        for i in range(95):
            create_sensor_reading(
                db,
                SensorCreate(
                    device_id=settings.DEFAULT_DEVICE_ID,
                    suhu_udara=25.0 + (i % 5),
                    kelembapan_udara=70.0,
                    kelembapan_tanah=55.0,
                ),
                now=base + timedelta(minutes=2 * i),
            )

    pdf_res = client.get(
        "/api/reports/monitoring/export.pdf?start_date=2026-12-11&end_date=2026-12-11"
    )
    assert pdf_res.status_code == 200
    assert pdf_res.content.startswith(b"%PDF-")
    assert len(pdf_res.content) > 3000


def test_obsolete_land_management_and_multi_role_menus_removed(
    client: TestClient,
    db_session_factory,
) -> None:
    _login_operator(client, db_session_factory)

    for url in ("/", "/settings/thresholds", "/reports"):
        res = client.get(url)
        assert res.status_code == 200
        assert "Manajemen Lahan" not in res.text
        assert "Manajemen Pengguna" not in res.text
        assert "Pengaturan Tanaman" in res.text
        assert "Laporan" in res.text
        assert "Tentang Sistem" in res.text

    assert client.get("/lands").status_code == 404
