# RiTx AgriTech — Project Guide

| Informasi | Detail |
|---|---|
| Produk | RiTx AgriTech |
| Dokumen | Product Requirements dan Instruksi Coding Agent (single-file) |
| Versi | 4.0 — Single-Operator Prototype + Physical Rain/Pump Scope |
| Tanggal | 15 Desember 2026 |
| Status | Baseline kebutuhan terbaru; perubahan implementasi tetap harus diaudit terhadap source aktual |
| Platform pengembangan | Windows + Laragon |

> Dokumen tunggal ini menjadi acuan produk dan instruksi coding agent. Gunakan keputusan terbaru pada dokumen ini; jangan mengikuti ketentuan lama yang bertentangan. Agent tetap wajib memeriksa source code, database, firmware, dan working tree aktual sebelum mengubah apa pun. Keputusan yang ditandai **Terbuka** tidak boleh diasumsikan.

---

# BAGIAN I — SPESIFIKASI PRODUK

## 1. Ringkasan Produk

RiTx AgriTech adalah prototype akademik sistem monitoring pertanian berbasis IoT. Sistem membaca kondisi lingkungan melalui ESP32, menyimpan data sensor ke MySQL, menampilkan dashboard web, menyediakan aturan pengendalian pompa, dan menghasilkan laporan monitoring.

Target prototype sengaja dibatasi agar dapat didemonstrasikan dengan satu lahan, satu node ESP32, dan satu akun Pengelola Sistem. RiTx bukan platform SaaS multi-pelanggan atau sistem manajemen operasional pertanian.

### 1.1 Tujuan utama

1. Menampilkan empat parameter dari perangkat lokal: suhu udara, kelembapan udara, kelembapan tanah, dan deteksi hujan.
2. Mempertahankan dashboard real-time yang sudah terhubung ke data aktual.
3. Mengendalikan pompa mini DC melalui ESP32 dengan mode AUTO dan MANUAL setelah rangkaian hardware siap.
4. Menerapkan aturan AUTO yang mempertimbangkan kelembapan tanah dan deteksi hujan.
5. Menyediakan satu akun Pengelola Sistem dengan login.
6. Menyediakan pengaturan profil tanaman dan threshold yang dapat disesuaikan.
7. Menyediakan alert dalam aplikasi untuk kejadian penting.
8. Menyediakan Developer Mode opsional untuk diagnosis dan pengujian teknis.
9. Menyediakan laporan monitoring dalam format CSV dan PDF.

### 1.2 Prinsip produk

- Fokus pada prototype yang dapat diuji dan didemonstrasikan; hindari fitur enterprise yang tidak diperlukan.
- Data fisik harus dibedakan dari data simulator.
- Jangan membuat nilai sensor palsu seolah-olah merupakan hasil perangkat fisik.
- Nilai yang belum tersedia harus ditampilkan sebagai `--`, `Belum terintegrasi`, `Unavailable`, atau status lain yang sesuai; jangan menggantinya dengan nol.
- Satu profil lahan dikonfigurasi langsung oleh Pengelola Sistem. Tidak ada workflow pendaftaran, approval, atau pengelolaan banyak lahan.
- Otomatisasi pompa ditujukan untuk hardware prototype. Jangan mengklaim pompa aktif sebelum ESP32 mengonfirmasi status output/perintah sesuai rancangan komunikasi.
- Analisis kondisi adalah rule-based decision support, bukan diagnosis agronomi profesional.

## 2. Arsitektur dan Teknologi

Stack yang dipertahankan:

| Lapisan | Teknologi |
|---|---|
| Backend/API | FastAPI |
| Template frontend | Jinja2 |
| UI | HTML, Tailwind CSS sesuai implementasi aktif, JavaScript |
| Grafik | Chart.js |
| Database | MySQL 8.x melalui Laragon |
| ORM | SQLAlchemy |
| Schema migration | Alembic |
| Firmware | MicroPython pada ESP32 DevKit V1 |
| Testing | pytest; browser/manual test untuk UI dan hardware |

Ketentuan arsitektur:

- Pertahankan aplikasi server-rendered Jinja2. Jangan migrasi ke React, Vue, Next.js, atau Vite tanpa keputusan eksplisit pemilik.
- Pertahankan pemisahan route, schema, service, model, dan database sesuai struktur aktual.
- Jangan menumpuk business logic di `app/main.py` atau di template.
- Firmware ESP32 tetap terpisah dari proses FastAPI dan dijalankan pada MicroPython.
- MySQL adalah database aktif/target; perubahan skema dilakukan menggunakan Alembic setelah pemeriksaan backup dan status migration.
- `.env`, Wi-Fi credentials, dan secret lokal tidak boleh masuk repository.

## 3. Batasan Scope Prototype

### 3.1 Termasuk dalam scope

1. Satu akun Pengelola Sistem dengan login/logout.
2. Satu profil lahan dengan informasi dasar.
3. Satu ESP32 DevKit V1 dan satu node sensor.
4. Empat parameter monitoring sesuai Bagian 6.
5. Dashboard responsif dengan desain Dark Technology + Modern Clean + Enterprise Minimalis.
6. Monitoring real-time dan penyimpanan history sensor.
7. Kontrol pompa fisik AUTO/MANUAL setelah integrasi hardware dan command channel siap.
8. Profil tanaman dan pengaturan threshold.
9. Alert in-app yang terbatas pada kejadian penting.
10. Developer Mode default nonaktif.
11. Laporan monitoring dan ekspor CSV/PDF.
12. Pengujian software menggunakan mock/simulator yang terisolasi dari data fisik.

### 3.2 Di luar scope

