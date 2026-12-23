# KAMUS DATABASE
## CCTV Monitoring System – Vehicle Detection & Person Detection

### 1. Deskripsi Database

Database `cctv_monitoring_db` merupakan basis data yang digunakan untuk mendukung sistem CCTV Monitoring yang mengintegrasikan teknologi Artificial Intelligence (AI) untuk mendeteksi kendaraan dan manusia.

Database ini terdiri dari tujuh tabel utama yang digunakan untuk menyimpan informasi kamera, sesi monitoring, hasil deteksi kendaraan, hasil deteksi manusia, gambar hasil deteksi, peringatan, serta riwayat jumlah objek yang terdeteksi.

### 2. Klasifikasi Tabel

| No. | Nama Tabel | Kategori | Fungsi |
|---|---|---|---|
| 1 | cameras | Master | Menyimpan data utama kamera CCTV |
| 2 | monitoring_sessions | Transaksi | Mencatat sesi monitoring kamera |
| 3 | vehicle_detections | Transaksi | Menyimpan hasil deteksi kendaraan |
| 4 | person_detections | Transaksi | Menyimpan hasil deteksi manusia |
| 5 | detection_images | Transaksi/Detail | Menyimpan informasi gambar hasil deteksi |
| 6 | alerts | Transaksi | Menyimpan informasi peringatan |
| 7 | monitoring_snapshots | Transaksi | Menyimpan catatan jumlah objek secara berkala |

**Kesimpulan klasifikasi:**
- Tabel master: 1 tabel.
- Tabel transaksi: 5 tabel.
- Tabel transaksi/detail: 1 tabel.

`detection_images` termasuk tabel detail karena menyimpan dokumentasi yang berkaitan dengan transaksi deteksi.

---

### 3. Kamus Data (Data Dictionary)

#### 3.1 Tabel `cameras`

**Kategori:** Master

**Deskripsi:** Menyimpan informasi kamera CCTV yang digunakan dalam sistem monitoring, termasuk lokasi, alamat streaming, dan konfigurasi penggunaan AI.

| Nama Kolom | Tipe Data | Key | Keterangan |
|---|---|---|---|
| id | INTEGER | PK | Identitas unik kamera |
| name | VARCHAR(100) | - | Nama kamera |
| location | TEXT | - | Lokasi pemasangan kamera |
| stream_url | TEXT | - | Alamat streaming CCTV |
| is_active | BOOLEAN | - | Status aktif kamera |
| vehicle_ai_enabled | BOOLEAN | - | Status penggunaan AI kendaraan |
| person_ai_enabled | BOOLEAN | - | Status penggunaan AI manusia |
| created_at | TIMESTAMP | - | Waktu data kamera dibuat |

#### 3.2 Tabel `monitoring_sessions`

**Kategori:** Transaksi

**Deskripsi:** Mencatat sesi pemantauan CCTV, termasuk waktu dimulainya dan berakhirnya monitoring.

| Nama Kolom | Tipe Data | Key | Keterangan |
|---|---|---|---|
| id | UUID | PK | Identitas unik sesi monitoring |
| camera_id | INTEGER | FK | Referensi ke kamera |
| started_at | TIMESTAMP | - | Waktu monitoring dimulai |
| ended_at | TIMESTAMP | - | Waktu monitoring berakhir |

#### 3.3 Tabel `vehicle_detections`

**Kategori:** Transaksi

**Deskripsi:** Menyimpan hasil deteksi kendaraan yang dilakukan oleh modul AI kendaraan.

| Nama Kolom | Tipe Data | Key | Keterangan |
|---|---|---|---|
| id | BIGINT | PK | Identitas unik data deteksi |
| camera_id | INTEGER | FK | Referensi ke kamera |
| session_id | UUID | FK | Referensi ke sesi monitoring |
| tracking_id | INTEGER | - | Identitas pelacakan kendaraan |
| vehicle_class | VARCHAR(50) | - | Kelas atau jenis kendaraan |
| confidence | NUMERIC(5,4) | - | Nilai tingkat keyakinan deteksi |
| detected_at | TIMESTAMP | - | Waktu kendaraan terdeteksi |

#### 3.4 Tabel `person_detections`

**Kategori:** Transaksi

**Deskripsi:** Menyimpan hasil deteksi manusia yang dilakukan oleh modul AI manusia.

| Nama Kolom | Tipe Data | Key | Keterangan |
|---|---|---|---|
| id | BIGINT | PK | Identitas unik data deteksi |
| camera_id | INTEGER | FK | Referensi ke kamera |
| session_id | UUID | FK | Referensi ke sesi monitoring |
| tracking_id | INTEGER | - | Identitas pelacakan manusia |
| confidence | NUMERIC(5,4) | - | Nilai tingkat keyakinan deteksi |
| detected_at | TIMESTAMP | - | Waktu manusia terdeteksi |

