import math
import threading
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.developer_setting import DEVELOPER_SINGLETON_KEY, DeveloperSetting
from app.models.sensor import SensorLatest, SensorReading
from app.schemas.developer import (
    AdvancedSettingsOut,
    AdvancedSettingsUpdateIn,
    DeveloperModeStatusOut,
    DeviceDiagnosticsOut,
    EmergencyOffOut,
    HardwareTestingOut,
    SensorDiagnosticItemOut,
    SensorDiagnosticsOut,
    SimulatorPointOut,
    SimulatorStateOut,
    SimulatorStepIn,
    SoilCalibrationOut,
    SoilCalibrationUpdateIn,
)
from app.schemas.sensor import format_utc_iso
from app.services.activity_service import record_activity
from app.services.developer_log_service import record_system_log
from app.services.plant_setting_service import (
    JAKARTA_TZ,
    format_wib_datetime,
    get_plant_setting,
)

FIRMWARE_DEFAULT_DRY_VAL = 2615
FIRMWARE_DEFAULT_WET_VAL = 1600
FIRMWARE_INTERVAL_SECONDS = 5
FIRMWARE_HTTP_TIMEOUT_SECONDS = 3

_SIMULATOR_LOCK = threading.Lock()
_SIMULATOR_STATE: dict[str, object] = {
    "running": False,
    "step_count": 0,
    "pump_simulated_on": False,
    "pump_rule_reason": "Simulator belum dijalankan (mode siaga OFF).",
    "current": None,
    "history": [],
}
_EMERGENCY_OFF_STATE: dict[str, object] = {
    "count": 0,
    "last_wib": None,
}


def _now_utc_naive(now: datetime | None = None) -> datetime:
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is not None:
        return current.astimezone(timezone.utc).replace(tzinfo=None)
    return current


def _get_existing_developer_row(db: Session) -> DeveloperSetting | None:
    return (
        db.query(DeveloperSetting)
        .filter(DeveloperSetting.singleton_key == DEVELOPER_SINGLETON_KEY)
        .first()
    )


def get_developer_setting_defaults(db: Session) -> DeveloperSetting:
    """Return stored DeveloperSetting row or safe in-memory default (never writes on read)."""
    row = _get_existing_developer_row(db)
    if row is not None:
        return row
    now = _now_utc_naive()
    return DeveloperSetting(
        singleton_key=DEVELOPER_SINGLETON_KEY,
        developer_mode_enabled=False,
        soil_dry_val=FIRMWARE_DEFAULT_DRY_VAL,
        soil_wet_val=FIRMWARE_DEFAULT_WET_VAL,
        stale_threshold_seconds=10,
        dashboard_poll_ms=3000,
        log_retention_limit=200,
        created_at=now,
        updated_at=now,
    )


def is_developer_mode_enabled(db: Session) -> bool:
    """Return True only when Developer Mode is explicitly enabled in database."""
    row = _get_existing_developer_row(db)
    return bool(row.developer_mode_enabled) if row is not None else False


def get_developer_mode_status(db: Session) -> DeveloperModeStatusOut:
    """Return persisted Developer Mode status without mutating state."""
    row = _get_existing_developer_row(db)
    if row is None:
        return DeveloperModeStatusOut(enabled=False, updated_at_wib=None)
    return DeveloperModeStatusOut(
        enabled=bool(row.developer_mode_enabled),
        updated_at_wib=format_wib_datetime(row.updated_at),
    )


def _get_or_create_developer_row(db: Session, now: datetime | None = None) -> DeveloperSetting:
    row = _get_existing_developer_row(db)
    if row is not None:
        return row
    server_now = _now_utc_naive(now)
    row = DeveloperSetting(
        singleton_key=DEVELOPER_SINGLETON_KEY,
        developer_mode_enabled=False,
        soil_dry_val=FIRMWARE_DEFAULT_DRY_VAL,
        soil_wet_val=FIRMWARE_DEFAULT_WET_VAL,
        stale_threshold_seconds=10,
        dashboard_poll_ms=3000,
        log_retention_limit=200,
        created_at=server_now,
        updated_at=server_now,
    )
    db.add(row)
    db.flush()
    return row