- Multi-role atau RBAC multi-pengguna.
- Public registration, invitation, atau pengelolaan akun banyak pengguna.
- CRUD multi-lahan, pendaftaran lahan, verifikasi/approval lahan, dan workflow perubahan lokasi.
- Device fleet management atau pemasangan banyak ESP32.
- Device token unik per ESP32. Prototype menggunakan satu node dan satu identitas perangkat yang dikonfigurasi.
- Parameter pH air, tekanan udara, curah hujan dalam mm, dan kecepatan angin sebagai parameter monitoring.
- Sensor pH, barometer, rain gauge, atau anemometer.
- Machine learning, prediksi panen, diagnosis agronomi tingkat lanjut.
- Aplikasi mobile native, cloud deployment, atau integrasi notifikasi eksternal (WhatsApp/Telegram/email).
- Fitur marketplace, transaksi, persediaan, pekerja, dan operasional kebun.

## 4. Akun dan Autentikasi

### 4.1 Role tunggal

RiTx hanya memiliki satu role: **Pengelola Sistem** (`pengelola_sistem`). Role ini dapat mengakses dashboard, monitoring, kontrol pompa, pengaturan, laporan, dan Developer Mode.

Tidak ada role Admin/Installer dan Pengelola Lahan yang terpisah. Tidak ada matriks akses multi-role.

### 4.2 Akun tunggal

- Aplikasi menyediakan login dan logout.
- Hanya satu akun Pengelola Sistem yang dibutuhkan untuk prototype.
- Tidak ada public sign-up, halaman registrasi, user management, atau pembuatan akun mandiri.
- Provisioning akun awal harus dilakukan secara aman melalui mekanisme bootstrap satu kali (misalnya CLI command yang meminta credential secara aman). Jangan hardcode username/password atau menyimpan password plaintext.
- Password wajib di-hash dengan algoritma password hashing yang sesuai.
- Lindungi session cookie, login, dan endpoint sensitif. Terapkan rate limit login yang wajar.
- Terapkan proteksi CSRF pada operasi berbasis cookie/session yang mengubah state, sesuai pola framework yang digunakan.
- Endpoint penerimaan sensor dari ESP32 tidak menggunakan browser session karena firmware mengirim data langsung. Untuk prototype, endpoint ini hanya boleh digunakan pada jaringan lokal tepercaya dan server tidak boleh diekspos ke internet publik. Tidak perlu membuat device token unik per node.
- Endpoint reset data, pengaturan, perubahan threshold, dan perintah pompa harus memerlukan sesi Pengelola Sistem.

## 5. Profil Lahan Tunggal

Sistem hanya menyimpan satu profil lahan, bukan modul Manajemen Lahan multi-record.

Informasi yang dapat dikonfigurasi:

- Nama lahan.
- Alamat lahan.
- Koordinat GPS (latitude dan longitude).
- Luas lahan.
- Jenis tanaman.
- Foto lahan.

Ketentuan:

- Data ditampilkan pada panel Informasi Lahan di dashboard dan halaman pengaturan.
- Pengelola Sistem dapat mengubah profil tersebut secara langsung.
- Tidak ada status `pending`, `approved`, atau `rejected`.
- Tidak ada workflow pengajuan perubahan, verifikasi ulang, atau persetujuan Admin.
- Jangan membangun tabel/route CRUD multi-lahan jika satu record konfigurasi sudah cukup.
- Jika lokasi belum diisi, tampilkan status belum dikonfigurasi; jangan menggunakan koordinat Depok sebagai lokasi lahan aktual tanpa konfirmasi.

## 6. Parameter Monitoring dan Perangkat

Dashboard memiliki empat parameter utama berikut:

| Parameter | Perangkat/sumber | Bentuk data |
|---|---|---|
| Suhu udara | DHT11 melalui ESP32 | Numerik, °C |
| Kelembapan udara | DHT11 melalui ESP32 | Numerik, % |
| Kelembapan tanah | Capacitive Soil Moisture Sensor v1.2 melalui ESP32 | Numerik terkalibrasi, % |
| Deteksi hujan | Rain Sensor Module FC-37 melalui ESP32 | Boolean/status: hujan terdeteksi atau tidak |

### 6.1 Parameter yang tidak digunakan

Jangan menambahkan kembali parameter berikut sebagai bagian monitoring MVP:

- pH air.
- Tekanan udara.
- Curah hujan dalam mm.
- Kecepatan angin.

Jika source lama masih mempunyai field `ph_air`, perlakukan sebagai legacy/nullable untuk kompatibilitas sementara. Jangan tampilkan sebagai parameter aktif dan jangan menghapus kolom database secara langsung. Penghapusan legacy field hanya boleh dilakukan melalui audit dan migration plan terpisah.

### 6.2 Sensor hujan FC-37

- FC-37 digunakan untuk mendeteksi kondisi basah/hujan secara biner, bukan mengukur curah hujan dalam mm.
- Untuk kebutuhan awal, output digital (`DO`) dapat digunakan setelah level tegangan dan polaritas output diverifikasi.
- Jangan mengasumsikan `HIGH` atau `LOW` selalu berarti hujan; uji modul aktual dan atur trimpot/sensitivity sesuai kebutuhan.
- Jika menggunakan output analog (`AO`), periksa tegangan terhadap batas ADC ESP32 terlebih dahulu.
- Saat sensor belum terpasang atau belum mengirim status, tampilkan `Menunggu Integrasi Sensor`/`Unavailable`, bukan `Tidak Hujan`.

### 6.3 Mapping pin ESP32

Mapping berikut adalah rancangan awal dan harus diverifikasi terhadap board serta wiring aktual sebelum digunakan:

| Komponen | GPIO rencana | Catatan |
|---|---:|---|
| DHT11 data | GPIO 4 | Pertahankan pin firmware yang sudah ada jika cocok |
| Soil Moisture analog | GPIO 34 | ADC input-only; sesuai untuk pembacaan analog |
| FC-37 digital output | GPIO 27 | Verifikasi logika dan tegangan output |
| Pump driver control | GPIO 26 | Hanya sinyal ke driver, bukan langsung ke motor |

