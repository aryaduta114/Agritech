# Laporan Audit Proyek — RiTx AgriTech API

| Atribut | Detail |
|---|---|
| **Proyek** | RiTx AgriTech API (`c:\laragon\www\agritech-api`) |
| **Tanggal Audit** | 14 Desember 2026 |
| **Acuan Spesifikasi** | [AGENTS.md](file:///c:/laragon/www/agritech-api/AGENTS.md) (Versi 3.1 — Combined PRD + Agent Instructions) |
| **Status Pengujian** | `18 passed, 0 failed` (`pytest -v`, 3.09 detik) |
| **Database Aktif** | MySQL (`mysql+pymysql`) — terverifikasi dengan tabel `alembic_version`, `sensor_latest`, `sensor_readings` |

---

## 1. Ringkasan Eksekutif

Proyek **RiTx AgriTech API** berada pada **fase fondasi telemetri IoT dan migrasi MySQL** yang solid. Arsitektur backend FastAPI telah dipisahkan secara bersih ke dalam layer `core`, `database`, `models`, `schemas`, `services`, dan `routes`. Pola pemisahan snapshot real-time (`sensor_latest`) dan histori append-only dengan throttling 60 detik (`sensor_readings`) sudah berjalan dan teruji baik di SQLite maupun MySQL.

Namun, jika dibandingkan dengan target **MVP pada `AGENTS.md` v3.1**, implementasi saat ini **baru mencakup sekitar 25–30% dari keseluruhan ruang lingkup MVP**. Modul autentikasi & RBAC dua role, manajemen lahan & verifikasi, manajemen perangkat, integrasi cuaca Open-Meteo, tampilan 7 parameter (termasuk pH air dan cuaca), sistem analisis/alert, simulasi otomatisasi, serta pelaporan CSV/PDF belum diimplementasikan. Selain itu, terdapat beberapa temuan keamanan dan ketidaksesuaian konfigurasi/dokumentasi yang perlu ditangani sebelum pengembangan fitur lanjutan.

---

## 2. Inventarisasi & Status Komponen

| Komponen | File Utama | Status | Keterangan |
|---|---|---|---|
| **Entrypoint & Middleware** | [app/main.py](file:///c:/laragon/www/agritech-api/app/main.py) | Aktif | Lifespan `init_db()`, CORS wildcard, router dashboard & sensor |
| **Konfigurasi** | [app/core/config.py](file:///c:/laragon/www/agritech-api/app/core/config.py) | Aktif | `pydantic-settings` membaca `.env`, default fallback SQLite |
| **Koneksi Database** | [app/database/session.py](file:///c:/laragon/www/agritech-api/app/database/session.py) | Aktif | SQLAlchemy engine dengan `pool_pre_ping` & `pool_recycle` untuk MySQL |
| **Model ORM** | [app/models/sensor.py](file:///c:/laragon/www/agritech-api/app/models/sensor.py) | Aktif | `SensorLatest` & `SensorReading` (`InnoDB`, `utf8mb4_unicode_ci`) |
| **Skema Validasi** | [app/schemas/sensor.py](file:///c:/laragon/www/agritech-api/app/schemas/sensor.py) | Aktif | Validasi angka finite, tolak boolean/`NaN`/`Infinity`, format UTC ISO |
| **Business Logic** | [app/services/sensor_service.py](file:///c:/laragon/www/agritech-api/app/services/sensor_service.py) | Aktif | Upsert snapshot, throttling history 60 detik, query latest/history, reset |
| **API Routes** | [app/routes/sensor.py](file:///c:/laragon/www/agritech-api/app/routes/sensor.py), [app/routes/dashboard.py](file:///c:/laragon/www/agritech-api/app/routes/dashboard.py) | Aktif | `/`, `/health`, `/api/sensor`, `/api/sensor/latest`, `/api/sensor/history`, `/api/sensor/reset` |
| **Migrasi Skema** | [alembic/env.py](file:///c:/laragon/www/agritech-api/alembic/env.py), [38f0ae468ea5](file:///c:/laragon/www/agritech-api/alembic/versions/38f0ae468ea5_create_sensor_latest_and_sensor_readings.py) | Aktif | Migrasi awal `sensor_latest` & `sensor_readings` |
| **Migrasi Data** | [scripts/migrate_sqlite_to_mysql.py](file:///c:/laragon/www/agritech-api/scripts/migrate_sqlite_to_mysql.py) | Siap Pakai | Konversi naive `Asia/Jakarta` ke UTC, verifikasi row count |
| **Frontend Dashboard** | [templates/index.html](file:///c:/laragon/www/agritech-api/templates/index.html) | Aktif | Jinja2 + Tailwind CDN + Chart.js, dark/light mode, polling 1 detik |
| **Firmware ESP32** | [firmware/main.py](file:///c:/laragon/www/agritech-api/firmware/main.py) | Aktif | MicroPython DHT11 (GPIO4) + Soil ADC1 (GPIO34), `secrets.py` terpisah |
| **Automated Tests** | [tests/](file:///c:/laragon/www/agritech-api/tests) | Lulus | 18 test (`test_api.py`, `test_firmware_soil.py`, `test_mysql_integration.py`) |

---

## 3. Kekuatan Teknis yang Sudah Baik

1. **Pemisahan Layer yang Bersih**: Kode di `app/` terstruktur rapi (`routes` -> `services` -> `models`/`schemas`), tidak menumpuk logika di `app/main.py`.
2. **Pemisahan Snapshot vs History Berbasis Server**: `create_sensor_reading()` memperbarui `sensor_latest` pada setiap payload valid, namun hanya menambah baris `sensor_readings` maksimal 1 kali per `HISTORY_INTERVAL_SECONDS` (60 detik) per `device_id` menggunakan waktu server UTC.
3. **Validasi Tipe Numerik Ketat**: `_validate_finite_float()` di [app/schemas/sensor.py](file:///c:/laragon/www/agritech-api/app/schemas/sensor.py#L10-L24) secara eksplisit menolak `bool`, string non-numerik, `NaN`, dan `Infinity`, sekaligus mendukung `kelembapan_tanah` dan `ph_air` bernilai `null`.
4. **Kesiapan MySQL & Alembic**: Model ORM dan skrip migrasi Alembic telah mengonfigurasi `InnoDB` dan `utf8mb4_unicode_ci` beserta index `(device_id, recorded_at)`. Hasil inspeksi database aktif menunjukkan MySQL sudah berjalan dengan `alembic_version` (1 row), `sensor_latest` (1 row), dan `sensor_readings` (64 rows).
5. **Praktik Baik pada Firmware & Secrets**: [firmware/main.py](file:///c:/laragon/www/agritech-api/firmware/main.py) memiliki timeout HTTP (`timeout=3`), penutupan socket (`res.close()`), caching nilai terakhir saat DHT11 timeout, dan memisahkan kredensial ke `firmware/secrets.py` yang sudah masuk [.gitignore](file:///c:/laragon/www/agritech-api/.gitignore).

---

## 4. Temuan Audit (Bug, Keamanan, & Kualitas Kode)

### 4.1 Risiko Tinggi (High)

1. **CORS Wildcard dengan `allow_credentials=True`**
   - **Lokasi**: [app/main.py](file:///c:/laragon/www/agritech-api/app/main.py#L26-L32)
   - **Detail**: `allow_origins=["*"]` digabungkan dengan `allow_credentials=True`, `allow_methods=["*"]`, `allow_headers=["*"]`. Kombinasi ini tidak aman untuk produksi dan akan bermasalah ketika mekanisme cookie/session atau autentikasi diterapkan.
   - **Rekomendasi**: Batasi `allow_origins` melalui konfigurasi `.env` (misalnya `http://127.0.0.1:8000`, `http://localhost:8000`) sebelum fitur login ditambahkan.

2. **Endpoint Sensitif Belum Dilindungi Autentikasi & Otorisasi**
   - **Lokasi**: [app/routes/sensor.py](file:///c:/laragon/www/agritech-api/app/routes/sensor.py#L22-L61), [templates/index.html](file:///c:/laragon/www/agritech-api/templates/index.html#L50-L56)
   - **Detail**: `POST /api/sensor/reset` dapat dipanggil secara anonim dan langsung mengosongkan seluruh tabel `sensor_latest` serta `sensor_readings` tanpa otorisasi Admin maupun konfirmasi pada tombol UI. Endpoint `POST /api/sensor` juga belum memiliki token/autentikasi perangkat.
   - **Rekomendasi**: Terapkan autentikasi RBAC untuk `/api/sensor/reset` (khusus `admin_installer`), tambahkan konfirmasi modal/dialog di UI, dan siapkan mekanisme identifikasi/token perangkat untuk `POST /api/sensor`.

### 4.2 Risiko Menengah (Medium)

3. **Query `latest` dan `history` Tidak Difilter Berdasarkan `device_id`**
   - **Lokasi**: [app/services/sensor_service.py](file:///c:/laragon/www/agritech-api/app/services/sensor_service.py#L106-L149)
   - **Detail**: `get_latest_sensor_snapshot()` dan `get_sensor_history()` mengambil baris terbaru secara global tanpa filter `device_id`. Jika terdapat lebih dari satu perangkat (seperti `ritx-node-01` dan `ritx-node-02` yang bahkan diuji di `test_api.py`), data antar perangkat akan tercampur pada snapshot dan grafik.
   - **Rekomendasi**: Tambahkan parameter opsional `device_id` (default ke `settings.DEFAULT_DEVICE_ID` atau lahan aktif pengguna) pada service dan endpoint.

4. **Ketidaksesuaian Interval Firmware & Dashboard terhadap `AGENTS.md`**
   - **Lokasi**: [firmware/main.py](file:///c:/laragon/www/agritech-api/firmware/main.py#L101), [templates/index.html](file:///c:/laragon/www/agritech-api/templates/index.html#L417)
   - **Detail**:
     - Firmware mengirim data setiap **2 detik** (`time.sleep(2)`), sedangkan `AGENTS.md` Bagian 9.2 mencatat interval baseline ESP32 **5 detik**.
     - Dashboard melakukan polling setiap **1 detik** (`LATEST_POLL_MS = 1000`), sedangkan `AGENTS.md` Bagian 9.2 menetapkan refresh dashboard **3 detik**.
     - Status `ONLINE`/`OFFLINE` pada `updateConnectionStatus()` di [templates/index.html](file:///c:/laragon/www/agritech-api/templates/index.html#L382-L383) membandingkan `Date.now()` (jam lokal browser) dengan `latest.created_at` (UTC server) menggunakan batas `<= 10` detik. Jika jam perangkat pengguna melenceng >10 detik, status akan selalu terbaca `OFFLINE`.

5. **Dokumentasi `README.md` Sudah Usang**
   - **Lokasi**: [README.md](file:///c:/laragon/www/agritech-api/README.md#L1-L93)
   - **Detail**: Masih menyebut `(FastAPI + SQLite)` dan belum mencantumkan endpoint `GET /api/sensor/latest`, field `ph_air`, Alembic, skrip migrasi MySQL, maupun penyesuaian port `8000` vs `5000`.

### 4.3 Risiko Rendah (Low)

6. **`Base.metadata.create_all()` Masih Dipanggil di Startup `lifespan`**
   - **Lokasi**: [app/main.py](file:///c:/laragon/www/agritech-api/app/main.py#L15), [app/database/session.py](file:///c:/laragon/www/agritech-api/app/database/session.py#L33-L37)
   - **Detail**: Meskipun Alembic sudah digunakan, `init_db()` tetap memanggil `create_all()` setiap aplikasi menyala. Sesuai `AGENTS.md` Bagian 10.1, pengelolaan skema MySQL sebaiknya melalui Alembic agar perubahan kolom/constraint tidak terlewat.

7. **Belum Ada Validasi Batas Masuk Akal Nilai Sensor**
   - **Lokasi**: [app/schemas/sensor.py](file:///c:/laragon/www/agritech-api/app/schemas/sensor.py#L53-L63)
   - **Detail**: Schema menerima nilai numerik finite berapapun (misalnya `suhu_udara: 9999` atau `kelembapan_udara: -50`).

8. **Test Integrasi MySQL Tidak Memiliki Guard Koneksi**
   - **Lokasi**: [tests/test_mysql_integration.py](file:///c:/laragon/www/agritech-api/tests/test_mysql_integration.py#L19-L32)
   - **Detail**: Jika `pytest` dijalankan pada mesin tanpa MySQL Laragon aktif atau tanpa database `ritx_agritech_test`, seluruh test integrasi akan gagal alih-alih di-skip secara terkendali (atau dipisahkan via marker pytest).

---

## 5. Gap Analysis terhadap Target MVP (`AGENTS.md` v3.1)

| Area MVP (`AGENTS.md`) | Kondisi Saat Ini | Status |
|---|---|---|
| **Migrasi FastAPI + MySQL (`InnoDB`, `utf8mb4`)** | Berjalan di MySQL dengan Alembic & data terverifikasi | **Selesai (Baseline)** |
| **Snapshot + History 60s per Device** | Berjalan dan teruji; perlu filter `device_id` di query read | **Sebagian Besar Selesai** |
| **7 Parameter Monitoring (4 Lokal + 3 Cuaca)** | Baru 3 parameter tampil di UI; `ph_air` ada di DB/API tapi belum di UI; 3 parameter Open-Meteo belum ada | **Belum Selesai** |
| **Integrasi Open-Meteo (Cache 900s, Fresh/Stale/Unavailable)** | Belum ada service, config env cuaca, maupun endpoint `/api/weather/current` | **Belum Dimulai** |
| **Autentikasi & RBAC (`admin_installer` & `land_manager`)** | Belum ada tabel `users`, hashing password, login/logout, maupun proteksi route | **Belum Dimulai** |
| **Land Management & Change Requests** | Belum ada tabel `lands`, `land_change_requests`, workflow `pending`/`approved`/`rejected` | **Belum Dimulai** |
| **Device Management & Assignment** | Belum ada tabel `devices`, `device_assignments`, dan aturan bind/unbind Admin | **Belum Dimulai** |
| **Analisis Rule-Based, Alerts, & Deduplikasi** | Belum ada tabel `alert_rules`, `alerts`, serta evaluasi threshold | **Belum Dimulai** |
| **Simulasi Otomatisasi (`SIMULATION` ON/OFF)** | Belum ada logika evaluasi pompa simulasi (hanya tombol simulator data sensor) | **Belum Dimulai** |
| **Reporting Periode & Ekspor CSV/PDF** | Belum ada endpoint maupun UI ekspor laporan | **Belum Dimulai** |
| **Audit Trail (`audit_logs`)** | Belum ada tabel maupun pencatatan aksi sensitif | **Belum Dimulai** |

---

## 6. Hasil Verifikasi Pengujian & Database

Pemeriksaan langsung pada environment lokal menunjukkan hasil berikut:

- **Automated & Integration Tests (`.\.venv\Scripts\python.exe -m pytest -v`)**:
  - `tests/test_api.py`: **12/12 PASSED** (endpoint dashboard, health, validasi payload, default `device_id`, throttling 60s, limit 20 history, reset).
  - `tests/test_firmware_soil.py`: **3/3 PASSED** (inisialisasi ADC GPIO34 dengan mock MicroPython, kalibrasi `raw_to_soil_percent`, kompatibilitas payload `ph_air: null`).
  - `tests/test_mysql_integration.py`: **3/3 PASSED** (verifikasi `InnoDB` & `utf8mb4`, throttling 60s di MySQL, migrasi SQLite -> MySQL dengan konversi `Asia/Jakarta` ke UTC).
  - **Total**: **18 passed** dalam 3.09 detik (1 deprecation warning terkait `httpx` pada `Starlette TestClient`).
- **Pemeriksaan Database Aktual**:
  - **MySQL** (dari `DATABASE_URL` di `.env`): tabel `alembic_version` (1 row), `sensor_latest` (1 row), `sensor_readings` (64 rows).
  - **SQLite** (`ritx.db`): tabel `sensor_readings` (0 rows); backup tersimpan di `backups/ritx.db.bak`.
- **Catatan Pengujian Fisik**: Pengujian pada perangkat ESP32 fisik tidak dilakukan dalam audit ini (`test_firmware_soil.py` menggunakan mock modul MicroPython).

---

## 7. Rekomendasi Prioritas Tindak Lanjut

1. **Perbaikan Cepat (Quick Wins)**:
   - Tambahkan filter `device_id` pada `get_latest_sensor_snapshot()` dan `get_sensor_history()`.
   - Tambahkan dialog konfirmasi pada tombol `Reset Data` di `templates/index.html` dan selaraskan interval polling (`3000 ms`) serta interval firmware (`5 detik`) sesuai keputusan pemilik proyek.
   - Perketat konfigurasi CORS melalui `.env` dan perbarui `README.md` agar mencerminkan arsitektur MySQL + Alembic saat ini.
2. **Tahap Pengembangan MVP Berikutnya (Sesuai Urutan Dependensi `AGENTS.md`)**:
   - **Tahap 1 — Auth, RBAC & Audit Trail**: Skema `users` (`admin_installer`, `land_manager`), hashing password, proteksi endpoint (termasuk `/api/sensor/reset`), dan `audit_logs`.
   - **Tahap 2 — Land & Device Management**: Tabel `lands`, `land_change_requests`, `devices`, `device_assignments`, serta alur approval/rejection Admin.
   - **Tahap 3 — Open-Meteo & Dashboard 7 Parameter**: Service weather dengan cache 900 detik, kartu `ph_air` (`not_installed`/`not_calibrated`), dan 3 kartu cuaca Open-Meteo (`fresh`/`stale`/`unavailable`).
   - **Tahap 4 — Analisis, Alerts, Simulasi Otomatisasi, & Reporting**: `alert_rules`, `alerts` dengan deduplikasi, simulasi pompa `ON`/`OFF` berlabel `SIMULATION`, serta ekspor CSV/PDF berbasis role.