def set_developer_mode(
    db: Session,
    *,
    enabled: bool,
    actor: str,
    now: datetime | None = None,
) -> DeveloperModeStatusOut:
    """Persist Developer Mode state, record audit log, and clean up simulator when disabled."""
    server_now = _now_utc_naive(now)
    row = _get_or_create_developer_row(db, now=server_now)
    row.developer_mode_enabled = bool(enabled)
    row.updated_at = server_now
    db.commit()
    db.refresh(row)

    if not enabled:
        reset_simulator()
        record_activity(
            db,
            category="system",
            action="developer_mode_disabled",
            description="Developer Mode dinonaktifkan dan simulator terisolasi dibersihkan.",
            source=actor,
            now=server_now,
        )
        record_system_log("developer", "INFO", "Developer Mode dinonaktifkan oleh operator.", source=actor)
    else:
        record_activity(
            db,
            category="system",
            action="developer_mode_enabled",
            description="Developer Mode diaktifkan melalui verifikasi Tentang Sistem.",
            source=actor,
            now=server_now,
        )
        record_system_log("developer", "INFO", "Developer Mode diaktifkan oleh operator.", source=actor)

    return DeveloperModeStatusOut(
        enabled=bool(row.developer_mode_enabled),
        updated_at_wib=format_wib_datetime(row.updated_at),
    )


def get_device_diagnostics(db: Session, now: datetime | None = None) -> DeviceDiagnosticsOut:
    """Return safe technical diagnostics for DEFAULT_DEVICE_ID."""
    dev_cfg = get_developer_setting_defaults(db)
    target_device = settings.DEFAULT_DEVICE_ID
    latest = (
        db.query(SensorLatest)
        .filter(SensorLatest.device_id == target_device)
        .first()
    )
    total_rows = (
        db.query(SensorReading)
        .filter(SensorReading.device_id == target_device)
        .count()
    )

    server_now = _now_utc_naive(now)
    last_utc = format_utc_iso(latest.updated_at) if latest is not None else None
    last_wib = format_wib_datetime(latest.updated_at) if latest is not None else None
    elapsed: int | None = None
    is_online = False
    if latest is not None:
        elapsed = max(0, int((server_now - latest.updated_at).total_seconds()))
        is_online = elapsed <= dev_cfg.stale_threshold_seconds

    connection_status = (
        "ONLINE" if is_online else ("OFFLINE (Stale)" if latest is not None else "Menunggu Data")
    )

    return DeviceDiagnosticsOut(
        device_id=target_device,
        connection_status=connection_status,
        is_online=is_online,
        last_telemetry_utc=last_utc,
        last_telemetry_wib=last_wib,
        seconds_since_last_telemetry=elapsed,
        stale_threshold_seconds=dev_cfg.stale_threshold_seconds,
        total_history_rows=total_rows,
        firmware_interval_seconds=FIRMWARE_INTERVAL_SECONDS,
        firmware_http_timeout_seconds=FIRMWARE_HTTP_TIMEOUT_SECONDS,
        history_interval_seconds=settings.HISTORY_INTERVAL_SECONDS,
        dashboard_poll_ms=dev_cfg.dashboard_poll_ms,
        ingest_endpoint="/api/sensor",
        transport_mode="HTTP POST JSON (LAN Tepercaya)",
        command_channel_status="Belum Terintegrasi (Kontrol pompa downlink belum tersedia)",
        note="Informasi Wi-Fi SSID dan credential perangkat tidak ditampilkan demi keamanan.",
    )


