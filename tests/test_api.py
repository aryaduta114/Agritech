import re
from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.database import Base, get_db
from app.main import app
from app.schemas.sensor import SensorCreate
from app.services.auth_service import bootstrap_single_user
from app.services.sensor_service import create_sensor_reading


@pytest.fixture()
def db_session_factory(tmp_path: Path):
    """Provide an isolated temporary SQLite sessionmaker."""
    db_file = tmp_path / "test_ritx.db"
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


def _login_test_operator(client: TestClient, db_session_factory) -> str:
    """Create a test pengelola_sistem account, log in, and return dashboard CSRF token."""
    with db_session_factory() as db:
        bootstrap_single_user(db, "operator_test", "OperatorPass123!")

    login_page = client.get("/login")
    assert login_page.status_code == 200
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', login_page.text)
    assert match is not None
    login_csrf = match.group(1)

    res = client.post(
        "/login",
        data={
            "username": "operator_test",
            "password": "OperatorPass123!",
            "csrf_token": login_csrf,
        },
        follow_redirects=False,
    )
    assert res.status_code == 303
    dash = client.get("/")
    assert dash.status_code == 200
    meta_match = re.search(r'<meta name="csrf-token" content="([^"]+)"', dash.text)
    assert meta_match is not None
    return meta_match.group(1)


def test_dashboard_and_health(client: TestClient, db_session_factory) -> None:
    _login_test_operator(client, db_session_factory)
    res_home = client.get("/")
    assert res_home.status_code == 200
    assert "text/html" in res_home.headers["content-type"]
    assert "RiTx Monitoring" in res_home.text
    assert "RiTx AgriTech" in res_home.text
    assert "/api/sensor/latest" in res_home.text
    assert "LATEST_POLL_MS = 3000" in res_home.text
    assert "MAX_LIVE_POINTS = 60" in res_home.text
    assert "diffSeconds <= 10" in res_home.text
    assert "pointRadius: 0" in res_home.text
    assert "yTemp" in res_home.text
    assert "yHum" in res_home.text
    assert "OFFLINE" in res_home.text
    assert "cache: 'no-store'" in res_home.text
    assert "Deteksi Hujan" in res_home.text
    assert "Menunggu Integrasi Sensor" in res_home.text
    assert "Kontrol Pompa" in res_home.text
    assert "Belum Terintegrasi" in res_home.text
    assert 'href="/monitoring"' in res_home.text
    assert 'href="/pump"' in res_home.text
    assert 'href="/reports"' in res_home.text
    assert "Informasi Lahan" not in res_home.text
    assert "Peringatan Penting" not in res_home.text
    assert "Aktivitas Terakhir" not in res_home.text
    assert "Development Tools" not in res_home.text
    assert "resetConfirmBox" not in res_home.text
    assert ">1 Jam<" not in res_home.text
    assert ">7 Hari<" not in res_home.text

    res_health = client.get("/health")
    assert res_health.status_code == 200
    assert res_health.json() == {
        "message": "AgriTech API is running",
        "status": "success",
    }


def test_empty_history(client: TestClient) -> None:
    res_latest = client.get("/api/sensor/latest")
    assert res_latest.status_code == 200
    assert res_latest.json() == {"latest": None}

    res = client.get("/api/sensor/history")
    assert res.status_code == 200
    assert res.json() == {"latest": None, "history": []}


def test_post_sensor_phase1_and_phase2(client: TestClient) -> None:
    payload_p1 = {
        "device_id": "ritx-node-01",
        "suhu_udara": 29,
        "kelembapan_udara": 70,
        "kelembapan_tanah": None,
    }
    res1 = client.post("/api/sensor", json=payload_p1)
    assert res1.status_code == 201
    body1 = res1.json()
    assert body1["status"] == "ok"
    assert body1["history_recorded"] is True
    assert body1["data"]["device_id"] == "ritx-node-01"
    assert body1["data"]["suhu_udara"] == 29.0
    assert body1["data"]["kelembapan_udara"] == 70.0
    assert body1["data"]["kelembapan_tanah"] is None
    assert body1["data"]["created_at"].endswith("Z")

    payload_p2 = {
        "device_id": "  ritx-node-02  ",
        "suhu_udara": 30.4,
        "kelembapan_udara": 65.2,
        "kelembapan_tanah": 62.5,
    }
    res2 = client.post("/api/sensor", json=payload_p2)
    assert res2.status_code == 201
    body2 = res2.json()
    assert body2["history_recorded"] is True
    assert body2["data"]["device_id"] == "ritx-node-02"
    assert body2["data"]["kelembapan_tanah"] == 62.5


