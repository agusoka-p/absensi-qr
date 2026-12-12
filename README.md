# Sistem Absensi Kegiatan Kampus — Variasi QR Dinamis (Polyglot Persistence)

Backend RESTful API untuk pengelolaan absensi kegiatan kampus (seminar, workshop, kuliah umum, rapat organisasi, PKKMB) khusus mahasiswa. Sistem menggunakan arsitektur **Polyglot Persistence** (gabungan **MySQL** dan **MongoDB** yang dijembatani satu API **FastAPI**), dengan verifikasi kehadiran berbasis **token QR dinamis (30 detik)**, **GPS geofence**, dan **`device_hash` unik per sesi** untuk mencegah titip absen (tanpa foto selfie dan tanpa pemrosesan gambar). Zona waktu operasional menggunakan **WITA (Asia/Makassar)**, sedangkan seluruh stempel waktu di basis data disimpan dalam **UTC**.

---

## Arsitektur & Database

```mermaid
flowchart LR
    Bruno["Klien / Bruno (QR + GPS + device_hash)"] --> API["RESTful API FastAPI (Single Gateway)"]
    API --> MySQL["MySQL: db_absenqr_sql (8 Tabel Master & Jadwal)"]
    API --> Mongo["MongoDB: db_absenqr_nosql (3 Collection QR, Absensi & Log)"]
```

- **MySQL (`db_absenqr_sql` — 8 Tabel 3NF):** `users`, `faculties`, `study_programs`, `students`, `organizers`, `events`, `event_sessions` (menyimpan lokasi geofence sementara & jadwal check-in/check-out), dan `event_participants`. Dilengkapi 2 trigger cek peran (`trg_students_check_role`, `trg_organizers_check_role`) dan `CHECK` constraint jadwal/koordinat.

  ```mermaid
  erDiagram
      users ||--o| students : is_student
      users ||--o| organizers : is_organizer
      faculties ||--o{ study_programs : has
      study_programs ||--o{ students : enrolls
      users ||--o{ events : organizes
      events ||--o{ event_sessions : has
      events ||--o{ event_participants : registers
      students ||--o{ event_participants : participates_in

      users {
          bigint id PK
          varchar full_name
          varchar email UK
          varchar password_hash
          enum role
          enum status
          datetime created_at
          datetime updated_at
      }
      faculties {
          int id PK
          varchar code UK
          varchar name UK
          datetime created_at
          datetime updated_at
      }
      study_programs {
          int id PK
          int faculty_id FK
          varchar code UK
          varchar name
          datetime created_at
          datetime updated_at
      }
      students {
          bigint user_id PK,FK
          varchar nim UK
          int study_program_id FK
          tinyint semester
          smallint entry_year
          varchar phone
          datetime created_at
          datetime updated_at
      }
      organizers {
          bigint user_id PK,FK
          varchar organization_name
          enum organization_type
          varchar phone
          datetime created_at
          datetime updated_at
      }
      events {
          bigint id PK
          varchar title
          text description
          bigint organizer_id FK
          enum status
          datetime created_at
          datetime updated_at
      }
      event_sessions {
          bigint id PK
          bigint event_id FK
          varchar title
          varchar location_name
          decimal latitude
          decimal longitude
          int radius_m
          datetime checkin_open_at
          datetime late_after
          datetime checkin_close_at
          datetime checkout_open_at
          datetime checkout_close_at
          enum status
          boolean is_finalized
          datetime created_at
          datetime updated_at
      }
      event_participants {
          bigint event_id PK,FK
          bigint student_id PK,FK
          datetime registered_at
      }
  ```

- **MongoDB (`db_absenqr_nosql` — 3 Collection + `$jsonSchema`):**
  - `qr_tokens` — menyimpan hash **SHA-256** token QR dinamis per sesi dengan **TTL index** hapus otomatis saat masa berlaku habis (default 30 detik).
  - `attendances` — menyimpan catatan kehadiran per sesi per mahasiswa (`present`, `late`, `excused`, `absent`), lokasi GeoJSON `2dsphere`, **partial unique index** `device_hash` per sesi (anti-titip absen), dan koreksi manual.
  - `verification_logs` — log seluruh percobaan check-in (berhasil maupun gagal) dengan **TTL index** hapus otomatis setelah 90 hari.

---

## Alur Utama Sistem