def _classify_numeric_sensor(
    *,
    key: str,
    name: str,
    hardware: str,
    gpio: str,
    value: float | None,
    unit: str,
    min_plausible: float,
    max_plausible: float,
    latest: SensorLatest | None,
    is_stale: bool,
    last_wib: str | None,
) -> SensorDiagnosticItemOut:
    if latest is None or value is None:
        return SensorDiagnosticItemOut(
            key=key,
            name=name,
            hardware=hardware,
            gpio=gpio,
            status="unavailable",
            status_label="Unavailable",
            value_display="--",
            unit=unit,
            last_updated_wib=last_wib,
            note="Belum ada nilai pembacaan dari perangkat.",
        )

    if not math.isfinite(value) or value < min_plausible or value > max_plausible:
        return SensorDiagnosticItemOut(
            key=key,
            name=name,
            hardware=hardware,
            gpio=gpio,
            status="invalid",
            status_label="Invalid",
            value_display=f"{value:.1f} {unit}",
            unit=unit,
            last_updated_wib=last_wib,
            note=f"Nilai di luar rentang teknis ({min_plausible} s/d {max_plausible} {unit}).",
        )

    if is_stale:
        return SensorDiagnosticItemOut(
            key=key,
            name=name,
            hardware=hardware,
            gpio=gpio,
            status="stale",
            status_label="Stale",
            value_display=f"{value:.1f} {unit}",
            unit=unit,
            last_updated_wib=last_wib,
            note="Data terakhir melewati batas waktu pembaruan (perangkat offline).",
        )

    return SensorDiagnosticItemOut(
        key=key,
        name=name,
        hardware=hardware,
        gpio=gpio,
        status="valid",
        status_label="Valid",
        value_display=f"{value:.1f} {unit}",
        unit=unit,
        last_updated_wib=last_wib,
        note="Pembacaan sensor aktif dan berada dalam rentang teknis wajar.",
    )


def get_sensor_diagnostics(db: Session, now: datetime | None = None) -> SensorDiagnosticsOut:
    """Return status and latest telemetry diagnostics for all 4 monitoring sensors."""
    dev_cfg = get_developer_setting_defaults(db)
    target_device = settings.DEFAULT_DEVICE_ID
    latest = (
        db.query(SensorLatest)
        .filter(SensorLatest.device_id == target_device)
        .first()
    )
    server_now = _now_utc_naive(now)
    is_stale = True
    last_wib: str | None = None
    if latest is not None:
        last_wib = format_wib_datetime(latest.updated_at)
        elapsed = (server_now - latest.updated_at).total_seconds()
        is_stale = elapsed > dev_cfg.stale_threshold_seconds

    sensors = [
        _classify_numeric_sensor(
            key="suhu_udara",
            name="Suhu Udara",
            hardware="DHT11",
            gpio="GPIO 4",
            value=latest.suhu_udara if latest else None,
            unit="°C",
            min_plausible=-20.0,
            max_plausible=80.0,
            latest=latest,
            is_stale=is_stale,
            last_wib=last_wib,
        ),
        _classify_numeric_sensor(
            key="kelembapan_udara",
            name="Kelembapan Udara",
            hardware="DHT11",
            gpio="GPIO 4",
            value=latest.kelembapan_udara if latest else None,
            unit="%",
            min_plausible=0.0,
            max_plausible=100.0,
            latest=latest,
            is_stale=is_stale,
            last_wib=last_wib,
        ),
        _classify_numeric_sensor(
            key="kelembapan_tanah",
            name="Kelembapan Tanah",
            hardware="Capacitive Soil Moisture v1.2",
            gpio="GPIO 34 (ADC1)",
            value=latest.kelembapan_tanah if latest else None,
            unit="%",
            min_plausible=0.0,
            max_plausible=100.0,
            latest=latest,
            is_stale=is_stale,
            last_wib=last_wib,
        ),
        SensorDiagnosticItemOut(
            key="deteksi_hujan",
            name="Deteksi Hujan",
            hardware="Rain Sensor Module FC-37",
            gpio="GPIO 27 (Terencana)",
            status="unintegrated",
            status_label="Belum Terintegrasi",
            value_display="Menunggu Integrasi Sensor",
            unit="Boolean",
            last_updated_wib=None,
            note="Modul FC-37 belum terhubung secara fisik; field telemetry hujan belum aktif.",
        ),
    ]

    return SensorDiagnosticsOut(
        device_id=target_device,
        stale_threshold_seconds=dev_cfg.stale_threshold_seconds,
        sensors=sensors,
    )


def get_soil_calibration(db: Session) -> SoilCalibrationOut:
    """Return stored soil moisture DRY_VAL and WET_VAL calibration settings."""
    row = get_developer_setting_defaults(db)
    return SoilCalibrationOut(
        dry_val=row.soil_dry_val,
        wet_val=row.soil_wet_val,
        firmware_default_dry_val=FIRMWARE_DEFAULT_DRY_VAL,
        firmware_default_wet_val=FIRMWARE_DEFAULT_WET_VAL,
        requires_firmware_upload=True,
        physical_test_verified=False,
        firmware_note=(
            "Perubahan DRY_VAL dan WET_VAL tersimpan di database backend sebagai referensi "
            "kalibrasi. Nilai pada firmware/main.py tidak diubah secara otomatis dan memerlukan "
            "pembaruan manual serta upload ulang ke ESP32 fisik diikuti uji pembacaan basah/kering."
        ),
        updated_at_wib=format_wib_datetime(row.updated_at) if row.id else None,
    )


