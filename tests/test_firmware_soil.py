import importlib.util
import sys
from collections.abc import Generator
from pathlib import Path
from types import ModuleType
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.database import Base, get_db
from app.main import app


def _load_firmware_module():
    """Import firmware/main.py with mocked MicroPython modules."""
    mock_adc_instance = MagicMock()
    mock_adc_instance.read.return_value = 2100

    mock_adc_cls = MagicMock(return_value=mock_adc_instance)
    mock_adc_cls.ATTN_11DB = 3

    mock_pin_cls = MagicMock()
    mock_machine = ModuleType("machine")
    mock_machine.ADC = mock_adc_cls
    mock_machine.Pin = mock_pin_cls

    mock_dht = ModuleType("dht")
    mock_dht.DHT11 = MagicMock()

    mock_secrets = ModuleType("secrets")
    mock_secrets.WIFI_SSID = "test-ssid"
    mock_secrets.WIFI_PASS = "test-pass"
    mock_secrets.SERVER_URL = "http://192.168.1.100:8000/api/sensor"

    mock_modules = {
        "network": MagicMock(),
        "urequests": MagicMock(),
        "ujson": MagicMock(),
        "machine": mock_machine,
        "dht": mock_dht,
        "secrets": mock_secrets,
    }

    saved = {name: sys.modules.get(name) for name in mock_modules}
    sys.modules.update(mock_modules)
    try:
        fw_path = Path(__file__).resolve().parent.parent / "firmware" / "main.py"
        spec = importlib.util.spec_from_file_location("firmware_main_test", fw_path)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module, mock_adc_cls, mock_pin_cls, mock_adc_instance
    finally:
        for name, original in saved.items():
            if original is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = original


@pytest.fixture()
def client(tmp_path: Path) -> Generator[TestClient, None, None]:
    db_file = tmp_path / "test_fw_soil.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    engine.dispose()


def test_firmware_adc_init_and_calibration() -> None:
    fw, mock_adc_cls, mock_pin_cls, mock_adc_instance = _load_firmware_module()

    mock_pin_cls.assert_any_call(34)
    mock_adc_cls.assert_called_once()
    mock_adc_instance.atten.assert_called_once_with(mock_adc_cls.ATTN_11DB)

    assert fw.raw_to_soil_percent(2615) == 0.0
    assert fw.raw_to_soil_percent(1600) == 100.0
    assert fw.raw_to_soil_percent(4095) == 0.0
    assert fw.raw_to_soil_percent(3000) == 0.0
    assert fw.raw_to_soil_percent(1000) == 100.0
    assert fw.raw_to_soil_percent(0) == 100.0
    assert fw.raw_to_soil_percent(2100) == 50.7

    mock_adc_instance.read.return_value = 2100
    assert fw.read_soil_moisture(mock_adc_instance) == 50.7


def test_firmware_stability_parameters() -> None:
    fw_text = (
        Path(__file__).resolve().parent.parent / "firmware" / "main.py"
    ).read_text(encoding="utf-8")
    assert "time.sleep(2)" in fw_text
    assert "timeout=3" in fw_text
    assert "res.close()" in fw_text
    assert "last_suhu" in fw_text
    assert "last_kelembapan" in fw_text


def test_backend_accepts_firmware_soil_and_null_ph_payload(client: TestClient) -> None:
    fw, _, _, _ = _load_firmware_module()
    soil_pct = fw.raw_to_soil_percent(2100)

    payload_1 = {
        "device_id": fw.DEVICE_ID,
        "suhu_udara": 29,
        "kelembapan_udara": 70,
        "kelembapan_tanah": soil_pct,
        "ph_air": None,
    }
    res1 = client.post("/api/sensor", json=payload_1)
    assert res1.status_code == 201
    body1 = res1.json()
    assert body1["history_recorded"] is True
    assert body1["data"]["suhu_udara"] == 29.0
    assert body1["data"]["kelembapan_udara"] == 70.0
    assert body1["data"]["kelembapan_tanah"] == 50.7
    assert body1["data"]["ph_air"] is None

    # Second payload within 60s updates snapshot only
    payload_2 = {
        "device_id": fw.DEVICE_ID,
        "suhu_udara": 30,
        "kelembapan_udara": 68,
        "kelembapan_tanah": fw.raw_to_soil_percent(1600),
        "ph_air": None,
    }
    res2 = client.post("/api/sensor", json=payload_2)
    assert res2.status_code == 201
    assert res2.json()["history_recorded"] is False

    hist = client.get("/api/sensor/history").json()
    assert hist["latest"]["kelembapan_tanah"] == 100.0
    assert hist["latest"]["ph_air"] is None
    assert len(hist["history"]) == 1
