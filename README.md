# 📹 CCTV Monitoring & AI Detection System

Sistem pemantauan CCTV berbasis web yang mengintegrasikan **Artificial Intelligence (Computer Vision)** untuk mendeteksi dan menghitung aktivitas **orang (pejalan kaki)** serta **kendaraan** secara *real-time*, lengkap dengan pencatatan riwayat ke **PostgreSQL** dan tampilan **Dashboard Web** interaktif.

> **Kolaborasi Magang:** Dinas Komunikasi dan Informatika Kota Bandung × Universitas Pendidikan Indonesia (UPI) × Universitas Kebangsaan Republik Indonesia (UKRI)
> Oleh Amanda Rahmadani Sanjaya, Amanda Diah Pitaloka Cita Resmi, dan Siti Zulfia Nurrafie 

---

## ✨ Fitur-Fitur Utama Website

1. **Live Camera Monitoring (6 Channel CCTV)**
   - Menampilkan tayangan CCTV secara langsung dalam format grid menggunakan streaming **HLS** (`HLS.js`).
   - Dilengkapi **HLS Proxy** di backend agar stream CCTV eksternal dapat diputar aman di browser.
   - Menampilkan status koneksi tiap kamera (**Online / Offline**), lokasi titik CCTV, serta indikator kesehatan sistem (*System Online* & kartu *Security*).

2. **Deteksi Objek AI Otomatis (*Person & Vehicle Detection*)**
   - Menghitung dan melacak pergerakan **Orang** dan **Kendaraan** (*Mobil, Motor, Bus, Truk, Van, Sepeda*) secara otomatis dari live stream CCTV.
   - Mendukung pemantauan **Zona Berhenti Kendaraan** (*Stopped Vehicle Zone*) untuk mendeteksi kendaraan yang berhenti terlalu lama di area poligon tertentu (zona dapat diatur lewat `backend/select_zone.py`).

3. **Statistik & Grafik Rekap Harian**
   - Kartu ringkasan atas: **Total CCTV**, **Kamera Online**, **Orang Terdeteksi**, dan **Kendaraan Terdeteksi**.
   - **Diagram Donat "Deteksi Objek (TODAY)"** untuk melihat persentase deteksi harian antara **Orang**, **Motor**, dan **Mobil**.

4. **Real-Time Alert, Cuplikan Foto, & Notifikasi Pop-up**
   - Panel **Real-Time Alert** menampilkan deteksi terbaru lengkap dengan **foto hasil tangkapan (crop)** dari `/snapshots/...`, nama kamera, tingkat keyakinan (*confidence*), dan waktu deteksi.
   - **Toast Notification (Pop-up)** dan **Lonceng Notifikasi** di header muncul otomatis ketika ada objek baru terdeteksi, lengkap dengan badge jumlah notifikasi yang belum dibaca.

5. **Activity Log & Halaman Riwayat Lengkap (`#activity`)**
   - Dashboard menampilkan **5 aktivitas terbaru** secara ringkas.
   - Halaman **Semua Aktivitas** menyediakan riwayat lengkap dengan **filter kamera**, **filter status** (`Terdeteksi` / `Perhatian`), **kolom pencarian**, serta **paginasi** (*paging*).

6. **Pengaturan (*Settings*)**
   - Pengguna dapat mengaktifkan atau menonaktifkan notifikasi *pop-up* (*toast alert*) langsung dari menu **Settings** (tersimpan di browser menggunakan `localStorage`).

7. **Mode Debug Visual (`/debug/video/{cam_id}`)**
   - Endpoint khusus pengujian untuk melihat kotak deteksi (*bounding box*) dan ID pelacakan orang (hijau) maupun kendaraan (oranye) secara langsung di browser.

---

## 🤖 Modul AI yang Dibuat Sendiri

Sistem ini menggabungkan dua model **YOLO (`best.pt`)** yang dilatih khusus untuk kebutuhan pemantauan CCTV jalan raya/ruang publik:

### 1. AI Deteksi Orang (`database/ai-person/best.pt`)
- Dijalankan oleh modul `PersonWorker` di `backend/backend.py` (diadaptasi dari `frontend/person_detector.py`).
- Menggunakan **Ultralytics YOLO** dengan pelacakan **ByteTrack** (`bytetrack.yaml`) agar setiap orang mendapatkan `tracking_id` unik sehingga tidak dihitung berulang-ulang selama masih berada di frame.
- Tersedia opsi `FILTER_RIDERS` untuk menyaring pengendara sepeda/motor agar yang dihitung fokus pada pejalan kaki.
- Setiap orang baru yang terdeteksi otomatis disimpan fotonya (*close-up* & *full frame*) ke folder `archive/images/` dan dicatat ke `archive/log_pejalan_kaki.csv` serta database.

### 2. AI Deteksi & Pelacakan Kendaraan (`database/ai-kendaraan/best.pt`)
- Dijalankan oleh modul `VehicleWorker` & `VehicleTracker` di `backend/backend.py` (diadaptasi dari `database/ai-kendaraan/detector.py` dan `tracker.py`).
- Mengenali 6 kelas kendaraan: `car`, `motorcycle`, `bus`, `truck`, `van`, dan `bicycle`.
- Menggunakan pelacakan berbasis jarak titik tengah (*centroid tracking*) antar frame untuk memberi `tracking_id` unik pada tiap kendaraan.
- Terhubung dengan **`StoppedVehicleZoneMonitor`** yang membaca konfigurasi poligon di `backend/zones/cam-XX.json` (menggunakan `cv2.pointPolygonTest`) untuk memberi peringatan dan mengambil foto jika ada kendaraan yang berhenti melebihi batas waktu di zona terlarang/tertentu.

---

## 🧩 Arsitektur & Teknologi yang Digunakan