def update_soil_calibration(
    db: Session,
    payload: SoilCalibrationUpdateIn,
    *,
    actor: str,
    now: datetime | None = None,
) -> SoilCalibrationOut:
    """Validate and store DRY_VAL / WET_VAL without silently modifying firmware/main.py."""
    server_now = _now_utc_naive(now)
    row = _get_or_create_developer_row(db, now=server_now)
    row.soil_dry_val = payload.dry_val
    row.soil_wet_val = payload.wet_val
    row.updated_at = server_now
    db.commit()
    db.refresh(row)

    record_activity(
        db,
        category="device",
        action="soil_calibration_updated",
        description=f"Parameter kalibrasi tanah diperbarui (DRY_VAL={payload.dry_val}, WET_VAL={payload.wet_val}).",
        source=actor,
        now=server_now,
    )
    record_system_log(
        "developer",
        "INFO",
        f"Kalibrasi soil moisture disimpan: DRY_VAL={payload.dry_val}, WET_VAL={payload.wet_val}.",
        source=actor,
    )
    return get_soil_calibration(db)


def get_hardware_testing_status() -> HardwareTestingOut:
    """Return current hardware testing readiness and safety guards."""
    return HardwareTestingOut(
        pump_status="Belum Terintegrasi",
        pump_integrated=False,
        fc37_status="Menunggu Integrasi Hardware",
        fc37_integrated=False,
        command_channel_ready=False,
        gpio_direct_drive_forbidden=True,
        planned_pump_gpio=26,
        planned_fc37_gpio=27,
        emergency_off_count=int(_EMERGENCY_OFF_STATE["count"]),
        last_emergency_off_wib=_EMERGENCY_OFF_STATE["last_wib"],  # type: ignore[arg-type]
        safety_warnings=[
            "Dilarang menghubungkan pompa mini DC langsung ke pin GPIO atau regulator 3,3V ESP32.",
            "Wajib menggunakan driver MOSFET/transistor yang sesuai arus pompa, flyback diode, dan common ground.",
            "Jalur command channel backend -> ESP32 belum tersedia sehingga uji pompa fisik dinonaktifkan.",
        ],
    )


def trigger_hardware_emergency_off(
    db: Session,
    *,
    actor: str,
    now: datetime | None = None,
) -> EmergencyOffOut:
    """Execute software-safe Emergency OFF (forces simulator pump OFF; never toggles unintegrated GPIO)."""
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    server_now = current.astimezone(timezone.utc).replace(tzinfo=None)
    recorded_wib = current.astimezone(JAKARTA_TZ).strftime("%d-%m-%Y %H:%M:%S WIB")

    with _SIMULATOR_LOCK:
        _SIMULATOR_STATE["pump_simulated_on"] = False
        _SIMULATOR_STATE["running"] = False
        _SIMULATOR_STATE["pump_rule_reason"] = "Emergency OFF ditekan — kondisi fail-safe OFF aktif."
        _EMERGENCY_OFF_STATE["count"] = int(_EMERGENCY_OFF_STATE["count"]) + 1
        _EMERGENCY_OFF_STATE["last_wib"] = recorded_wib

    record_activity(
        db,
        category="pump",
        action="hardware_emergency_off",
        description="Emergency OFF diaktifkan dari Developer Mode (status fail-safe OFF).",
        source=actor,
        now=server_now,
    )
    record_system_log(
        "developer",
        "WARNING",
        "Emergency OFF ditekan; simulator diset OFF (pompa fisik tetap belum terintegrasi).",
        source=actor,
        now=current,
    )
    return EmergencyOffOut(
        status="ok",
        message="Emergency OFF aktif. Simulator dipaksa OFF; pompa fisik tetap belum terintegrasi sehingga tidak ada sinyal GPIO yang dikirim.",
        physical_pump_activated=False,
        recorded_at_wib=recorded_wib,
    )