```mermaid
flowchart TD
    A["Admin siapkan akun & data fakultas/prodi"] --> B["Panitia buat kegiatan & sesi (lokasi + jadwal)"]
    B --> C["Mahasiswa daftar mandiri ke kegiatan"]
    C --> D["Jam check-in tiba (sesi terbuka otomatis)"]
    D --> E["Panitia terbitkan QR dinamis (berlaku 30 detik)"]
    E --> F["Mahasiswa di lokasi scan QR, kirim GPS & device_hash"]
    F --> G{"QR valid, dalam radius GPS & perangkat belum dipakai?"}
    G -- "Ya" --> H["Catat hadir / terlambat (+ check-out opsional)"]
    G -- "Tidak" --> I["Tolak & catat log gagal (koreksi manual panitia jika perlu)"]
    H --> J["Event selesai: auto-absent, hapus titik lokasi & rekap laporan"]
    I --> J
```

1. **Persiapan Master:** Admin menyiapkan data fakultas, program studi, dan akun pengguna (`admin`, `organizer`, `student`).
2. **Pembuatan Kegiatan & Sesi (Panitia):** Panitia membuat kegiatan (`draft` → `published`), lalu menambahkan satu atau lebih sesi absensi dengan mengisi langsung nama lokasi, titik GPS, radius geofence, jadwal check-in (`checkin_open_at`, `late_after`, `checkin_close_at`), serta jadwal check-out opsional.
3. **Pendaftaran Mandiri:** Mahasiswa mendaftar mandiri pada kegiatan berstatus `published` dengan kapasitas mengikuti jumlah total mahasiswa aktif di kampus.
4. **Penerbitan QR Dinamis & Check-in di Lokasi (Otomatis Sesuai Jadwal):** Sesi terbuka **otomatis** saat waktu server berada di rentang jadwal check-in. Panitia menerbitkan token QR dinamis berumur 30 detik (`POST /sessions/{id}/qr`), lalu mahasiswa memindai QR dan mengirim `qr_token`, koordinat GPS, serta `device_hash`:
   - Server memvalidasi peserta, jadwal sesi, dan jarak Haversine (`<= radius_m`).
   - Server mencocokkan hash SHA-256 `qr_token` terhadap dokumen aktif di `qr_tokens` (belum kedaluwarsa).
   - MongoDB menegakkan **partial unique index** `(session_id, device_hash)` sehingga satu perangkat tidak dapat dipakai ulang oleh mahasiswa lain pada sesi yang sama (`409`).
5. **Check-out & Koreksi Manual:** Jika sesi memiliki jadwal check-out, mahasiswa melakukan check-out pada rentang waktunya. Untuk kendala lapangan atau izin sakit (mahasiswa menghubungi panitia via WhatsApp), panitia dapat langsung melakukan koreksi manual (`excused` wajib disertai catatan alasan dan ID pencatat).
6. **Penyelesaian Event & Laporan:** Saat event ditandai `completed` (atau sesi melewati batas akhir saat laporan dibuka), sistem otomatis menandai `absent` bagi peserta yang tidak hadir dan menghapus koordinat lokasi geofence sesi (`NULL`).

---

## Daftar Endpoint Utama (30 Endpoint)

| Kelompok | Endpoint | Fungsi & Akses |
|---|---|---|
| **Sistem & Auth** | `GET /health`, `POST /auth/login` | Cek koneksi MySQL + MongoDB; login `email + password` → JWT |
| **Master Data (Admin)** | `GET/POST/PUT/DELETE /faculties`, `GET/POST/PUT/DELETE /study-programs`, `GET /users`, `POST /students`, `POST /organizers`, `PUT/DELETE /users/{id}` | Kelola master fakultas, prodi, mahasiswa & panitia (`admin`; `DELETE /users/{id}` ditolak `409` jika mahasiswa punya absensi di MongoDB) |
| **Kegiatan & Sesi** | `GET /events`, `GET /events/{id}`, `POST /events`, `PUT /events/{id}`, `DELETE /events/{id}`, `POST /events/{id}/sessions`, `PATCH /sessions/{id}/cancel` | Kelola event & sesi (`organizer` pemilik/`admin`; `DELETE` ditolak `409` jika sudah ada absensi di MongoDB) |
| **Peserta** | `POST /events/{id}/participants` | Pendaftaran mandiri (`student`) |
| **QR Dinamis** | `POST /sessions/{id}/qr` | Terbitkan token QR dinamis berlaku 30 detik untuk sesi aktif (`organizer` pemilik/`admin`) |
| **Absensi & Log** | `POST /sessions/{id}/checkin`, `PATCH /sessions/{id}/checkout`, `PUT /sessions/{session_id}/attendances/{student_id}`, `GET /sessions/{id}/logs` | Check-in QR + GPS + `device_hash` (`student`), check-out, koreksi manual (`organizer`/`admin`), log percobaan |
| **Laporan** | `GET /events/{id}/report`, `GET /me/attendances` | Rekap kehadiran & daftar belum absen (`organizer`/`admin`); riwayat pribadi WITA (`student`) |