- Jangan menganggap mapping ini sudah terpasang secara fisik.
- Jangan mengubah GPIO firmware existing tanpa memeriksa wiring dan file aktual.
- Pastikan sinyal yang masuk ke ESP32 tidak melebihi batas logika 3,3 V.

## 7. Firmware, Telemetri, Snapshot, dan History

### 7.1 Aturan pengiriman

| Proses | Aturan |
|---|---|
| Firmware ESP32 mengirim telemetri | Target 5 detik |
| Update snapshot terbaru | Setiap payload valid diterima |
| Simpan history sensor fisik | Maksimal satu row per 60 detik per node |
| Dashboard polling | Setiap 3 detik, read-only |

Ketentuan:

- Waktu interval history ditentukan server, bukan jam ESP32.
- Polling dashboard tidak boleh menyebabkan insert/update yang tidak diperlukan atau side effect.
- Chart hanya menambahkan titik ketika timestamp/pembacaan baru diterima; jangan menggandakan titik setiap polling.
- Status ONLINE/OFFLINE harus memakai perhitungan timestamp yang konsisten (server UTC dibandingkan waktu yang dinormalisasi), bukan perbandingan timestamp mentah yang rentan perbedaan timezone/jam browser.
- Jika telemetry stale, tampilkan status stale/offline dengan jelas.
- Query latest/history untuk prototype harus menggunakan identitas node default yang dikonfigurasi. Jangan membangun manajemen multi-device.

### 7.2 Data dan timestamp

- Pertahankan validasi angka finite; tolak boolean, string non-numerik, `NaN`, dan `Infinity`.
- Simpan waktu secara konsisten dalam UTC dan tampilkan dalam `Asia/Jakarta`.
- Nilai sensor yang belum tersedia harus `null`/status unavailable, bukan nol.
- Validasi rentang nilai sensor setelah batas teknis yang masuk akal ditentukan dan didokumentasikan.

### 7.3 Kompatibilitas kontrak

Endpoint dan payload existing harus diperiksa sebelum perubahan. Jangan mengubah nama field, unit, route, atau bentuk response secara diam-diam. Jika field hujan ditambahkan, sesuaikan schema, model/migration, service, firmware, dashboard, dokumentasi, dan tests secara konsisten.

## 8. Kontrol Pompa Fisik

Pompa tambahan adalah mini water pump USB DC 3–5V. Target pengembangan adalah kendali pompa fisik melalui ESP32, bukan sekadar animasi status di dashboard.

### 8.1 Mode operasional

- `AUTO`: sistem mengambil keputusan berdasarkan kelembapan tanah dan deteksi hujan.
- `MANUAL`: Pengelola Sistem dapat meminta pompa ON/OFF secara langsung melalui dashboard.
- UI harus selalu menampilkan mode aktif, status pompa terakhir yang dikonfirmasi, dan alasan perubahan status bila tersedia.
- Jangan menampilkan status ON hanya karena tombol ditekan; bedakan `command requested` dari `device confirmed state`.

### 8.2 Aturan AUTO (keputusan final)

Prioritas evaluasi:

1. Jika FC-37 mendeteksi hujan, pompa wajib OFF, meskipun kelembapan tanah di bawah 30%.
2. Jika tidak hujan dan kelembapan tanah di bawah 30%, pompa ON.
3. Jika kelembapan tanah mencapai atau melebihi 60%, pompa OFF.
4. Jika kelembapan tanah berada pada rentang 30% sampai kurang dari 60%, pertahankan status pompa sebelumnya (hysteresis), jangan bolak-balik ON/OFF.
5. Ketika hujan berhenti, sistem mengevaluasi ulang kelembapan tanah dan aturan AUTO.

### 8.3 Kondisi gagal dan keselamatan

- Jika data soil moisture atau status FC-37 stale/tidak tersedia, jangan mengaktifkan pompa otomatis; gunakan kondisi fail-safe OFF sampai data valid tersedia.
- Saat aplikasi/ESP32 baru menyala dan status pompa belum diketahui, jangan mengasumsikan ON; mulai dari kondisi aman OFF lalu sinkronkan status perangkat.
- Perilaku override MANUAL ketika hujan terdeteksi masih merupakan **Keputusan Terbuka**. Sampai diputuskan, tampilkan peringatan dan jangan mengizinkan manual ON ketika kondisi hujan aktif.
- Batas durasi manual ON, timeout komunikasi, dan prosedur Emergency OFF harus ditentukan sebelum uji fisik.
- Jika koneksi backend terputus, firmware harus memiliki perilaku fail-safe yang mencegah pompa terus berjalan tanpa batas. Jangan mengandalkan browser sebagai satu-satunya pengaman.

### 8.4 Wiring dan driver

- Jangan menghubungkan pompa langsung ke GPIO ESP32.
- Gunakan driver MOSFET/transistor yang sesuai arus start/run pompa dan sumber daya 3–5V yang memadai.
- Periksa kebutuhan arus pompa dari label/datasheet sebelum menentukan sumber daya.
- Satukan ground ESP32 dan ground rangkaian driver sesuai desain rangkaian.
- Gunakan perlindungan tegangan balik (misalnya flyback diode) yang sesuai untuk motor DC brushed.
- Jangan mengambil daya pompa dari pin GPIO atau regulator 3,3V ESP32.
- Pengujian hardware harus dilakukan setelah wiring, level tegangan, dan polaritas diperiksa.

### 8.5 Jalur komunikasi perintah pompa

Telemetri saat ini adalah pola ESP32 mengirim data ke FastAPI. Kontrol dari dashboard ke ESP32 membutuhkan jalur downlink/command tambahan.

