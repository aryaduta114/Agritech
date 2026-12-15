# RiTx AgriTech API (FastAPI + MySQL + Alembic)

Prototype akademik sistem monitoring pertanian berbasis IoT **RiTx AgriTech** dengan arsitektur server-rendered (**FastAPI + Jinja2 + Tailwind CSS + Chart.js**), penyimpanan **MySQL (`db_agri`)**, migrasi skema **Alembic**, autentikasi akun tunggal **Pengelola Sistem (`pengelola_sistem`)**, pengaturan tanaman & threshold, laporan monitoring **CSV/PDF**, serta firmware MicroPython **ESP32 DevKit V1**.

---

## Ruang Lingkup Prototype

- **Akun & Role**: Satu akun tunggal dengan role `pengelola_sistem` (login/logout berbasis cookie `HttpOnly` + CSRF + rate limit; tanpa registrasi publik dan tanpa multi-role RBAC).
- **Parameter Monitoring (4 Parameter)**:
  1. Suhu udara (`°C`) — DHT11 (`GPIO 4`)
  2. Kelembapan udara (`%`) — DHT11 (`GPIO 4`)
  3. Kelembapan tanah (`%`) — Capacitive Soil Moisture v1.2 (`GPIO 34`)
  4. Deteksi hujan — FC-37 *(menunggu integrasi hardware fisik)*
- **Kontrol Pompa Fisik**: Panel kontrol UI tersedia dalam status `Belum Terintegrasi` (tombol dinonaktifkan hingga integrasi hardware dan command channel siap).
- **Lahan Tunggal**: Tidak ada modul CRUD Manajemen Lahan multi-record, approval workflow, maupun panel Informasi Lahan pada dashboard.
- **Arsitektur Multi-Page (7 Menu Sidebar)**: `Dashboard` (`/`), `Monitoring` (`/monitoring`), `Kontrol Pompa` (`/pump`), `Pengaturan Tanaman & Threshold` (`/settings/thresholds`), `Riwayat Aktivitas` (`/activities`), `Laporan` (`/reports`), dan `Tentang Sistem` (`/about`), disertai **Notification Center** pada ikon lonceng topbar.
- **Developer Mode (Default OFF)**: Aktivasi 7 ketukan pada versi aplikasi di `/about` dengan dialog konfirmasi; menampilkan 7 modul diagnostik (`/developer/*`) dan tombol **Nonaktifkan Mode Developer** di footer sidebar (satu-satunya kontrol nonaktif, disertai konfirmasi). Simulator terisolasi 100% di memori dan log meredaksi seluruh secret/credential.

---

## Struktur Proyek