#### 3.5 Tabel `detection_images`

**Kategori:** Transaksi/Detail

**Deskripsi:** Menyimpan informasi lokasi file gambar yang dihasilkan dari proses deteksi kendaraan maupun manusia.

| Nama Kolom | Tipe Data | Key | Keterangan |
|---|---|---|---|
| id | BIGINT | PK | Identitas unik gambar |
| vehicle_detection_id | BIGINT | FK | Referensi ke deteksi kendaraan, dapat NULL |
| person_detection_id | BIGINT | FK | Referensi ke deteksi manusia, dapat NULL |
| image_path | TEXT | - | Lokasi penyimpanan file gambar |
| image_type | VARCHAR(30) | - | Jenis gambar hasil deteksi |
| created_at | TIMESTAMP | - | Waktu gambar disimpan |

**Ketentuan:** Salah satu dari `vehicle_detection_id` atau `person_detection_id` harus terisi. Keduanya tidak boleh terisi sekaligus maupun sama-sama kosong.

#### 3.6 Tabel `alerts`

**Kategori:** Transaksi

**Deskripsi:** Menyimpan informasi peringatan yang dihasilkan berdasarkan aktivitas monitoring dan hasil deteksi AI.

| Nama Kolom | Tipe Data | Key | Keterangan |
|---|---|---|---|
| id | BIGINT | PK | Identitas unik alert |
| camera_id | INTEGER | FK | Referensi ke kamera |
| session_id | UUID | FK | Referensi ke sesi monitoring, dapat NULL |
| detection_type | VARCHAR(20) | - | Jenis deteksi: vehicle, person, atau combined |
| alert_type | VARCHAR(50) | - | Jenis peringatan |
| severity | VARCHAR(20) | - | Tingkat peringatan: info, warning, critical |
| vehicle_count | INTEGER | - | Jumlah kendaraan terkait alert |
| person_count | INTEGER | - | Jumlah manusia terkait alert |
| message | TEXT | - | Isi pesan peringatan |
| created_at | TIMESTAMP | - | Waktu alert dibuat |
| resolved_at | TIMESTAMP | - | Waktu alert diselesaikan |

#### 3.7 Tabel `monitoring_snapshots`

**Kategori:** Transaksi

**Deskripsi:** Menyimpan catatan jumlah kendaraan dan manusia pada waktu tertentu selama proses monitoring.

| Nama Kolom | Tipe Data | Key | Keterangan |
|---|---|---|---|
| id | BIGINT | PK | Identitas unik snapshot |
| camera_id | INTEGER | FK | Referensi ke kamera |
| session_id | UUID | FK | Referensi ke sesi monitoring |
| vehicle_count | INTEGER | - | Jumlah kendaraan pada saat pencatatan |
| person_count | INTEGER | - | Jumlah manusia pada saat pencatatan |
| recorded_at | TIMESTAMP | - | Waktu snapshot dicatat |

---

### 4. Primary Key dan Foreign Key

| Tabel | Primary Key | Foreign Key |
|---|---|---|
| cameras | id | - |
| monitoring_sessions | id | camera_id → cameras.id |
| vehicle_detections | id | camera_id → cameras.id; (session_id, camera_id) → monitoring_sessions.(id, camera_id) |
| person_detections | id | camera_id → cameras.id; (session_id, camera_id) → monitoring_sessions.(id, camera_id) |
| detection_images | id | vehicle_detection_id → vehicle_detections.id; person_detection_id → person_detections.id |
| alerts | id | camera_id → cameras.id; (session_id, camera_id) → monitoring_sessions.(id, camera_id) |
| monitoring_snapshots | id | camera_id → cameras.id; (session_id, camera_id) → monitoring_sessions.(id, camera_id) |

**Catatan:** Foreign key gabungan `(session_id, camera_id)` digunakan untuk memastikan data deteksi, alert, dan snapshot terhubung dengan sesi monitoring pada kamera yang benar.

---

### 5. Relasi Antar Tabel

| Tabel Utama | Tabel Relasi | Jenis Relasi |
|---|---|---|
| cameras | monitoring_sessions | One-to-Many |
| cameras | vehicle_detections | One-to-Many |
| cameras | person_detections | One-to-Many |
| cameras | alerts | One-to-Many |
| cameras | monitoring_snapshots | One-to-Many |
| monitoring_sessions | vehicle_detections | One-to-Many |
| monitoring_sessions | person_detections | One-to-Many |
| monitoring_sessions | alerts | One-to-Many |
| monitoring_sessions | monitoring_snapshots | One-to-Many |
| vehicle_detections | detection_images | One-to-Many |
| person_detections | detection_images | One-to-Many |