def test_default_device_id_when_omitted_or_blank(client: TestClient) -> None:
    res_omitted = client.post(
        "/api/sensor",
        json={"suhu_udara": 27.5, "kelembapan_udara": 72.0},
    )
    assert res_omitted.status_code == 201
    assert res_omitted.json()["data"]["device_id"] == "ritx-node-01"

    res_blank = client.post(
        "/api/sensor",
        json={"device_id": "   ", "suhu_udara": 28.0, "kelembapan_udara": 71.0},
    )
    assert res_blank.status_code == 201
    assert res_blank.json()["data"]["device_id"] == "ritx-node-01"


@pytest.mark.parametrize(
    "invalid_payload",
    [
        {"kelembapan_udara": 70.0},
        {"suhu_udara": True, "kelembapan_udara": 70.0},
        {"suhu_udara": 29.5, "kelembapan_udara": "not-a-number"},
        {"suhu_udara": "nan", "kelembapan_udara": 70.0},
        {"suhu_udara": 29.5, "kelembapan_udara": "inf"},
        {"suhu_udara": 29.5, "kelembapan_udara": 70.0, "kelembapan_tanah": False},
    ],
)
def test_sensor_validation_errors(client: TestClient, invalid_payload: dict) -> None:
    res = client.post("/api/sensor", json=invalid_payload)
    assert res.status_code == 422


def test_snapshot_updates_and_60s_history_throttling(client: TestClient) -> None:
    first = client.post(
        "/api/sensor",
        json={"device_id": "ritx-node-01", "suhu_udara": 28.0, "kelembapan_udara": 70.0},
    )
    assert first.status_code == 201
    assert first.json()["history_recorded"] is True

    second = client.post(
        "/api/sensor",
        json={"device_id": "ritx-node-01", "suhu_udara": 29.5, "kelembapan_udara": 68.0},
    )
    assert second.status_code == 201
    assert second.json()["history_recorded"] is False

    # Dashboard polling multiple times must remain read-only and show latest snapshot
    for _ in range(3):
        latest_res = client.get("/api/sensor/latest").json()
        assert latest_res["latest"]["suhu_udara"] == 29.5
        hist = client.get("/api/sensor/history").json()
        assert hist["latest"]["suhu_udara"] == 29.5
        assert len(hist["history"]) == 1
        assert hist["history"][0]["suhu_udara"] == 28.0


def test_history_limit_ordering_and_reset(
    client: TestClient,
    db_session_factory,
) -> None:
    base_time = datetime(2026, 12, 6, 10, 0, 0, tzinfo=timezone.utc)
    with db_session_factory() as db:
        for i in range(1, 26):
            _, recorded = create_sensor_reading(
                db,
                SensorCreate(
                    device_id="ritx-node-01",
                    suhu_udara=20.0 + i,
                    kelembapan_udara=50.0 + i,
                    kelembapan_tanah=None,
                ),
                now=base_time + timedelta(seconds=65 * i),
            )
            assert recorded is True

    hist_res = client.get("/api/sensor/history")
    assert hist_res.status_code == 200
    data = hist_res.json()
    assert len(data["history"]) == 20
    assert data["history"][0]["id"] == 6
    assert data["history"][-1]["id"] == 25
    assert data["latest"]["suhu_udara"] == 45.0

    csrf_token = _login_test_operator(client, db_session_factory)
    reset_res = client.post("/api/sensor/reset", headers={"X-CSRF-Token": csrf_token})
    assert reset_res.status_code == 200
    assert reset_res.json() == {
        "status": "ok",
        "message": "Semua data sensor berhasil direset.",
    }

    after_reset = client.get("/api/sensor/history")
    assert after_reset.status_code == 200
    assert after_reset.json() == {"latest": None, "history": []}
