# RiTx AgriTech API (FastAPI + SQLite)

Backend sistem monitoring IoT **RiTx** yang dimigrasikan dari Flask ke **FastAPI** dengan pemisahan tanggung jawab (`core`, `database`, `models`, `schemas`, `services`, `routes`), penyimpanan **SQLite**, dashboard monitoring *real-time* (Chart.js + Tailwind CSS), serta mempertahankan firmware MicroPython **ESP32 + DHT11**.

---

## Struktur Proyek

```text
agritech-api/
├── .env.example
├── .gitignore
├── README.md
├── requirements.txt
├── firmware/
│   └── main.py                 # Firmware MicroPython ESP32 + DHT11 (tetap dijalankan di ESP32)
├── templates/
│   └── index.html              # Web Dashboard RiTx Monitoring
├── app/
│   ├── __init__.py
│   ├── main.py                 # Entrypoint FastAPI, lifespan init_db, CORS, & router
│   ├── core/
│   │   ├── __init__.py
│   │   └── config.py           # Konfigurasi aplikasi berbasis environment (.env)
│   ├── database/
│   │   ├── __init__.py
│   │   └── session.py          # Engine SQLAlchemy, SessionLocal, get_db, init_db
│   ├── models/
│   │   ├── __init__.py
│   │   └── sensor.py           # Model ORM tabel sensor_readings
│   ├── schemas/
│   │   ├── __init__.py
│   │   └── sensor.py           # Skema Pydantic request & response + validasi
│   ├── services/
│   │   ├── __init__.py
│   │   └── sensor_service.py   # Logika bisnis penyimpanan, riwayat, & reset data sensor
│   └── routes/
│       ├── __init__.py
│       ├── dashboard.py        # GET / (Dashboard HTML) & GET /health
│       └── sensor.py           # POST /api/sensor, GET /api/sensor/history, POST /api/sensor/reset
└── tests/
    ├── __init__.py
    └── test_api.py             # Pengujian otomatis endpoint & validasi
```

---

## Instalasi & Menjalankan Aplikasi

### 1. Aktifkan Virtual Environment & Install Dependencies
Di Windows (PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Konfigurasi Environment (Opsional)
Salin `.env.example` menjadi `.env` jika ingin menyesuaikan konfigurasi:

```powershell
Copy-Item .env.example .env
```

### 3. Jalankan Server FastAPI
Jalankan dengan `uvicorn`:

```powershell
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

> **Catatan Kompatibilitas ESP32:**
> Firmware `firmware/main.py` bawaan mengarah ke port `5000` (`http://<IP_SERVER>:5000/api/sensor`).
> Anda dapat menjalankan FastAPI langsung di port `5000` (`uvicorn app.main:app --host 0.0.0.0 --port 5000`) **atau** menyesuaikan `SERVER_URL` di `firmware/main.py` ke port `8000` sesuai IP laptop/server Anda.

Akses aplikasi melalui browser:
- **Dashboard Monitoring:** `http://127.0.0.1:8000/`
- **Dokumentasi Interaktif (Swagger UI):** `http://127.0.0.1:8000/docs`
- **Health Check:** `http://127.0.0.1:8000/health`

---

## Endpoint API

| Method | Endpoint | Deskripsi |
| :--- | :--- | :--- |
| `GET` | `/` | Menampilkan web dashboard RiTx Monitoring |
| `GET` | `/health` | Cek status kesehatan server API |
| `POST` | `/api/sensor` | Menerima data JSON sensor dari ESP32 atau simulator (HTTP `201`) |
| `GET` | `/api/sensor/history` | Mengambil pembacaan terbaru (`latest`) dan maksimal 20 riwayat terakhir (`history`) |
| `POST` | `/api/sensor/reset` | Menghapus seluruh data pembacaan sensor dari SQLite |

### Contoh Payload `POST /api/sensor`

```json
{
  "device_id": "ritx-node-01",
  "suhu_udara": 29.5,
  "kelembapan_udara": 70.0,
  "kelembapan_tanah": null
}
```

---

## Pengujian Otomatis

Jalankan seluruh unit/integration test dengan `pytest`:

```powershell
pytest -v
```