- Jangan menganggap backend dapat langsung mengirim HTTP request ke ESP32 tanpa mengetahui topologi jaringan.
- Sebelum implementasi command channel, audit pola firmware dan jaringan yang tersedia.
- Rekomendasi awal untuk prototype adalah ESP32 melakukan polling endpoint command secara berkala, tetapi interval, response contract, acknowledgment, retry, dan fail-safe harus dirancang serta diuji sebelum diputuskan.
- Perintah harus memiliki ID/versi agar tidak dieksekusi berulang akibat retry.
- Simpan status requested, acknowledged, dan actual/confirmed secara terpisah bila diperlukan.
- Jangan menambahkan broker MQTT/WebSocket atau infrastruktur lain tanpa kebutuhan nyata.

## 9. Profil Tanaman, Threshold, dan Analisis

- Sistem menyimpan satu profil tanaman aktif dan threshold monitoring pada tabel `plant_settings` (`singleton_key = "active"`).
- Pengelola Sistem dapat mengisi atau memperbarui jenis tanaman dan threshold untuk lahan prototype.
- Threshold minimal yang relevan untuk sensor tersedia: suhu udara, kelembapan udara, dan kelembapan tanah (min < max, kelembapan 0–100%).
- Deteksi hujan FC-37 masih menunggu integrasi hardware dan menjadi input prioritas untuk otomasi pompa, bukan threshold numerik.
- Jangan mengarang nilai default/preset agronomi universal. Jika threshold belum diatur, tampilkan `Belum Dikonfigurasi`; jika data sensor null atau stale, tampilkan `Data tidak tersedia` dan jangan menyimpulkan kondisi normal.
- Pengaturan threshold tanaman hanya digunakan untuk evaluasi status monitoring dan **tidak** otomatis mengubah aturan kontrol pompa (`AUTO` < 30% ON, >= 60% OFF, hujan OFF).
- Analisis MVP bersifat rule-based. Machine learning dan diagnosis agronomi tingkat lanjut di luar scope.

## 10. Alert dan Notifikasi

MVP hanya memerlukan alert di dalam aplikasi. Jangan menambah WhatsApp, Telegram, email, push notification eksternal, atau kanal lain tanpa keputusan baru.

Alert dibatasi pada kejadian penting:

1. Kelembapan tanah melewati threshold yang dikonfigurasi.
2. Suhu atau kelembapan udara berada di luar batas profil tanaman.
3. FC-37 mendeteksi hujan, terutama saat berdampak pada keputusan pompa AUTO.
4. ESP32 offline atau telemetry terlalu lama tidak diperbarui.
5. Sensor penting tidak tersedia atau gagal dibaca.
6. Perintah pompa gagal dikonfirmasi atau terjadi error hardware.

Ketentuan:

- Buat alert ketika status berubah, bukan setiap polling 3 detik.
- Deduplikasi alert untuk kondisi yang sama sampai kondisi pulih atau berubah.
- Tampilkan tingkat prioritas seperlunya (`info`, `warning`, `critical`); jangan membuat kategori berlebihan.
- Sediakan waktu kejadian dan status baca bila sistem alert menyimpannya.

## 11. Developer Mode

Developer Mode adalah fitur resmi prototype, bukan role atau akun tambahan.

### 11.1 Status dan aktivasi

- Default: **OFF**.
- Lokasi aktivasi: `Tentang Sistem` (`/about`).
- Pengelola Sistem mengetuk versi aplikasi sebanyak **7 kali**, lalu mengonfirmasi aktivasi melalui dialog.
- Satu-satunya tombol penonaktifan (**Nonaktifkan Mode Developer**) berada di bagian paling bawah (footer) sidebar dan hanya tampil saat Developer Mode aktif; **jangan** menambahkan tombol penonaktifan di halaman Tentang Sistem atau Advanced Settings.
- Menekan tombol **Nonaktifkan Mode Developer** memunculkan dialog konfirmasi; setelah dikonfirmasi, sistem menyimpan `developer_mode_enabled = False` di `developer_settings`, mencatat aktivitas penonaktifan di `activity_logs`, menghentikan dan membersihkan simulator aktif, menyembunyikan menu Developer Mode, mencabut akses seluruh halaman/API Developer Mode, dan mengarahkan pengguna kembali ke `/`.
- Status default setelah instalasi atau konfigurasi baru harus OFF.
- Backend wajib memverifikasi session `pengelola_sistem` dan status Developer Mode aktif pada seluruh halaman `/developer/*` serta API `/api/developer/*`.

### 11.2 Fitur yang ditampilkan saat aktif

1. **Device Diagnostics** — status ESP32, waktu data terakhir, status koneksi, dan informasi teknis yang aman.
2. **Sensor Diagnostics** — nilai sensor terkini, nilai raw jika tersedia, status pembacaan, dan error.
3. **Sensor Calibration** — kalibrasi dry/wet untuk capacitive soil moisture dan konfigurasi sensor yang memang mendukung kalibrasi.
4. **Hardware Testing** — pemeriksaan FC-37 serta uji pompa dengan durasi terbatas, konfirmasi, status perangkat, dan Emergency OFF.
5. **Data Simulator** — data sintetis untuk menguji UI dan aturan software.
6. **System Logs** — log teknis dengan redaksi credential, token, password, SSID, dan DATABASE_URL.
7. **Advanced Settings** — pengaturan teknis yang memang aman untuk diubah melalui aplikasi.

### 11.3 Batasan Developer Mode

- Simulator wajib terisolasi dari telemetri fisik. Jangan mengirim data simulator ke endpoint ingestion fisik atau menyimpan data simulator ke `sensor_readings`.
- Jika simulator memerlukan persistence, gunakan penyimpanan/sumber terpisah dengan label simulator yang eksplisit. Pilihan paling sederhana adalah tidak menyimpan data simulator permanen.
- Data simulator tidak boleh memengaruhi kontrol pompa fisik kecuali ada mode hardware test yang disengaja dan diberi konfirmasi jelas.
- Pump test wajib memiliki batas durasi, konfirmasi, Emergency OFF, dan fail-safe di sisi perangkat.
- Jangan menyediakan editor database, pembaca `.env`, editor secret, terminal/command execution, atau tombol reset database tanpa pengamanan khusus.
- Menyembunyikan menu Developer Mode tidak menggantikan autentikasi backend.

