"""Migrate historical sensor_readings from SQLite (ritx.db) to MySQL."""

from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Ensure project root is on sys.path when executed directly
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.config import settings
from app.models.sensor import SensorLatest, SensorReading

JAKARTA_TZ = timezone(timedelta(hours=7))


def parse_legacy_timestamp(raw: str) -> datetime:
    """Parse legacy SQLite created_at (naive Asia/Jakarta or aware ISO) into naive UTC."""
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=JAKARTA_TZ)
    return dt.astimezone(timezone.utc).replace(tzinfo=None)


def migrate(sqlite_path: Path, mysql_url: str) -> dict[str, int]:
    """Copy sensor_readings from SQLite into MySQL and populate sensor_latest."""
    if not sqlite_path.exists():
        raise FileNotFoundError(f"SQLite source not found: {sqlite_path}")

    with sqlite3.connect(sqlite_path) as s_conn:
        s_conn.row_factory = sqlite3.Row
        source_rows = s_conn.execute(
            """
            SELECT id, device_id, suhu_udara, kelembapan_udara, kelembapan_tanah, created_at
            FROM sensor_readings
            ORDER BY id ASC
            """
        ).fetchall()

    source_count = len(source_rows)
    print(f"[AUDIT] SQLite source ({sqlite_path.name}): {source_count} rows")

    engine = create_engine(mysql_url, pool_pre_ping=True)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    migrated_count = 0
    latest_by_device: dict[str, tuple[datetime, dict]] = {}

    with SessionLocal() as db:
        existing_ids = {row[0] for row in db.query(SensorReading.id).all()}

        for row in source_rows:
            recorded_at = parse_legacy_timestamp(row["created_at"])
            device_id = str(row["device_id"]).strip() or settings.DEFAULT_DEVICE_ID

            if row["id"] not in existing_ids:
                db.add(
                    SensorReading(
                        id=row["id"],
                        device_id=device_id,
                        suhu_udara=float(row["suhu_udara"]),
                        kelembapan_udara=float(row["kelembapan_udara"]),
                        kelembapan_tanah=(
                            float(row["kelembapan_tanah"])
                            if row["kelembapan_tanah"] is not None
                            else None
                        ),
                        ph_air=None,
                        recorded_at=recorded_at,
                    )
                )
                migrated_count += 1

            prev = latest_by_device.get(device_id)
            if prev is None or recorded_at >= prev[0]:
                latest_by_device[device_id] = (
                    recorded_at,
                    {
                        "suhu_udara": float(row["suhu_udara"]),
                        "kelembapan_udara": float(row["kelembapan_udara"]),
                        "kelembapan_tanah": (
                            float(row["kelembapan_tanah"])
                            if row["kelembapan_tanah"] is not None
                            else None
                        ),
                    },
                )

        for device_id, (updated_at, vals) in latest_by_device.items():
            existing_latest = (
                db.query(SensorLatest)
                .filter(SensorLatest.device_id == device_id)
                .first()
            )
            if existing_latest is None:
                db.add(
                    SensorLatest(
                        device_id=device_id,
                        suhu_udara=vals["suhu_udara"],
                        kelembapan_udara=vals["kelembapan_udara"],
                        kelembapan_tanah=vals["kelembapan_tanah"],
                        ph_air=None,
                        updated_at=updated_at,
                    )
                )
            elif updated_at > existing_latest.updated_at:
                existing_latest.suhu_udara = vals["suhu_udara"]
                existing_latest.kelembapan_udara = vals["kelembapan_udara"]
                existing_latest.kelembapan_tanah = vals["kelembapan_tanah"]
                existing_latest.updated_at = updated_at

        db.commit()

        target_readings = db.query(SensorReading).count()
        target_latest = db.query(SensorLatest).count()

    engine.dispose()

    print(
        f"[VERIFY] MySQL target: sensor_readings={target_readings} rows "
        f"(inserted={migrated_count}), sensor_latest={target_latest} rows"
    )
    return {
        "source_count": source_count,
        "inserted": migrated_count,
        "target_readings": target_readings,
        "target_latest": target_latest,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Migrate ritx.db to MySQL")
    parser.add_argument(
        "--sqlite-path",
        type=Path,
        default=PROJECT_ROOT / "ritx.db",
        help="Path to SQLite ritx.db",
    )
    args = parser.parse_args()
    migrate(args.sqlite_path, settings.DATABASE_URL)