---

## Panduan Instalasi & Pengujian

### 1. Prasyarat Aplikasi
- **Python 3.11+** (disarankan 3.13, centang *Add Python to PATH*)
- **MySQL 8.0+** (Laragon) & **DBeaver**
- **MongoDB Community Server** & **mongosh** *(opsional: **MongoDB Compass** untuk melihat isi dokumen secara visual)*
- **Bruno** untuk menguji API

### 2. Siapkan File Konfigurasi (`.env`)
Salin `api/.env.example` menjadi `api/.env`, lalu sesuaikan bila MySQL memakai password dan isi `JWT_SECRET` minimal 32 karakter:

```env
DATABASE_URL=mysql+pymysql://root@127.0.0.1:3306/db_absenqr_sql?charset=utf8mb4
MONGO_URI=mongodb://127.0.0.1:27017
MONGO_DB_NAME=db_absenqr_nosql
JWT_SECRET=ganti-dengan-secret-minimal-32-karakter
JWT_EXPIRE_MINUTES=120
QR_TTL_SECONDS=30
```

### 3. Pasang Database MySQL & MongoDB
1. **MySQL (`db_absenqr_sql`):** Nyalakan MySQL di Laragon, buka `database/init_sql.sql` di DBeaver pada koneksi `127.0.0.1:3306` (`root`), lalu eksekusi seluruh skrip (**`Alt + X`**).
2. **MongoDB (`db_absenqr_nosql`):** Pastikan service **MongoDB** berjalan, buka terminal di folder `absensi-qr`, lalu jalankan:
   ```powershell
   mongosh --file database/init_nosql.js
   ```
   Output akhir harus menampilkan `qr_tokens: 0`, `attendances: 4`, `verification_logs: 2`.

### 4. Jalankan Server API
Buka terminal di dalam folder `api/`, pasang dependensi, lalu jalankan Uvicorn:

```powershell
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --port 8000 --reload
```

Tunggu hingga muncul `Application startup complete` (dokumentasi interaktif tersedia di `http://127.0.0.1:8000/docs`).

### 5. Uji Menggunakan Bruno
1. Buka **Bruno** → **Open Collection** → pilih folder `bruno_collection/`.
2. Di pojok kanan atas, pilih environment **`local`** (`http://127.0.0.1:8000`).
3. Jalankan request secara berurutan dari **`01_health`** sampai **`35_admin_delete_faculty`**:
   - **`12_checkin_out_of_radius_fail`** (`400`), **`13_checkin_invalid_qr_fail`** (`400`), **`16_checkin_device_reuse_fail`** (`409`), dan **`23_delete_event_blocked`** (`409`) **memang sengaja ditolak** untuk memverifikasi validasi keamanan sistem.
   - Setelah menjalankan **`14_generate_qr`** (`201`), segera jalankan **`15_checkin_student_1_success`** (`201`), **`16_checkin_device_reuse_fail`** (`409`), dan **`17_checkin_student_2_success`** (`201`) **dalam waktu di bawah 30 detik** sebelum token QR kedaluwarsa.
   - **`26_admin_create_faculty`** s.d. **`35_admin_delete_faculty`** menguji CRUD data master penuh oleh `admin` (fakultas → prodi → mahasiswa → panitia → update → hapus bersih).
4. Untuk mengulang pengujian dari awal, jalankan ulang `database/init_sql.sql` dan `mongosh --file database/init_nosql.js`.

### Akun Seed (Password semua akun: `password123`)
- **Admin:** `admin@kampus.ac.id`
- **Organizer:** `bem@kampus.ac.id`, `hmjti@kampus.ac.id`
- **Student:** `made@student.kampus.ac.id`, `komang@student.kampus.ac.id`, `putu@student.kampus.ac.id`
