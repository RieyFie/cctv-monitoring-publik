# ⚙️ Dokumentasi Backend (`backend/backend.py`)

## Gambaran Umum
`backend.py` adalah **pusat pengendali (jembatan utama)** pada sistem **CCTV Monitoring & AI Detection**.  
File ini bertugas menyatukan tiga bagian proyek yang sebelumnya terpisah:
1. **Modul AI** (deteksi orang dan deteksi kendaraan secara *real-time*).
2. **Database PostgreSQL** (penyimpanan permanen data kamera, sesi, hasil deteksi, gambar, alert, dan snapshot).
3. **Frontend Web Dashboard** (tampilan web yang menampilkan video CCTV, statistik, notifikasi, dan log aktivitas).

Secara sederhana, cara kerja backend ini seperti alur berikut:
> **Ambil video CCTV ➔ Analisis objek dengan AI ➔ Simpan foto & catatan ke Database ➔ Kirim data & video ke Web Dashboard.**

---

## 🛠️ Teknologi & Library yang Digunakan

### 1. Web Server, API, & Streaming Web
| Teknologi | Fungsi di Sistem Ini |
|---|---|
| **FastAPI** | Kerangka kerja utama (*web framework*) untuk membangun REST API (`/api/...`), mengatur CORS, serta melayani request dari frontend. |
| **Uvicorn** | Server ASGI yang menjalankan aplikasi FastAPI (default berjalan di `http://127.0.0.1:5000`). |
| **Jinja2** | *Template engine* untuk menampilkan halaman utama web (`frontend/index.html`) beserta kompatibilitas pemanggilan file statis (`style.css` dan `dashboard.js`). |
| **HTTPX** | *HTTP client* asinkron yang dipakai sebagai **HLS Proxy** (`/stream/...`) agar video streaming CCTV eksternal (`.m3u8` dan segmen video) bisa diputar lancar di browser tanpa terblokir CORS dan tanpa membocorkan URL asli sumber CCTV. |

### 2. Kecerdasan Buatan (AI) & Pengolahan Video
| Teknologi | Fungsi di Sistem Ini |
|---|---|
| **Ultralytics YOLO (`torch`, `torchvision`)** | Menjalankan model AI (`best.pt` / fallback `yolo11n.pt`) untuk mendeteksi **Orang** (*Person Detection* dengan pelacakan ByteTrack) dan **Kendaraan** (*car, motorcycle, bus, truck, van, bicycle*). |
| **OpenCV (`cv2`) & NumPy** | Membaca stream video CCTV, memotong foto objek (*close-up* & *full frame*), menggambar kotak deteksi (*bounding box*) pada mode debug, serta mengecek posisi kendaraan di dalam area zona poligon. |

### 3. Database & Konfigurasi
| Teknologi | Fungsi di Sistem Ini |
|---|---|
| **PostgreSQL + `psycopg2-binary`** | Menyimpan seluruh data monitoring ke dalam 7 tabel database menggunakan *connection pool* (`ThreadedConnectionPool`). Jika database sedang mati/belum terhubung, backend otomatis beralih ke **mode fallback in-memory** agar web tetap bisa berjalan. |
| **python-dotenv** | Membaca konfigurasi sensitif dari file `.env` (seperti alamat stream CCTV `CCTV_1`–`CCTV_6`, kredensial database, dan ambang batas deteksi). |
| **Threading & Deque (Standard Library)** | Menjalankan pembacaan kamera, AI orang, AI kendaraan, dan pencatatan snapshot secara bersamaan (*background threads*) tanpa membuat web menjadi lambat. |

---

## 🔄 Alur Kerja `backend.py`

1. **Saat Server Dinyalakan (`start_system` via FastAPI `lifespan`)**
   - Membaca pengaturan dari file `.env` dan lokasi model AI (`frontend/best.pt` untuk orang & `database/ai-kendaraan/best.pt` untuk kendaraan).
   - Menghubungkan ke database PostgreSQL melalui `DatabaseManager` dan menyinkronkan daftar kamera ke tabel `cameras`.
   - Memuat konfigurasi zona area per kamera dari folder `backend/zones/cam-XX.json` (jika ada).
   - Mengambil riwayat deteksi dan aktivitas terakhir dari database ke memori agar dashboard langsung terisi saat dibuka.
   - Membuka satu `monitoring_sessions` baru (ber-ID `UUID`) untuk setiap kamera aktif, lalu menyalakan `CameraStream`, `PersonWorker`, `VehicleWorker`, dan thread pencatat `monitoring_snapshots` berkala.

