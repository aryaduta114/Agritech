import os
import re
import sqlite3
from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.database import Base, get_db
from app.main import app
from app.models.plant_setting import PlantSetting  # noqa: F401
from app.models.sensor import SensorLatest, SensorReading
from app.models.user import User  # noqa: F401
from app.schemas.sensor import SensorCreate
from app.services.auth_service import bootstrap_single_user
from app.services.sensor_service import create_sensor_reading
from scripts.migrate_sqlite_to_mysql import migrate

MYSQL_TEST_URL = os.getenv(
    "MYSQL_TEST_URL",
    "mysql+pymysql://root:@127.0.0.1:3306/ritx_agritech_test?charset=utf8mb4",
)


@pytest.fixture()
def mysql_engine():
    engine = create_engine(MYSQL_TEST_URL, pool_pre_ping=True)
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield engine
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture()
def mysql_client(mysql_engine) -> Generator[TestClient, None, None]:
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=mysql_engine)

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def test_mysql_tables_use_innodb_and_utf8mb4(mysql_engine) -> None:
    with mysql_engine.connect() as conn:
        rows = conn.execute(
            text(
                """
                SELECT TABLE_NAME, ENGINE, TABLE_COLLATION
                FROM information_schema.TABLES
                WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_NAME IN ('sensor_latest', 'sensor_readings', 'users', 'plant_settings', 'activity_logs', 'notifications', 'developer_settings')
                """
            )
        ).fetchall()

    table_info = {row[0]: (row[1], row[2]) for row in rows}
    assert table_info["sensor_latest"][0] == "InnoDB"
    assert table_info["sensor_latest"][1].startswith("utf8mb4")
    assert table_info["sensor_readings"][0] == "InnoDB"
    assert table_info["sensor_readings"][1].startswith("utf8mb4")
    assert table_info["users"][0] == "InnoDB"
    assert table_info["users"][1].startswith("utf8mb4")
    assert table_info["plant_settings"][0] == "InnoDB"
    assert table_info["plant_settings"][1].startswith("utf8mb4")
    assert table_info["activity_logs"][0] == "InnoDB"
    assert table_info["activity_logs"][1].startswith("utf8mb4")
    assert table_info["notifications"][0] == "InnoDB"
    assert table_info["notifications"][1].startswith("utf8mb4")
    assert table_info["developer_settings"][0] == "InnoDB"
    assert table_info["developer_settings"][1].startswith("utf8mb4")


def test_mysql_endpoint_snapshot_history_60s_and_dashboard(
    mysql_client: TestClient,
    mysql_engine,
) -> None:
    # 1. Rapid ESP32 payloads: snapshot updates each time, history stored once per 60s
    res1 = mysql_client.post(
        "/api/sensor",
        json={
            "device_id": "ritx-node-01",
            "suhu_udara": 28.2,
            "kelembapan_udara": 71.0,
            "kelembapan_tanah": None,
        },
    )
    assert res1.status_code == 201
    assert res1.json()["history_recorded"] is True

    res2 = mysql_client.post(
        "/api/sensor",
        json={
            "device_id": "ritx-node-01",
            "suhu_udara": 29.4,
            "kelembapan_udara": 69.5,
            "kelembapan_tanah": 58.0,
        },
    )
    assert res2.status_code == 201
    assert res2.json()["history_recorded"] is False

    # 2. Simulate 65s later via service to verify second history row is recorded
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=mysql_engine)
    with SessionLocal() as db:
        _, recorded = create_sensor_reading(
            db,
            SensorCreate(
                device_id="ritx-node-01",
                suhu_udara=30.1,
                kelembapan_udara=67.0,
                kelembapan_tanah=59.0,
            ),
            now=datetime.now(timezone.utc) + timedelta(seconds=65),
        )
        assert recorded is True

    # 3. Dashboard polling 3x must not insert extra history rows
    for _ in range(3):
        hist_res = mysql_client.get("/api/sensor/history")
        assert hist_res.status_code == 200
        payload = hist_res.json()
        assert payload["latest"]["suhu_udara"] == 30.1
        assert payload["latest"]["kelembapan_tanah"] == 59.0
        assert len(payload["history"]) == 2

    # 4. Authenticate as single operator and verify dashboard HTML renders cleanly
    with SessionLocal() as db:
        bootstrap_single_user(db, "mysql_operator", "MysqlTestPass123!")

    login_page = mysql_client.get("/login")
    assert login_page.status_code == 200
    csrf_match = re.search(r'name="csrf_token"\s+value="([^"]+)"', login_page.text)
    assert csrf_match is not None
    login_res = mysql_client.post(
        "/login",
        data={
            "username": "mysql_operator",
            "password": "MysqlTestPass123!",
            "csrf_token": csrf_match.group(1),
        },
        follow_redirects=False,
    )
    assert login_res.status_code == 303

    dash = mysql_client.get("/")
    assert dash.status_code == 200
    assert "RiTx Monitoring" in dash.text
    meta_match = re.search(r'<meta name="csrf-token" content="([^"]+)"', dash.text)
    assert meta_match is not None

    # 5. Reset requires authenticated session + CSRF and clears both tables in MySQL
    reset_res = mysql_client.post(
        "/api/sensor/reset",
        headers={"X-CSRF-Token": meta_match.group(1)},
    )
    assert reset_res.status_code == 200
    with SessionLocal() as db:
        assert db.query(SensorLatest).count() == 0
        assert db.query(SensorReading).count() == 0


def test_sqlite_to_mysql_migration_preserves_rows_and_timestamps(
    mysql_engine,
    tmp_path: Path,
) -> None:
    sqlite_file = tmp_path / "legacy_ritx.db"
    with sqlite3.connect(sqlite_file) as conn:
        conn.execute(
            """
            CREATE TABLE sensor_readings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id TEXT NOT NULL,
                suhu_udara REAL NOT NULL,
                kelembapan_udara REAL NOT NULL,
                kelembapan_tanah REAL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.executemany(
            """
            INSERT INTO sensor_readings (device_id, suhu_udara, kelembapan_udara, kelembapan_tanah, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                ("ritx-node-01", 27.5, 74.0, None, "2026-12-06T12:00:00"),
                ("ritx-node-01", 28.8, 70.5, 61.2, "2026-12-06T12:05:00"),
            ],
        )
        conn.commit()

    stats = migrate(sqlite_file, MYSQL_TEST_URL)
    assert stats["source_count"] == 2
    assert stats["inserted"] == 2
    assert stats["target_readings"] == 2
    assert stats["target_latest"] == 1

    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=mysql_engine)
    with SessionLocal() as db:
        rows = db.query(SensorReading).order_by(SensorReading.id.asc()).all()
        assert len(rows) == 2
        assert rows[0].suhu_udara == 27.5
        assert rows[0].kelembapan_tanah is None
        # 12:00:00 Asia/Jakarta (UTC+7) -> 05:00:00 UTC
        assert rows[0].recorded_at == datetime(2026, 12, 6, 5, 0, 0)

        latest = db.query(SensorLatest).filter_by(device_id="ritx-node-01").first()
        assert latest is not None
        assert latest.suhu_udara == 28.8
        assert latest.kelembapan_tanah == 61.2
        assert latest.updated_at == datetime(2026, 12, 6, 5, 5, 0)
