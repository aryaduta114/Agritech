from app.services.activity_service import list_activities, record_activity
from app.services.auth_service import (
    authenticate_user,
    bootstrap_single_user,
    get_authenticated_session,
    require_authenticated_api,
    require_authenticated_csrf_api,
)
from app.services.developer_log_service import (
    install_developer_log_handler,
    list_system_logs,
    record_system_log,
    redact_sensitive_text,
)
from app.services.developer_service import (
    get_advanced_settings,
    get_developer_mode_status,
    get_device_diagnostics,
    get_hardware_testing_status,
    get_sensor_diagnostics,
    get_simulator_state,
    get_soil_calibration,
    is_developer_mode_enabled,
    reset_simulator,
    set_developer_mode,
    step_simulator,
    stop_simulator,
    trigger_hardware_emergency_off,
    update_advanced_settings,
    update_soil_calibration,
)
from app.services.notification_service import (
    list_notifications,
    mark_all_notifications_read,
    mark_notification_read,
    sync_sensor_notifications,
)
from app.services.plant_setting_service import (
    evaluate_monitoring_status,
    get_plant_setting,
    upsert_plant_setting,
)
from app.services.report_service import (
    generate_monitoring_csv,
    generate_monitoring_pdf,
    get_monitoring_report,
)
from app.services.sensor_service import (
    create_sensor_reading,
    get_latest_sensor_snapshot,
    get_sensor_history,
    reset_sensor_readings,
)

__all__ = [
    "authenticate_user",
    "bootstrap_single_user",
    "create_sensor_reading",
    "evaluate_monitoring_status",
    "generate_monitoring_csv",
    "generate_monitoring_pdf",
    "get_authenticated_session",
    "get_latest_sensor_snapshot",
    "get_monitoring_report",
    "get_plant_setting",
    "get_sensor_history",
    "list_activities",
    "list_notifications",
    "mark_all_notifications_read",
    "mark_notification_read",
    "record_activity",
    "require_authenticated_api",
    "require_authenticated_csrf_api",
    "reset_sensor_readings",
    "sync_sensor_notifications",
    "upsert_plant_setting",
]