---

### 6. Query SQL Setiap Tabel

#### 6.1 Menampilkan seluruh data kamera

```sql
SELECT
    id,
    name,
    location,
    stream_url,
    is_active,
    vehicle_ai_enabled,
    person_ai_enabled,
    created_at
FROM cameras
ORDER BY id;
```

#### 6.2 Menampilkan riwayat sesi monitoring

```sql
SELECT
    ms.id AS session_id,
    c.name AS nama_kamera,
    ms.started_at,
    ms.ended_at
FROM monitoring_sessions ms
JOIN cameras c ON ms.camera_id = c.id
ORDER BY ms.started_at DESC;
```

#### 6.3 Menampilkan hasil deteksi kendaraan

```sql
SELECT
    vd.id,
    c.name AS nama_kamera,
    vd.tracking_id,
    vd.vehicle_class,
    vd.confidence,
    vd.detected_at
FROM vehicle_detections vd
JOIN cameras c ON vd.camera_id = c.id
ORDER BY vd.detected_at DESC;
```

#### 6.4 Menampilkan hasil deteksi manusia

```sql
SELECT
    pd.id,
    c.name AS nama_kamera,
    pd.tracking_id,
    pd.confidence,
    pd.detected_at
FROM person_detections pd
JOIN cameras c ON pd.camera_id = c.id
ORDER BY pd.detected_at DESC;
```

#### 6.5 Menampilkan informasi gambar hasil deteksi

```sql
SELECT
    di.id,
    di.image_path,
    di.image_type,
    vd.vehicle_class,
    pd.tracking_id AS person_tracking_id,
    di.created_at
FROM detection_images di
LEFT JOIN vehicle_detections vd
    ON di.vehicle_detection_id = vd.id
LEFT JOIN person_detections pd
    ON di.person_detection_id = pd.id
ORDER BY di.created_at DESC;
```

#### 6.6 Menampilkan data alert

```sql
SELECT
    a.id,
    c.name AS nama_kamera,
    a.detection_type,
    a.alert_type,
    a.severity,
    a.vehicle_count,
    a.person_count,
    a.message,
    a.created_at,
    a.resolved_at
FROM alerts a
JOIN cameras c ON a.camera_id = c.id
ORDER BY a.created_at DESC;
```

#### 6.7 Menampilkan riwayat monitoring snapshot

```sql
SELECT
    s.id,
    c.name AS nama_kamera,
    s.vehicle_count,
    s.person_count,
    s.recorded_at
FROM monitoring_snapshots s
JOIN cameras c ON s.camera_id = c.id
ORDER BY s.recorded_at DESC;
```

---

### 7. Query Rekapitulasi dan Dashboard

#### 7.1 Menghitung jumlah kamera aktif

```sql
SELECT COUNT(*) AS total_kamera_aktif
FROM cameras
WHERE is_active = TRUE;
```

Rumus:

`Total kamera aktif = COUNT(id) dengan is_active = TRUE`

#### 7.2 Menghitung total deteksi kendaraan berdasarkan kelas

```sql
SELECT
    vehicle_class,
    COUNT(*) AS total_deteksi
FROM vehicle_detections
GROUP BY vehicle_class
ORDER BY total_deteksi DESC;
```

Rumus:

`Total deteksi kendaraan per kelas = COUNT(id) GROUP BY vehicle_class`

#### 7.3 Menghitung total deteksi manusia per kamera

```sql
SELECT
    c.id,
    c.name AS nama_kamera,
    COUNT(pd.id) AS total_deteksi_manusia
FROM cameras c
LEFT JOIN person_detections pd
    ON c.id = pd.camera_id
GROUP BY c.id, c.name
ORDER BY total_deteksi_manusia DESC;
```

Rumus:

`Total deteksi manusia per kamera = COUNT(person_detections.id) GROUP BY camera_id`

#### 7.4 Menampilkan jumlah kendaraan dan manusia per kamera

```sql
SELECT
    c.id,
    c.name AS nama_kamera,
    (
        SELECT COUNT(*)
        FROM vehicle_detections vd
        WHERE vd.camera_id = c.id
    ) AS total_kendaraan,
    (
        SELECT COUNT(*)
        FROM person_detections pd
        WHERE pd.camera_id = c.id
    ) AS total_manusia
FROM cameras c
ORDER BY c.id;
```

Query menggunakan subquery terpisah agar jumlah kendaraan dan manusia tidak terduplikasi akibat penggabungan dua tabel deteksi.

#### 7.5 Menghitung alert berdasarkan tingkat keparahan

```sql
SELECT
    severity,
    COUNT(*) AS total_alert
FROM alerts
GROUP BY severity;
```

#### 7.6 Menghitung alert yang belum diselesaikan

