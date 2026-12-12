# Sistem Absensi Kegiatan Kampus — Variasi QR Dinamis (Polyglot Persistence)

Backend RESTful API untuk pengelolaan absensi kegiatan kampus khusus mahasiswa dengan arsitektur **Polyglot Persistence** (**MySQL `db_absenqr_sql`** + **MongoDB `db_absenqr_nosql`**) yang dijembatani satu API **FastAPI**. Verifikasi kehadiran menggunakan **token QR dinamis (30 detik)**, **GPS geofence**, dan **`device_hash`** unik per sesi untuk mencegah titip absen.

---

## Arsitektur & Alur Singkat

- **MySQL (`db_absenqr_sql` — 8 Tabel 3NF):** `users`, `faculties`, `study_programs`, `students`, `organizers`, `events`, `event_sessions` (menyimpan lokasi geofence sementara & jadwal otomatis), dan `event_participants`.
- **MongoDB (`db_absenqr_nosql` — 3 Collection + `$jsonSchema`):** `qr_tokens` (hash SHA-256 + **TTL index** kedaluwarsa otomatis), `attendances` (GeoJSON `2dsphere` + **partial unique index** `device_hash` per sesi), dan `verification_logs` (**TTL index** 90 hari).
- **Alur Utama:** Admin siapkan master → Panitia buat kegiatan (`published`) + sesi (lokasi & jadwal otomatis) → Mahasiswa daftar mandiri → Panitia terbitkan QR 30 detik (`POST /sessions/{id}/qr`) → Mahasiswa check-in (`POST /sessions/{id}/checkin` kirim `qr_token`, GPS, `device_hash`) → Selesai event otomatis hapus koordinat lokasi (`NULL`) & tandai `absent`.

---

## Panduan Cepat Menjalankan

1. **Siapkan `.env`:** Salin `api/.env.example` menjadi `api/.env` dan isi `JWT_SECRET` minimal 32 karakter.
2. **Pasang Database:**
   - Eksekusi `database/init_sql.sql` di DBeaver/MySQL (`127.0.0.1:3306`, user `root`).
   - Jalankan di terminal folder `absensi_qr`: `mongosh --file database/init_nosql.js`.
3. **Jalankan API:**
   ```powershell
   cd api
   python -m pip install -r requirements.txt
   python -m uvicorn app.main:app --port 8000 --reload
   ```
4. **Uji di Bruno:** Buka `bruno_collection/`, pilih environment **`local`**, lalu jalankan berurutan `01_health` s.d. `25_delete_empty_event` (jalankan `14` → `17` dalam 30 detik).

*Akun seed (`password123`): `admin@kampus.ac.id`, `bem@kampus.ac.id`, `made@student.kampus.ac.id`, `komang@student.kampus.ac.id`.*