### 1. Frontend (Tampilan Web)
Berada di folder `frontend/`:
- **HTML5 (`index.html`)** — Struktur dashboard responsif dengan sidebar navigasi, grid 6 kamera, panel alert, grafik donat, tabel aktivitas, dan halaman pengaturan.
- **CSS3 (`style.css`)** — Tampilan antarmuka modern (*dark monitoring theme*), layout responsif, dan animasi notifikasi *toast*.
- **JavaScript Vanilla (`dashboard.js`)** — Mengambil data dari API (`/api/dashboard` dan `/api/activities`) secara otomatis setiap 5 detik, merender statistik & grafik, mengelola filter/paginasi log, serta memutar video stream.
- **HLS.js (`hls.js`)** — Library pemutar video streaming HLS (`.m3u8`) di browser.

### 2. Backend (Server, API, & Orkestrasi AI)
Berada di folder `backend/`:
- **Python 3.12** — Bahasa pemrograman utama backend dan AI.
- **FastAPI** — Web framework utama untuk REST API, manajemen siklus hidup aplikasi (`lifespan`), CORS, serta penyajian halaman web & file statis.
- **Uvicorn** — ASGI web server untuk menjalankan aplikasi FastAPI.
- **Jinja2** — Merender `frontend/index.html` dengan dukungan tag template `url_for`.
- **HTTPX** — Proxy streaming HLS asinkron (`/stream/{path}`) antara server sumber CCTV dan browser.
- **Ultralytics YOLO, PyTorch, OpenCV (`cv2`), & NumPy** — Menjalankan inferensi AI, pembacaan video (`CameraStream` tunggal per kamera agar hemat CPU/bandwidth), pemotongan gambar deteksi, dan analisis zona poligon.
- **python-dotenv** — Memuat konfigurasi kamera, model, dan kredensial database dari file `.env`.
- **Threading & `collections.deque`** — Menjalankan pembacaan stream, AI orang, AI kendaraan, dan snapshot berkala secara paralel di *background*.

### 3. Database (Penyimpanan Data)
Berada di folder `database/`:
- **PostgreSQL** dengan driver **`psycopg2-binary`** (`ThreadedConnectionPool`).
- Skema didefinisikan di `database/schema.sql` dan didokumentasikan di `database/README.md`, terdiri dari **7 tabel utama**:
  1. `cameras` *(Master)* — Data kamera CCTV, lokasi, URL stream, dan status aktif AI.
  2. `monitoring_sessions` *(Transaksi)* — Catatan sesi pemantauan (`UUID`), waktu mulai (`started_at`), dan waktu selesai (`ended_at`).
  3. `vehicle_detections` *(Transaksi)* — Riwayat deteksi kendaraan unik per `(camera_id, session_id, tracking_id)`, kelas kendaraan, dan *confidence*.
  4. `person_detections` *(Transaksi)* — Riwayat deteksi orang unik per `(camera_id, session_id, tracking_id)` dan *confidence*.
  5. `detection_images` *(Transaksi/Detail)* — Lokasi file foto hasil tangkapan (`closeup` / `full`) yang terhubung ke deteksi kendaraan atau orang.
  6. `alerts` *(Transaksi)* — Peringatan sistem (kamera offline, kepadatan tinggi, kendaraan berhenti di zona) beserta status penyelesaiannya (`resolved_at`).
  7. `monitoring_snapshots` *(Transaksi)* — Pencatatan jumlah orang dan kendaraan secara berkala selama monitoring berlangsung.
- **Mode Fallback In-Memory**: Jika PostgreSQL belum dijalankan atau tidak terhubung, backend tetap bisa berjalan menggunakan penyimpanan memori sementara (`deque`).

---

## 📁 Struktur Folder Project

```text
cctv-monitoring/
├── backend/
│   ├── backend.py            # Server utama FastAPI + integrasi AI, HLS Proxy, & PostgreSQL
│   ├── select_zone.py        # Tool interaktif untuk menentukan zona poligon kamera
│   ├── requirements.txt      # Daftar library Python yang dibutuhkan
│   └── zones/                # File konfigurasi zona per kamera (cam-01.json, dll.)
├── database/
│   ├── schema.sql            # Skrip SQL pembuatan 7 tabel, relasi, constraint, & index
│   ├── README.md             # Kamus data dan dokumentasi query SQL
│   ├── .env                  # Konfigurasi koneksi PostgreSQL & variabel lingkungan
│   ├── ai-kendaraan/         # Model & modul deteksi kendaraan (best.pt, detector.py, tracker.py)
│   └── ai-person/            # Model deteksi orang (best.pt)
├── frontend/
│   ├── index.html            # Halaman utama web dashboard
│   ├── style.css             # Desain tampilan dashboard
│   └── dashboard.js          # Logika UI, polling API, grafik, notifikasi, & HLS player
└── README.md                 # Dokumentasi utama project
```

---

## 🚀 Cara Menjalankan Sistem

1. **Siapkan Database PostgreSQL**
   - Buat database di PostgreSQL (sesuai `DB_NAME` di file `.env`), lalu jalankan skrip `database/schema.sql` untuk membuat seluruh tabel.

2. **Install Dependensi Python**
   ```bash
   pip install -r backend/requirements.txt
   ```

3. **Atur Environment (`.env`)**
   - Sesuaikan kredensial database (`DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`), path model AI (`PERSON_MODEL`, `VEHICLE_MODEL_PATH`), dan URL stream CCTV (`CCTV_1` s.d. `CCTV_6`).

4. **(Opsional) Atur Zona Kamera**
   ```bash
   python backend/select_zone.py
   ```

5. **Jalankan Server Backend & Web**
   ```bash
   python backend/backend.py
   ```
   Buka browser dan akses **`http://127.0.0.1:5000`**.