## 12. API Cuaca Eksternal (Opsional)

Penggunaan API cuaca masih dipertimbangkan sebagai informasi pendukung, bukan bagian parameter monitoring utama.

- Provider API belum diputuskan; jangan mengunci Open-Meteo atau layanan lain tanpa konfirmasi.
- Jangan menghidupkan kembali tekanan udara, curah hujan mm, dan kecepatan angin sebagai parameter utama.
- Jika integrasi cuaca dipilih, tampilkan sebagai informasi ringkas terpisah dan jelaskan bahwa data berasal dari API eksternal, bukan sensor lokal.
- Strategi penyimpanan yang dipilih adalah hybrid: cache untuk menghindari request berulang dan snapshot berkala bila diperlukan untuk laporan.
- Provider, field cuaca yang ditampilkan, lokasi sumber data, dan interval snapshot tetap **Keputusan Terbuka**.
- Kegagalan API cuaca tidak boleh mengganggu data sensor lokal atau kendali pompa.

## 13. Frontend, Navigasi, dan Design System

### 13.1 Teknologi frontend

Pertahankan Jinja2, HTML, Tailwind CSS sesuai implementasi aktif, JavaScript, dan Chart.js. Jangan menambahkan React/Vue/Vite tanpa keputusan eksplisit.

### 13.2 Referensi desain resmi

Desain yang dipilih adalah screenshot referensi **`RiTx AgriTech Smart Farming Dashboard.webp`** dari pemilik proyek.

Gaya visual:

- Dark Technology.
- Modern Clean.
- Enterprise Minimalis.

Palet dark theme hasil refinement:

| Token | Warna |
|---|---|
| Main background | `#111827` |
| Sidebar | `#131F2E` |
| Topbar | `#172334` |
| Card background | `#1C2A3C` |
| Elevated surface | `#243449` |
| Border | `#35465B` |
| Primary text | `#F1F5F9` |
| Secondary text | `#B7C5D6` |
| Muted text | `#94A3B8` |
| Primary accent | `#22C55E` |
| Accent highlight | `#4ADE80` |

Ketentuan:

- Hindari overlay gelap berlebihan yang membuat dashboard suram.
- Kartu harus dapat dibedakan dari background melalui surface dan border.
- Pertahankan kontras teks, keterbacaan grafik, dan konsistensi ikon.
- Pertahankan Light Mode bila sudah tersedia dan pastikan theme toggle menunjukkan tema aktif dengan benar.
- Layout responsif untuk desktop, tablet, dan smartphone.
- Jika gambar referensi belum ada di repository, minta pemilik menaruh file tersebut di `docs/design-reference/ritx-dashboard-reference.webp`; jangan mencari/mengganti referensi dengan desain lain secara otomatis.

### 13.3 Menu Mode Normal

Menu utama multi-page yang dipertahankan pada sidebar:

1. Dashboard (`/`).
2. Monitoring (`/monitoring`).
3. Kontrol Pompa (`/pump`).
4. Pengaturan Tanaman & Threshold (`/settings/thresholds`).
5. Riwayat Aktivitas (`/activities`).
6. Laporan (`/reports`).
7. Tentang Sistem (`/about`).

Menu Manajemen Lahan (multi-record) dan Manajemen Pengguna (multi-role Admin) tidak digunakan dan telah dihapus dari navigasi. Setiap menu harus membuka halaman aktual (bukan anchor, toast placeholder, atau link palsu). Notifikasi penting ditampilkan melalui ikon lonceng pada topbar di semua halaman terautentikasi.

### 13.4 Menu Developer Mode

Saat Developer Mode aktif, tampilkan area/menu tambahan berikut pada sidebar serta tombol **Nonaktifkan Mode Developer** di bagian paling bawah sidebar:

- Device Diagnostics (`/developer/device`).
- Sensor Diagnostics (`/developer/sensors`).
- Sensor Calibration (`/developer/calibration`).
- Hardware Testing (`/developer/hardware`).
- Data Simulator (`/developer/simulator`).
- System Logs (`/developer/logs`).
- Advanced Settings (`/developer/settings`).

Dashboard yang sudah memakai data aktual harus dikembangkan secara incremental. Jangan mengganti integrasi real-time dengan dummy data hanya demi mencocokkan mockup.

## 14. Dashboard, History, dan Laporan

### 14.1 Dashboard

Dashboard utama (`/`) berfungsi sebagai halaman ringkasan yang menampilkan:

- Empat kartu ringkasan parameter: suhu udara, kelembapan udara, kelembapan tanah, dan deteksi hujan.
- Status online/offline ESP32 dan waktu pembaruan terakhir.
- Grafik ringkas real-time dari data sensor yang tersedia.
- Ringkasan status pompa serta tautan navigasi menuju halaman Monitoring, Kontrol Pompa, dan Laporan.

Panel Informasi Lahan, Peringatan Penting, dan Aktivitas Terakhir tidak ditampilkan di halaman Dashboard (notifikasi penting tersedia pada notification center di topbar, sedangkan riwayat aktivitas sistem tersedia pada halaman `/activities`). Jangan menampilkan nilai mockup sebagai data aktual. Jika field sensor belum tersedia, gunakan empty state/status menunggu integrasi.

### 14.2 Grafik dan history

- Grafik utama menggunakan rolling window real-time.
- History sensor fisik tetap disimpan di MySQL maksimal satu row per 60 detik.
- Polling 3 detik hanya membaca data; tidak menambah row history.
- Dashboard tidak wajib menyediakan eksplorasi histori grafik multi-rentang waktu.

### 14.3 Laporan monitoring