```sql
SELECT COUNT(*) AS total_alert_aktif
FROM alerts
WHERE resolved_at IS NULL;
```

Rumus:

`Total alert aktif = COUNT(id) dengan resolved_at IS NULL`

#### 7.7 Menghitung rata-rata confidence deteksi kendaraan

```sql
SELECT
    AVG(confidence) AS rata_rata_confidence
FROM vehicle_detections;
```

Rumus:

`Rata-rata confidence = SUM(confidence) / COUNT(confidence)`

#### 7.8 Menghitung rata-rata confidence deteksi manusia

```sql
SELECT
    AVG(confidence) AS rata_rata_confidence
FROM person_detections;
```

#### 7.9 Menampilkan jumlah deteksi berdasarkan tanggal

```sql
SELECT
    DATE(detected_at) AS tanggal,
    'Kendaraan' AS jenis_deteksi,
    COUNT(*) AS total_deteksi
FROM vehicle_detections
GROUP BY DATE(detected_at)

UNION ALL

SELECT
    DATE(detected_at) AS tanggal,
    'Manusia' AS jenis_deteksi,
    COUNT(*) AS total_deteksi
FROM person_detections
GROUP BY DATE(detected_at)

ORDER BY tanggal;
```

#### 7.10 Menghitung total kendaraan dan manusia dari snapshot

```sql
SELECT
    COALESCE(SUM(vehicle_count), 0) AS total_kendaraan_snapshot,
    COALESCE(SUM(person_count), 0) AS total_manusia_snapshot
FROM monitoring_snapshots;
```

**Catatan:** Hasil query ini merupakan akumulasi nilai snapshot, bukan jumlah objek unik. Objek yang sama dapat tercatat kembali pada snapshot berikutnya.

---

### 8. Rumus Perhitungan Database

| No. | Informasi | Rumus |
|---|---|---|
| 1 | Total kamera aktif | COUNT(id) WHERE is_active = TRUE |
| 2 | Total sesi monitoring | COUNT(id) FROM monitoring_sessions |
| 3 | Total deteksi kendaraan | COUNT(id) FROM vehicle_detections |
| 4 | Total deteksi manusia | COUNT(id) FROM person_detections |
| 5 | Total alert | COUNT(id) FROM alerts |
| 6 | Total alert aktif | COUNT(id) WHERE resolved_at IS NULL |
| 7 | Rata-rata confidence kendaraan | AVG(confidence) |
| 8 | Rata-rata confidence manusia | AVG(confidence) |
| 9 | Total kendaraan per kelas | COUNT(id) GROUP BY vehicle_class |
| 10 | Total deteksi per kamera | COUNT(id) GROUP BY camera_id |

**Catatan perhitungan:** Jumlah data deteksi merupakan jumlah catatan deteksi, bukan otomatis jumlah objek unik. Jika ingin menghitung objek unik, gunakan kombinasi `camera_id`, `session_id`, dan `tracking_id`.

---

### 9. Alur Penggunaan Database

1. Data kamera disimpan pada tabel `cameras`.
2. Ketika monitoring dimulai, sistem membuat catatan pada `monitoring_sessions`.
3. Modul AI kendaraan menyimpan hasil deteksi pada `vehicle_detections`.
4. Modul AI manusia menyimpan hasil deteksi pada `person_detections`.
5. Gambar hasil deteksi dicatat pada `detection_images`.
6. Sistem menyimpan peringatan pada `alerts`.
7. Jumlah objek yang terdeteksi secara berkala dicatat pada `monitoring_snapshots`.

Data tersebut selanjutnya dapat digunakan oleh backend untuk menyediakan informasi kepada frontend, seperti tampilan CCTV, jumlah deteksi, riwayat monitoring, grafik, dan notifikasi peringatan.

---

### 10. Struktur File Database di GitHub

```text
database/
├── schema.sql
└── README.md
```

Keterangan:
- `schema.sql`: berisi perintah SQL untuk membuat tabel, primary key, foreign key, constraint, dan index.
- `README.md`: berisi dokumentasi struktur tabel, klasifikasi, relasi, fungsi kolom, serta contoh query dan rumus perhitungan.

### 11. Penutup

Database CCTV Monitoring System dirancang untuk mengintegrasikan penyimpanan data dari dua modul kecerdasan buatan, yaitu deteksi kendaraan dan deteksi manusia. Dengan adanya pemisahan tabel master dan transaksi, data kamera dapat dikelola sebagai data referensi utama, sedangkan aktivitas monitoring, hasil deteksi, gambar, alert, dan snapshot disimpan sebagai data transaksi.

Dokumentasi ini menjadi acuan dalam pengembangan backend, integrasi AI, pengelolaan database, dan penyajian informasi pada website monitoring CCTV.