def _evaluate_simulated_thresholds(db: Session, payload: SimulatorStepIn) -> dict[str, str]:
    setting = get_plant_setting(db)
    if not setting.configured:
        return {
            "suhu_udara": "Belum dikonfigurasi",
            "kelembapan_udara": "Belum dikonfigurasi",
            "kelembapan_tanah": "Belum dikonfigurasi",
        }

    def eval_val(val: float, low: float | None, high: float | None) -> str:
        if low is None or high is None:
            return "Belum dikonfigurasi"
        if val < low:
            return "Di bawah batas"
        if val > high:
            return "Di atas batas"
        return "Normal"

    return {
        "suhu_udara": eval_val(payload.suhu_udara, setting.suhu_min, setting.suhu_max),
        "kelembapan_udara": eval_val(
            payload.kelembapan_udara,
            setting.kelembapan_udara_min,
            setting.kelembapan_udara_max,
        ),
        "kelembapan_tanah": eval_val(
            payload.kelembapan_tanah,
            setting.kelembapan_tanah_min,
            setting.kelembapan_tanah_max,
        ),
    }


def _evaluate_auto_pump_rule(
    *,
    soil_moisture: float,
    rain_detected: bool,
    previous_on: bool,
) -> tuple[bool, str]:
    if rain_detected:
        return False, "Hujan terdeteksi (simulasi FC-37): aturan AUTO memaksa pompa OFF."
    if soil_moisture < 30.0:
        return True, "Tidak hujan & kelembapan tanah < 30%: aturan AUTO menyalakan pompa (simulasi)."
    if soil_moisture >= 60.0:
        return False, "Kelembapan tanah >= 60%: aturan AUTO mematikan pompa (simulasi)."
    state_txt = "ON" if previous_on else "OFF"
    return (
        previous_on,
        f"Kelembapan tanah 30%–59.9% (hysteresis): mempertahankan status simulasi {state_txt}.",
    )


def get_simulator_state(db: Session) -> SimulatorStateOut:
    """Return isolated in-memory simulator state without reading/mutating physical sensor tables."""
    with _SIMULATOR_LOCK:
        current = _SIMULATOR_STATE["current"]
        history = list(_SIMULATOR_STATE["history"])  # type: ignore[arg-type]
        running = bool(_SIMULATOR_STATE["running"])
        step_count = int(_SIMULATOR_STATE["step_count"])
        reason = str(_SIMULATOR_STATE["pump_rule_reason"])

    if isinstance(current, SimulatorPointOut):
        statuses = _evaluate_simulated_thresholds(
            db,
            SimulatorStepIn(
                suhu_udara=current.suhu_udara,
                kelembapan_udara=current.kelembapan_udara,
                kelembapan_tanah=current.kelembapan_tanah,
                rain_detected=current.rain_detected,
            ),
        )
    else:
        statuses = {
            "suhu_udara": "Simulator Idle",
            "kelembapan_udara": "Simulator Idle",
            "kelembapan_tanah": "Simulator Idle",
        }

    return SimulatorStateOut(
        is_isolated=True,
        touches_physical_tables=False,
        running=running,
        step_count=step_count,
        current=current if isinstance(current, SimulatorPointOut) else None,
        pump_rule_reason=reason,
        threshold_statuses=statuses,
        history=history,
    )