```text
agritech-api/
├── .env.example
├── .gitignore
├── AGENTS.md                           # Spesifikasi produk & panduan coding agent (v4.0)
├── README.md
├── alembic.ini
├── requirements.txt
├── alembic/
│   ├── env.py
│   └── versions/                       # Migrasi skema MySQL (sensor, users, plant_settings, activity_logs, notifications, developer_settings)
├── firmware/
│   ├── main.py                         # Firmware MicroPython ESP32 (interval 5 detik)
│   └── secrets.example.py              # Template kredensial Wi-Fi & SERVER_URL
├── scripts/
│   ├── bootstrap_user.py               # CLI idempoten membuat 1 akun Pengelola Sistem
│   └── migrate_sqlite_to_mysql.py      # Utilitas migrasi data legacy SQLite -> MySQL
├── templates/
│   ├── base.html                       # Base layout bersama (sidebar, topbar, bell notifikasi, theme toggle, footer disable Dev Mode)
│   ├── login.html                      # Halaman login Pengelola Sistem
│   ├── index.html                      # Dashboard ringkasan monitoring real-time
│   ├── monitoring.html                 # Halaman Monitoring Sensor Real-Time detail
│   ├── pump.html                       # Halaman Kontrol Pompa (status Belum Terintegrasi)
│   ├── thresholds.html                 # Halaman Pengaturan Tanaman & Threshold
│   ├── activities.html                 # Halaman Riwayat Aktivitas sistem & operator
│   ├── reports.html                    # Halaman Laporan Monitoring & Ekspor CSV/PDF
│   ├── about.html                      # Halaman Tentang Sistem & aktivasi 7 ketukan Developer Mode
│   └── developer_*.html                # 7 halaman diagnostik & simulator terisolasi Developer Mode
├── app/
│   ├── main.py                         # Entrypoint FastAPI, lifespan, & router
│   ├── core/
│   │   ├── config.py                   # Konfigurasi environment (.env)
│   │   └── security.py                 # scrypt hashing, HMAC session, CSRF, rate limiter
│   ├── database/
│   │   └── session.py                  # Engine SQLAlchemy, SessionLocal, get_db
│   ├── models/
│   │   ├── sensor.py                   # SensorLatest & SensorReading
│   │   ├── user.py                     # User (pengelola_sistem)
│   │   ├── plant_setting.py            # PlantSetting (singleton konfigurasi aktif)
│   │   ├── activity_log.py             # ActivityLog (kejadian aktual sistem/operator)
│   │   ├── notification.py             # Notification (alert terdeduplikasi + status baca)
│   │   └── developer_setting.py        # DeveloperSetting (singleton status Dev Mode, kalibrasi, setting aman)
│   ├── schemas/
│   │   ├── sensor.py                   # Validasi payload sensor & UTC formatting
│   │   ├── plant_setting.py            # Validasi threshold & evaluasi status
│   │   ├── activity_notification.py    # Skema API riwayat aktivitas & notifikasi
│   │   ├── developer.py                # Skema diagnostik, kalibrasi, simulator, log, & advanced settings
│   │   └── report.py                   # Skema ringkasan & baris laporan monitoring
│   ├── services/
│   │   ├── auth_service.py             # Autentikasi, session/CSRF guard, bootstrap
│   │   ├── sensor_service.py           # Snapshot, throttle history 60s, filter DEFAULT_DEVICE_ID
│   │   ├── plant_setting_service.py    # Simpan/baca threshold & evaluasi status monitoring
│   │   ├── activity_service.py         # Pencatatan & query filter aktivitas sistem
│   │   ├── notification_service.py     # Sinkronisasi alert terdeduplikasi & mark-as-read
│   │   ├── developer_service.py        # Diagnostik, kalibrasi, simulator terisolasi, Emergency OFF
│   │   ├── developer_log_service.py    # Buffer System Logs dengan redaksi secret otomatis
│   │   └── report_service.py           # Query periode WIB->UTC, ekspor CSV (BOM) & PDF
│   └── routes/
│       ├── auth.py                     # /login, /logout, /api/auth/me
│       ├── dashboard.py                # /, /monitoring, /pump, /activities, /about, /health
│       ├── activity_notifications.py   # /api/activities, /api/notifications, mark-read
│       ├── developer.py                # /developer/* & /api/developer/* (terproteksi Dev Mode aktif)
│       ├── settings.py                 # /settings/thresholds, /api/settings/thresholds, /api/monitoring/status
│       ├── reports.py                  # /reports, /api/reports/monitoring, export.csv, export.pdf
│       └── sensor.py                   # POST /api/sensor, GET /api/sensor/latest, /history, POST /reset
└── tests/
    ├── conftest.py
    ├── test_api.py
    ├── test_auth_and_security.py
    ├── test_firmware_soil.py
    ├── test_mysql_integration.py
    ├── test_phase3_multipage.py
    ├── test_phase4_developer_mode.py
    └── test_thresholds_and_reports.py
```

---

## Instalasi & Menjalankan Aplikasi

### 1. Aktifkan Virtual Environment & Install Dependencies

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Konfigurasi `.env` & Database MySQL (`db_agri`)

Salin `.env.example` menjadi `.env`, sesuaikan `DATABASE_URL` menuju database MySQL `db_agri`, lalu isi `SESSION_SECRET_KEY` minimal 32 karakter acak:

```powershell
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
```

