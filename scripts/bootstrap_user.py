"""One-time idempotent CLI bootstrap for the single Pengelola Sistem account."""

from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.database import SessionLocal
from app.services.auth_service import bootstrap_single_user


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Bootstrap one Pengelola Sistem account (interactive password)."
    )
    parser.add_argument(
        "--username",
        required=True,
        help="Explicit username for Pengelola Sistem (3-64 chars, no whitespace).",
    )
    args = parser.parse_args()

    password = getpass.getpass("Masukkan password Pengelola Sistem (min 8 karakter): ")
    confirm = getpass.getpass("Konfirmasi password: ")
    if password != confirm:
        print("Error: Konfirmasi password tidak cocok.", file=sys.stderr)
        return 1

    with SessionLocal() as db:
        try:
            user, created = bootstrap_single_user(db, args.username, password)
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

    if created:
        print(f"Berhasil membuat akun Pengelola Sistem: {user.username} (role={user.role}).")
    else:
        print(
            f"Akun Pengelola Sistem '{user.username}' sudah ada; tidak ada perubahan dilakukan."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