def step_simulator(
    db: Session,
    payload: SimulatorStepIn,
    *,
    actor: str,
    now: datetime | None = None,
) -> SimulatorStateOut:
    """Advance isolated in-memory simulator one step without writing to physical sensor tables."""
    current_dt = now or datetime.now(timezone.utc)
    if current_dt.tzinfo is None:
        current_dt = current_dt.replace(tzinfo=timezone.utc)
    ts_wib = current_dt.astimezone(JAKARTA_TZ).strftime("%H:%M:%S WIB")

    with _SIMULATOR_LOCK:
        prev_on = bool(_SIMULATOR_STATE["pump_simulated_on"])
        next_on, reason = _evaluate_auto_pump_rule(
            soil_moisture=payload.kelembapan_tanah,
            rain_detected=payload.rain_detected,
            previous_on=prev_on,
        )
        next_step = int(_SIMULATOR_STATE["step_count"]) + 1
        point = SimulatorPointOut(
            step=next_step,
            timestamp_wib=ts_wib,
            suhu_udara=round(payload.suhu_udara, 1),
            kelembapan_udara=round(payload.kelembapan_udara, 1),
            kelembapan_tanah=round(payload.kelembapan_tanah, 1),
            rain_detected=bool(payload.rain_detected),
            pump_simulated_on=next_on,
        )
        history: list[SimulatorPointOut] = list(_SIMULATOR_STATE["history"])  # type: ignore[arg-type]
        history.append(point)
        if len(history) > 30:
            history = history[-30:]

        _SIMULATOR_STATE["running"] = True
        _SIMULATOR_STATE["step_count"] = next_step
        _SIMULATOR_STATE["pump_simulated_on"] = next_on
        _SIMULATOR_STATE["pump_rule_reason"] = reason
        _SIMULATOR_STATE["current"] = point
        _SIMULATOR_STATE["history"] = history

    record_system_log(
        "developer",
        "INFO",
        f"[SIMULATOR TERISOLASI] Step #{next_step}: suhu={point.suhu_udara}C, udara={point.kelembapan_udara}%, tanah={point.kelembapan_tanah}%, hujan={point.rain_detected}.",
        source=actor,
        now=current_dt,
    )
    return get_simulator_state(db)


def stop_simulator(db: Session, *, actor: str) -> SimulatorStateOut:
    """Pause in-memory simulator while preserving current isolated preview buffer."""
    with _SIMULATOR_LOCK:
        _SIMULATOR_STATE["running"] = False
    record_system_log("developer", "INFO", "[SIMULATOR TERISOLASI] Simulator dihentikan.", source=actor)
    return get_simulator_state(db)


def reset_simulator(db: Session | None = None, *, actor: str = "system") -> SimulatorStateOut | None:
    """Clear isolated in-memory simulator buffer without touching physical tables."""
    with _SIMULATOR_LOCK:
        _SIMULATOR_STATE["running"] = False
        _SIMULATOR_STATE["step_count"] = 0
        _SIMULATOR_STATE["pump_simulated_on"] = False
        _SIMULATOR_STATE["pump_rule_reason"] = "Simulator direset (buffer simulasi kosong)."
        _SIMULATOR_STATE["current"] = None
        _SIMULATOR_STATE["history"] = []
    record_system_log("developer", "INFO", "[SIMULATOR TERISOLASI] Buffer simulator direset.", source=actor)
    if db is not None:
        return get_simulator_state(db)
    return None


def get_advanced_settings(db: Session) -> AdvancedSettingsOut:
    """Return safe diagnostic configuration (without secrets or DB credentials)."""
    row = get_developer_setting_defaults(db)
    return AdvancedSettingsOut(
        stale_threshold_seconds=row.stale_threshold_seconds,
        dashboard_poll_ms=row.dashboard_poll_ms,
        log_retention_limit=row.log_retention_limit,
        updated_at_wib=format_wib_datetime(row.updated_at) if row.id else None,
    )


def update_advanced_settings(
    db: Session,
    payload: AdvancedSettingsUpdateIn,
    *,
    actor: str,
    now: datetime | None = None,
) -> AdvancedSettingsOut:
    """Validate and store safe diagnostic settings with activity logging."""
    server_now = _now_utc_naive(now)
    row = _get_or_create_developer_row(db, now=server_now)
    row.stale_threshold_seconds = payload.stale_threshold_seconds
    row.dashboard_poll_ms = payload.dashboard_poll_ms
    row.log_retention_limit = payload.log_retention_limit
    row.updated_at = server_now
    db.commit()
    db.refresh(row)

    record_activity(
        db,
        category="system",
        action="advanced_settings_updated",
        description=(
            f"Advanced Settings diperbarui (stale={payload.stale_threshold_seconds}s, "
            f"poll={payload.dashboard_poll_ms}ms, log_limit={payload.log_retention_limit})."
        ),
        source=actor,
        now=server_now,
    )
    record_system_log(
        "developer",
        "INFO",
        f"Advanced Settings diperbarui oleh {actor}.",
        source=actor,
    )
    return get_advanced_settings(db)