- Laporan hanya untuk monitoring, bukan laporan analisis agronomi kompleks.
- Pengguna dapat memilih rentang tanggal.
- Ekspor minimal CSV dan PDF.
- Sumber laporan adalah data sensor fisik yang benar-benar tersimpan di `sensor_readings`.
- Jangan memasukkan data simulator ke laporan fisik.
- Jika data tidak tersedia pada periode tertentu, tampilkan kekosongan data; jangan mengisi dengan interpolasi atau angka sintetis tanpa label.
- Data cuaca eksternal, jika kelak ditambahkan, hanya boleh masuk laporan sesuai kebijakan snapshot yang disepakati.

## 15. Database, Model, dan Migrasi

### 15.1 Aturan database

- MySQL adalah database aplikasi (`db_agri` pada environment aktif; database legacy `ritx_agritech` tidak dihapus).
- ORM SQLAlchemy; schema migration menggunakan Alembic.
- Gunakan InnoDB dan `utf8mb4`.
- Koneksi melalui `DATABASE_URL` di `.env`; jangan commit credential.
- Jangan menjalankan `Base.metadata.create_all()` sebagai pengganti migration untuk perubahan skema yang sudah dikelola Alembic.
- Jangan menghapus, truncate, atau mengubah data MySQL untuk pekerjaan UI.
- Backup sebelum migration yang mengubah data/schema.

### 15.2 Model data minimal

Nama tabel final harus mengikuti source dan kebutuhan aktual, bukan dibuat hanya karena tercantum di daftar ini. Kebutuhan logis prototype:

| Entitas | Tujuan |
|---|---|
| `sensor_latest` | Snapshot terkini untuk satu node |
| `sensor_readings` | History sensor fisik |
| `users` | Satu akun Pengelola Sistem (`pengelola_sistem`) |
| `plant_settings` | Satu profil tanaman aktif dan threshold monitoring (`singleton_key="active"`) |
| `farm_profile` (opsional/mendatang) | Satu profil lahan bila kelak disimpan di DB |
| `alerts` | Event alert penting bila persistence diperlukan |
| `pump_commands` / pump state log | Perintah dan status pompa bila diperlukan untuk audit/operasional |
| `audit_logs` | Aktivitas penting sistem bila diperlukan |

Jangan membuat tabel `lands`, `land_change_requests`, `devices`, `device_assignments`, roles/permissions multi-role, atau user management multi-akun untuk scope prototype ini.

### 15.3 Snapshot dan history

- `sensor_latest` di-upsert setiap payload valid dari node prototype.
- `sensor_readings` append-only dan dibatasi maksimal satu row per 60 detik.
- Tabel/field history harus menyimpan timestamp server secara konsisten.
- Penambahan status `rain_detected` harus menggunakan nullable state saat sensor belum terpasang/terbaca; jangan memakai `false` untuk berarti sensor belum tersedia.
- Jangan menghapus field legacy `ph_air` secara langsung. Pertahankan kompatibilitas sementara dan rencanakan deprecation terpisah jika aman.

### 15.4 Retensi, backup, dan migrasi

- Jangan membuat penghapusan otomatis/retention job tanpa keputusan.
- Dokumentasikan backup, restore, dan rollback untuk migration yang mengubah schema.
- Jangan menganggap SQLite lama sebagai database aktif jika environment aktual sudah menggunakan MySQL. Periksa `.env`, status Alembic, schema, dan row count.

## 16. Endpoint dan Kontrak API

Endpoint baseline yang tercatat dalam audit (wajib diverifikasi di source aktual):

| Method | Endpoint | Fungsi |
|---|---|---|
| GET | `/` | Dashboard |
| GET | `/health` | Health check |
| POST | `/api/sensor` | Penerimaan telemetri ESP32 |
| GET | `/api/sensor/latest` | Snapshot terkini |
| GET | `/api/sensor/history` | History sensor |
| POST | `/api/sensor/reset` | Operasi destruktif; hanya untuk pengujian/maintenance yang dilindungi |

Endpoint yang sudah tersedia pada implementasi aktif selain baseline sensor:

- Auth: `GET/POST /login`, `POST /logout`, `GET /api/auth/me`.
- Threshold & Evaluasi: `GET /settings/thresholds`, `GET/PUT /api/settings/thresholds`, `GET /api/monitoring/status`.
- Reports: `GET /reports`, `GET /api/reports/monitoring`, `GET /api/reports/monitoring/export.csv`, `GET /api/reports/monitoring/export.pdf`.

Endpoint tambahan yang masih menunggu tahap berikutnya:

- Farm profile: baca/perbarui satu profil lahan (saat ini masih statis/read-only pada dashboard).
- Alerts: baca/acknowledge alert.
- Pump & Device command: ubah mode, request ON/OFF, baca status/acknowledgment setelah hardware siap.
- Developer diagnostics: Developer Mode 7 ketukan + endpoint diagnostik read-only dan simulator terisolasi.

Endpoint di atas adalah kebutuhan logis, bukan instruksi untuk membuat semuanya sekaligus. Jangan menciptakan kontrak baru sebelum mengaudit route, schema, dan komunikasi firmware yang sudah ada.

## 17. Keputusan Terbuka

Keputusan berikut belum final dan harus dibahas sebelum implementasi yang bergantung padanya:

1. **Weather API:** provider, field informasi pendukung, lokasi, dan interval snapshot.
2. **Command channel pompa:** mekanisme downlink final, interval polling ESP32, acknowledgment, retry, dan timeout.
3. **Manual override saat hujan:** apakah mode MANUAL boleh menyalakan pompa ketika FC-37 mendeteksi hujan. Default aman sementara: blokir manual ON saat hujan aktif sampai diputuskan.
4. **Batas durasi pompa manual/test:** durasi maksimum dan prosedur Emergency OFF.
5. **Threshold awal per tanaman:** daftar preset awal dan sumber agronominya. Pengelola Sistem tetap dapat mengubah nilai.
6. **Interval penyimpanan snapshot cuaca:** ditentukan setelah provider dan isi informasi cuaca dipilih.
7. **Metode bootstrap akun tunggal:** gunakan provisioning aman satu kali; detail command dan proses reset credential ditentukan setelah audit auth source.
8. **Retensi history:** lama penyimpanan dan jadwal backup/arsip.