2. **Saat Sistem Sedang Berjalan (*Real-Time Monitoring*)**
   - **Pembacaan Stream (`CameraStream`)**: Satu thread membaca frame CCTV secara terus-menerus per kamera dan membagikannya ke modul AI orang maupun AI kendaraan (hemat bandwidth dan CPU). Jika kamera putus lebih dari `OFFLINE_AFTER` detik, status kamera berubah menjadi *offline* dan dicatat ke tabel `alerts`.
   - **Deteksi Orang (`PersonWorker`)**: Mendeteksi pejalan kaki menggunakan YOLO + ByteTrack (`persist=True`). Opsional dapat memfilter pengendara (`FILTER_RIDERS`). Setiap ID orang baru disimpan ke `person_detections`, foto *close-up* & *full frame* disimpan ke folder `archive/images/` + `archive/log_pejalan_kaki.csv`, lalu dicatat ke `detection_images`.
   - **Deteksi Kendaraan (`VehicleWorker` + `VehicleTracker` + `StoppedVehicleZoneMonitor`)**: Mendeteksi kendaraan dan melacak ID-nya berdasarkan pergerakan titik tengah (*centroid*). Setiap kendaraan baru dicatat ke `vehicle_detections`. Jika kamera memiliki konfigurasi zona (`backend/zones/`) dan kendaraan berhenti melewati batas waktu (`stopped_seconds`), sistem mengambil foto bukti dan membuat peringatan `vehicle_stopped_zone` ke tabel `alerts`.
   - **Snapshot & Peringatan Berkala (`_snapshot_loop`)**: Setiap `SNAPSHOT_INTERVAL` detik (default 30 detik), jumlah orang dan kendaraan yang sedang terdeteksi dicatat ke tabel `monitoring_snapshots` sekaligus mengecek apakah kepadatan melewati ambang batas alert.

3. **Saat Web Dashboard Meminta Data**
   - Browser membuka `/` (`index.html`), memuat CSS/JS dari `/static/...`, lalu rutin memanggil `/api/dashboard` untuk memperbarui kartu statistik, status kamera, daftar deteksi terbaru, dan log aktivitas.
   - Pemutaran video di web diarahkan melalui proxy `/stream/{path}` agar stabil di browser.

4. **Saat Server Dimatikan (`stop_system`)**
   - Menghentikan semua thread pembacaan stream dan AI secara aman.
   - Mengisi waktu selesai (`ended_at`) pada `monitoring_sessions` yang masih aktif dan menutup koneksi pool database.

---

## 📂 Struktur Bagian di Dalam `backend.py`

1. **Konfigurasi, Path, & Environment** — Menentukan lokasi folder, membaca `.env`, path model AI, serta nilai ambang batas (*threshold* & interval).
2. **`DatabaseManager`** — Mengatur koneksi pool PostgreSQL dan seluruh query CRUD serta rekapitulasi untuk 7 tabel (`cameras`, `monitoring_sessions`, `vehicle_detections`, `person_detections`, `detection_images`, `alerts`, `monitoring_snapshots`).
3. **Penyimpanan Event & Arsip Gambar** — Menyimpan foto deteksi ke disk (`save_detection_images`), memperbarui cache *in-memory* untuk UI, serta menangani event kamera online/offline, deteksi baru, dan kendaraan berhenti di zona.
4. **`TrafficAlertService` & `CameraStream`** — Pengelolaan logika alert kepadatan kendaraan dan pembacaan frame video tunggal per kamera.
5. **`PersonWorker`** — Thread AI khusus deteksi dan pelacakan orang.
6. **`VehicleTracker`, `StoppedVehicleZoneMonitor`, & `VehicleWorker`** — Pelacakan ID kendaraan, pemantauan kendaraan berhenti di area poligon, dan thread AI kendaraan.
7. **Orkestrasi Sistem (`start_system`, `stop_system`, `_snapshot_loop`, `live_counts`)** — Mengatur siklus hidup seluruh worker dan rekap jumlah objek aktif.
8. **FastAPI Routes & HLS Proxy** — Menyediakan halaman web, proxy video HLS, penyajian foto snapshot, serta endpoint REST API.
9. **Main Entrypoint** — Menjalankan server web menggunakan `uvicorn`.

---

## 🌐 Daftar Endpoint Web & API Utama

| Method & Endpoint | Fungsi |
|---|---|
| `GET /` | Menampilkan halaman utama Dashboard Web (`frontend/index.html`). |
| `GET /static/{filepath}` | Melayani file aset frontend (`style.css`, `dashboard.js`). |
| `GET /stream/{path}` | Proxy streaming video HLS (`.m3u8` dan segmen video) untuk pemutar video di browser. |
| `GET /snapshots/{filename}` | Menampilkan foto hasil tangkapan deteksi dari folder `archive/images/`. |
| `GET /api/dashboard` | Endpoint utama dashboard: status kamera, statistik total & harian, deteksi terbaru, dan log aktivitas. |
| `GET /api/health` | Mengecek status server, koneksi database, dan jumlah sesi aktif. |
| `GET /api/cameras` | Mengambil daftar master kamera dari database/konfigurasi. |
| `GET /api/sessions` | Mengambil riwayat sesi monitoring kamera. |
| `GET /api/detections/vehicles` | Mengambil data riwayat deteksi kendaraan. |
| `GET /api/detections/persons` | Mengambil data riwayat deteksi orang. |
| `GET /api/detections/images` | Mengambil daftar metadata file gambar hasil deteksi. |
| `GET /api/alerts` (atau `/alerts/`) | Mengambil daftar peringatan (*alerts*) beserta totalnya. |
| `POST /api/alerts/{alert_id}/resolve` | Menandai suatu alert sebagai sudah diselesaikan (`resolved_at`). |
| `GET /api/snapshots` | Mengambil riwayat pencatatan jumlah objek berkala (*monitoring snapshots*). |
| `GET /api/activities` | Mengambil riwayat lengkap *Activity Log* untuk dashboard. |
| `GET /api/stats/summary` | Mengambil ringkasan statistik rekapitulasi dari database. |
| `GET /debug/video/{cam_id}` | Stream MJPEG untuk pengujian visual kotak deteksi AI langsung di browser (hijau: orang, oranye: kendaraan). |