Jalankan migrasi skema Alembic:

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
```

### 3. Bootstrap Akun Tunggal Pengelola Sistem

```powershell
.\.venv\Scripts\python.exe scripts/bootstrap_user.py --username pengelola
```

### 4. Jalankan Server FastAPI

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Akses melalui browser di `http://127.0.0.1:8000/` (akan diarahkan ke `/login`).

> **Catatan Jaringan Prototype:** `POST /api/sensor` menerima telemetri langsung dari ESP32 tanpa session browser. Jalankan server hanya pada jaringan lokal tepercaya dan jangan mengekspos ke internet publik.

---

## Endpoint Utama

| Method | Endpoint | Akses | Deskripsi |
| :--- | :--- | :--- | :--- |
| `GET` | `/login`, `POST /login` | Publik (CSRF + Rate Limit) | Halaman & proses login Pengelola Sistem |
| `POST` | `/logout` | Session + CSRF | Mengakhiri sesi login |
| `GET` | `/` | Session | Dashboard ringkasan monitoring real-time |
| `GET` | `/monitoring` | Session | Halaman Monitoring Sensor Real-Time detail |
| `GET` | `/pump` | Session | Halaman Kontrol Pompa (status Belum Terintegrasi) |
| `GET` | `/activities` | Session | Halaman Riwayat Aktivitas sistem & operator |
| `GET` | `/about` | Session | Halaman Tentang Sistem & aktivasi 7 ketukan Developer Mode |
| `GET` | `/developer/*` (7 halaman) | Session + Dev Mode ON | Modul Device/Sensor Diagnostics, Calibration, Hardware, Simulator, Logs, Advanced Settings |
| `GET` / `POST` | `/api/developer/mode` | Session (+ CSRF pada `POST`) | Baca / aktifkan / nonaktifkan Developer Mode |
| `GET` / `POST` / `PUT` | `/api/developer/*` | Session + Dev Mode ON (+ CSRF) | API diagnostik, kalibrasi, Emergency OFF, simulator terisolasi, logs teredaksi, & settings aman |
| `GET` | `/health` | Publik | Health check server |
| `GET` | `/api/activities` | Session | Daftar aktivitas aktual (filter kategori & tanggal WIB) |
| `GET` | `/api/notifications` | Session | Daftar notifikasi terdeduplikasi & unread count |
| `POST` | `/api/notifications/{id}/read` | Session + CSRF | Tandai satu notifikasi telah dibaca |
| `POST` | `/api/notifications/read-all` | Session + CSRF | Tandai seluruh notifikasi telah dibaca |
| `GET` | `/settings/thresholds` | Session | Halaman Pengaturan Tanaman & Threshold |
| `GET` / `PUT` | `/api/settings/thresholds` | Session (+ CSRF pada `PUT`) | Baca / simpan profil tanaman & threshold |
| `GET` | `/api/monitoring/status` | Session | Evaluasi status 3 parameter terhadap threshold |
| `GET` | `/reports` | Session | Halaman Laporan Monitoring |
| `GET` | `/api/reports/monitoring` | Session | Data ringkasan & histori laporan (filter tanggal WIB) |
| `GET` | `/api/reports/monitoring/export.csv` | Session | Unduh laporan CSV (UTF-8 BOM) |
| `GET` | `/api/reports/monitoring/export.pdf` | Session | Unduh laporan PDF |
| `POST` | `/api/sensor` | LAN ESP32 | Terima payload telemetri sensor (HTTP `201`) |
| `GET` | `/api/sensor/latest` | Read-only | Snapshot terbaru `DEFAULT_DEVICE_ID` |
| `GET` | `/api/sensor/history` | Read-only | Snapshot + 20 histori terakhir `DEFAULT_DEVICE_ID` |
| `POST` | `/api/sensor/reset` | Session + CSRF | Hapus data sensor (maintenance/testing) |

---

## Pengujian Otomatis

Jalankan seluruh unit dan integration test (terisolasi pada SQLite sementara dan MySQL `ritx_agritech_test`, tanpa menyentuh `db_agri`):

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