Keputusan yang sudah final dan tidak boleh dianggap terbuka lagi:

- Target proyek adalah prototype akademik.
- Hanya satu role: Pengelola Sistem.
- Hanya satu akun; login diperlukan; tidak ada registrasi publik.
- Satu profil lahan; tidak ada manajemen multi-lahan/approval.
- Satu ESP32/node; tidak ada device token unik per node.
- Empat parameter aktif: suhu udara, kelembapan udara, kelembapan tanah, dan deteksi hujan FC-37.
- pH air, tekanan udara, curah hujan mm, dan kecepatan angin tidak termasuk parameter monitoring.
- Pompa mini USB DC 3–5V menjadi perangkat tambahan; targetnya kontrol fisik melalui ESP32 setelah hardware aman dan command channel siap.
- AUTO: hujan terdeteksi berarti OFF; tanpa hujan, soil moisture <30% berarti ON; mencapai 60% berarti OFF; 30–<60% mempertahankan status sebelumnya.
- MANUAL menyediakan perintah ON/OFF oleh Pengelola Sistem, dengan kebijakan hujan dan batas durasi mengikuti keputusan terbuka di atas.
- API cuaca hanya opsi informasi pendukung; bukan parameter utama; penyimpanan hybrid dipilih bila integrasi dilakukan.
- Alert cukup yang penting dan hanya in-app.
- Laporan hanya monitoring, CSV/PDF.
- Developer Mode default OFF; aktivasi melalui 7 ketukan pada versi aplikasi di Tentang Sistem lalu konfirmasi.
- Design reference: Dark Technology + Modern Clean + Enterprise Minimalis, dengan palet pada Bagian 13.

---

# BAGIAN II — INSTRUKSI CODING AGENT

## 18. Prioritas Kerja Agent

1. Pertahankan fitur dan integrasi yang sudah berjalan.
2. Ikuti scope prototype dan keputusan final pada Bagian I.
3. Selesaikan task terkecil yang diminta; hindari overengineering.
4. Utamakan keselamatan hardware, keamanan akun, integritas data, dan kompatibilitas firmware.
5. Bedakan fakta dari laporan audit, asumsi, dan kondisi source aktual.
6. Jangan mengklaim pengujian berhasil bila tidak benar-benar dijalankan.

## 19. Preflight Sebelum Perubahan

Sebelum coding:

- Periksa `git status`, branch, dan perubahan lokal; jangan menimpa pekerjaan yang belum di-commit.
- Baca dokumen ini, README, `.env.example`, dependency, routes, schemas, services, models, templates, firmware, tests, dan migration history yang relevan.
- Catat baseline tests sebelum perubahan yang berisiko.
- Verifikasi konfigurasi MySQL aktif tanpa menampilkan credential.
- Periksa endpoint dan contoh payload aktual dari firmware.
- Identifikasi semua referensi field lama, termasuk `ph_air`, sebelum deprecation.
- Jika desain referensi belum tersedia di repository, minta pemilik menyalinnya; jangan menggantinya dengan aset acak.
- Jangan jalankan reset, simulator POST ke endpoint fisik, migration, truncate, atau operasi destruktif selama audit read-only.

## 20. Aturan Implementasi Backend dan Frontend

- Route menangani HTTP dan memanggil service; schema menangani validasi; service menangani business logic.
- Hindari duplikasi state/logic antara frontend, backend, dan firmware.
- Dashboard harus tetap menggunakan data aktual. Dummy hanya untuk komponen yang secara eksplisit berada di Data Simulator dan harus diberi label.
- Jangan mengubah endpoint/payload existing tanpa memperbarui firmware, frontend, tests, dan dokumentasi secara bersamaan.
- Frontend server-rendered tetap menggunakan Jinja2/HTML/Tailwind/JavaScript/Chart.js.
- Theme dark/light harus tetap konsisten dan kontras terbaca.
- Jangan menampilkan kontrol tombol yang seolah aktif jika endpoint atau hardware belum terintegrasi; gunakan disabled state dan label yang jujur.
- Jangan menampilkan nama pengguna, foto lahan, status hujan, status pompa, alert, atau aktivitas palsu sebagai data aktual.

## 21. Aturan Authentication dan Security

- Implementasikan satu akun Pengelola Sistem; tidak ada public registration atau user management.
- Password wajib di-hash; gunakan session yang aman, cookie flags yang sesuai, rate limiting, logout yang benar, dan CSRF protection untuk perubahan state berbasis cookie.
- Sensor ingest endpoint harus tetap dapat menerima data dari ESP32 di jaringan lokal tanpa browser session.
- Karena tidak ada device token unik, jangan membuka server/endpoint sensor ke internet publik. Dokumentasikan batasan jaringan prototype dan pertimbangkan satu shared secret hanya setelah keputusan eksplisit.
- Lindungi reset, perubahan threshold, pengaturan lahan, perintah pompa, dan fitur Developer Mode dengan session Pengelola Sistem serta validasi server-side.
- CORS harus dibatasi ke origin yang diperlukan; hindari wildcard dengan credentials.
- Jangan log password, session ID, token, SSID/password Wi-Fi, atau `DATABASE_URL` lengkap.

## 22. Aturan Firmware dan Hardware

- Pertahankan MicroPython dan struktur firmware yang ada.
- Jangan menjalankan `firmware/main.py` menggunakan Python virtual environment Windows; firmware berjalan pada ESP32.
- Jangan mengubah pin atau wiring tanpa memeriksa board dan koneksi fisik aktual.
- Verifikasi FC-37 output polarity dan voltage sebelum menganggap status hujan benar.
- Validasi kalibrasi soil moisture berdasarkan sensor fisik; nilai kalibrasi lama adalah titik awal, bukan universal.
- Jangan menghubungkan pompa langsung ke GPIO ESP32.
- Pastikan driver, sumber daya, arus start/run, common ground, dan perlindungan motor sesuai sebelum uji fisik.
- Perintah pompa harus memiliki acknowledgment/status dan fail-safe; jangan menganggap HTTP request berhasil berarti motor benar-benar menyala.
- Uji AUTO logic terlebih dahulu menggunakan unit test/mock sebelum mengaktifkan hardware.
- Laporkan dengan jelas pengujian yang hanya mock dan yang benar-benar dilakukan pada board/pompa fisik.

## 23. Aturan Data Simulator dan Developer Mode

- Developer Mode default OFF dan hanya dapat diaktifkan melalui flow tujuh ketukan + konfirmasi.
- Developer Mode bukan pengganti autentikasi.
- Simulator tidak boleh memakai jalur ingestion fisik atau menulis ke tabel history sensor fisik.
- Semua nilai simulator harus memiliki label sumber `SIMULATED`.
- Pump test harus memerlukan konfirmasi, durasi terbatas, dan Emergency OFF.
- System logs wajib menyensor secret.
- Tidak boleh ada terminal, arbitrary command execution, editor `.env`, pembaca secret, atau editor database pada UI.

## 24. Aturan Database dan Migration

- Periksa `alembic current`, `alembic heads`, dan status migration sebelum membuat migration baru.
- Gunakan Alembic untuk perubahan schema; jangan mengandalkan `create_all()` untuk memperbarui schema existing.
- Backup database sebelum migration yang berisiko dan dokumentasikan rollback.
- Jangan mengubah atau menghapus row aktual hanya untuk menguji UI.
- Pertahankan history sensor fisik; jangan membuat retention/purge otomatis tanpa keputusan.
- Jangan menghapus field legacy tanpa audit kompatibilitas API/firmware.

## 25. Testing dan Quality Gate

Automated test harus mencakup kebutuhan yang relevan dengan task:

- Auth: login benar/salah, logout, session, rate limit, dan akses tanpa session.
- Single account: tidak ada route registrasi publik atau pembuatan akun kedua.
- Telemetry: payload valid/invalid, nullable/unavailable value, snapshot update, history throttle 60 detik.
- Polling: GET dashboard/latest pada interval 3 detik tidak menambah history.
- Data isolation: simulator tidak masuk ke `sensor_latest`/`sensor_readings` fisik dan tidak memengaruhi pompa fisik.
- FC-37: kedua polaritas/hasil normalisasi diuji sesuai konfigurasi modul setelah diverifikasi.
- AUTO pump: hujan => OFF; tanpa hujan dan tanah <30% => ON; tanah >=60% => OFF; 30–<60% => retain state; input stale/unavailable => fail-safe OFF.
- MANUAL: request ON/OFF, acknowledgment, timeout, dan interlock sesuai keputusan final.
- Developer Mode: default OFF, tujuh ketukan, konfirmasi, disable, dan menu hanya muncul saat aktif.
- Threshold: perubahan tersimpan dan dievaluasi sesuai profil.
- Alerts: deduplication dan event transition, bukan alert berulang setiap polling.
- Reporting: rentang tanggal, CSV/PDF, dan hanya data fisik.
- Frontend: console bersih, tidak ada overflow, theme toggle, desktop/tablet/mobile.
- MySQL integration: uji migration dan query aktual pada MySQL; SQLite-only tests bukan bukti penuh kompatibilitas MySQL.
- Hardware tests harus dilaporkan terpisah dari automated/mock tests.

Jangan membuat automated test bergantung pada internet live atau kehadiran ESP32 fisik. Gunakan mock untuk unit/integration tests, kemudian lakukan manual hardware test saat komponen tersedia.

## 26. Batasan dan Larangan

- Jangan mengembalikan scope multi-role, multi-user, multi-lahan, land approval, dan device fleet management.
- Jangan menambah kembali parameter pH, tekanan udara, curah hujan mm, atau kecepatan angin sebagai parameter monitoring.
- Jangan mengganti FastAPI, MySQL, Jinja2, atau MicroPython tanpa keputusan pemilik.
- Jangan menghapus fitur baseline yang masih berfungsi.
- Jangan mengganti data aktual dengan data dummy.
- Jangan mencampur simulator dan sensor fisik.
- Jangan mengirim perintah pompa ketika mode/status belum jelas atau input sensor AUTO stale.
- Jangan menjalankan pompa dari GPIO langsung.
- Jangan melakukan refactor besar sebagai bagian dari task UI kecil.
- Jangan melakukan deployment publik sebelum keamanan jaringan, autentikasi, dan kontrol perangkat ditinjau kembali.

## 27. Laporan Setelah Menyelesaikan Task

Laporkan secara ringkas dan faktual:

1. Ringkasan perubahan dan alasan.
2. File yang dibuat/diubah/dihapus.
3. Endpoint, payload, schema, tabel, atau migration yang terpengaruh.
4. Dependency baru beserta alasan.
5. Backup, migration status, hasil verifikasi row count, dan rollback plan bila relevan.
6. Perintah test yang dijalankan dan hasilnya.
7. Hasil pemeriksaan browser/responsive bila frontend berubah.
8. Pengujian mock/simulator yang dilakukan.
9. Pengujian ESP32/FC-37/pompa fisik yang benar-benar dilakukan atau masih tertunda.
10. Asumsi, risiko, dan Keputusan Terbuka yang masih memerlukan pemilik proyek.

Jangan menyatakan task selesai jika quality gate penting gagal, integrasi data aktual rusak, atau perubahan database belum diverifikasi.
