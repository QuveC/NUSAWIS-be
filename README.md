# NUSAWIS-be

Backend API NUSAWIS: **FastAPI** + **PostgreSQL** + **Redis**.

Dokumentasi per fitur ada di folder `docs/` (lokal, tidak di-commit). Daftar endpoint selalu
bisa dilihat di Swagger: `http://localhost:8000/docs`.

---

## Kebutuhan

| Software | Versi | Untuk |
|---|---|---|
| Python | 3.12+ (dites dengan 3.13) | Menjalankan backend |
| PostgreSQL | 16+ (dites dengan 17) | Database utama |
| Docker Desktop | terbaru | Menjalankan Redis |
| DBeaver (atau psql) | – | Menjalankan script di folder `sql/` |

Semua perintah di bawah dijalankan dari **folder project** (`nusawis-be`) di Command Prompt /
PowerShell Windows.

---

## Mulai Cepat (dari nol sampai jalan)

Urutannya: **Python → `.env` → PostgreSQL → Redis (Docker) → backend**. Penjelasan tiap langkah
ada di bagian 1–5 di bawah.

```bash
# 1. Python
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt

# 2. File .env, lalu buka dan isi DATABASE_URL (password postgres) & SECRET_KEY
copy .env.example .env
venv\Scripts\python -c "import secrets; print(secrets.token_urlsafe(48))"
```

3. **Database**: pastikan service `postgresql-x64-17` jalan, buat database kosong `nusawis` di
   DBeaver, lalu jalankan `sql/nusawis_schema_lengkap.sql` (buka file → Alt+X).
   Opsional data contoh: jalankan `sql/dummy_data.sql`, lalu hitung skor kualitasnya:

   ```bash
   venv\Scripts\python -c "from app.core.database import SessionLocal; from app.services.rating_service import recompute_all_quality_scores as r; print(r(SessionLocal()))"
   ```

```bash
# 4. Redis: buka Docker Desktop, tunggu "Engine running", lalu
docker compose up -d
docker exec nusawis-redis redis-cli ping      # harus PONG

# 5. Backend
venv\Scripts\fastapi dev app/main.py
```

Buka **http://localhost:8000/docs**, login dengan `dummy01@nusawis.example.com` / `Rahasia#123`.

Hari berikutnya cukup lihat [Ringkasan Harian](#ringkasan-harian).

---

## 1. Siapkan Python

```bash
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

Setelah `activate`, awal baris terminal berubah jadi `(venv)`. Setiap buka terminal baru,
jalankan `venv\Scripts\activate` lagi (atau panggil langsung `venv\Scripts\python ...`).

---

## 2. Siapkan Database PostgreSQL

1. Pastikan PostgreSQL berjalan (Windows: service **postgresql-x64-17** di *Services*).
2. Buat database kosong bernama `nusawis` (DBeaver: klik kanan *Databases* → *Create New
   Database*), lalu buat tabel-tabelnya sesuai rancangan tim (SDD).
3. Minta folder **`sql/`** ke penanggung jawab database. Folder ini sengaja **tidak ada di
   repo** (`.gitignore`) supaya struktur & data database tidak bocor. Jangan di-commit.
   Database baru: cukup jalankan `sql/nusawis_schema_lengkap.sql`. Database yang sudah ada:
   jalankan script perubahan di DBeaver (buka file → **Execute SQL Script / Alt+X**):

   | Urutan | Script | Wajib? |
   |---|---|---|
   | 1 | `sql/semua_perubahan_schema.sql` | **Wajib.** Berisi semua perubahan `sql/001`–`005` + index. Aman diulang |
   | 2 | `sql/006_itineraries.sql` | **Wajib.** Tabel itinerary & jadwal. Cek kolom dulu kalau tabelnya sudah ada (query di awal script) |
   | 3 | `sql/007_pengelola.sql` | **Wajib.** Penugasan Pengelola & log pengunjung + index |
   | 4 | `sql/008_admin_usaha_stats.sql` | **Wajib.** Soft delete wisata, data dasar, produk & foto usaha, log anonim, audit |
   | 5 | `sql/010_itinerary_cerdas.sql` | **Wajib**, juga untuk database baru. Kolom itinerary cerdas & tipe kolom itinerary. Tanpa ini fitur itinerary error 500 |
   | 6 | `sql/dummy_data.sql` | Opsional. Data contoh: 50 wisata, 12 akun, rating, favorit, usaha |

4. Kalau menjalankan data dummy, hitung skor kualitas fuzzy-nya (sekali saja):

   ```bash
   venv\Scripts\python -c "from app.core.database import SessionLocal; from app.services.rating_service import recompute_all_quality_scores as r; print(r(SessionLocal()))"
   ```

**Akun dummy** (password semua `Rahasia#123`):

| Email | Role |
|---|---|
| `dummy01@nusawis.example.com` … `dummy10@nusawis.example.com` | USER |
| `pengelola@nusawis.example.com` | PENGELOLA |
| `admin@nusawis.example.com` | ADMIN |

> Perubahan struktur tabel **tidak** memakai Alembic, tapi script bernomor di folder `sql/`
> (`001_...`, `002_...`). Perubahan baru = script dengan nomor berikutnya. Semua file database
> (`sql/`, `*.sql`, `alembic/`, `*.db`) ada di `.gitignore`.

---

## 3. Jalankan Redis dengan Docker

Redis dipakai untuk login (batas percobaan, logout), cache profil, dan cache pencarian.
**Tanpa Redis, login dibalas 503.**

### Pertama kali

1. Buka **Docker Desktop**, tunggu sampai tulisan **"Engine running"** muncul.
2. Jalankan:

   ```bash
   docker compose up -d
   ```

   Perintah ini membaca `docker-compose.yml` dan membuat container **`nusawis-redis`**
   (Redis 7, data disimpan di volume `redis-data`, hanya bisa diakses dari komputer sendiri
   di `127.0.0.1:6379`).

3. Cek:

   ```bash
   docker ps
   ```

   Harus ada `nusawis-redis` dengan status `Up`. Tes koneksi:

   ```bash
   docker exec nusawis-redis redis-cli ping
   ```

   Jawabannya `PONG`.

### Hari berikutnya

Container sudah ada, cukup nyalakan Docker Desktop lalu:

```bash
docker start nusawis-redis
```

(Container diset `restart: unless-stopped`, jadi biasanya ikut menyala sendiri saat Docker
Desktop dibuka.)

### Perintah Docker lain

| Perintah | Fungsi |
|---|---|
| `docker stop nusawis-redis` | Matikan Redis |
| `docker logs nusawis-redis` | Lihat log Redis |
| `docker exec -it nusawis-redis redis-cli` | Masuk ke Redis (ketik `exit` untuk keluar) |
| `docker exec nusawis-redis redis-cli INCR cache:search:ver` | Buang cache pencarian wisata (setelah mengubah data lewat DBeaver) |
| `docker compose down` | Hapus container (data tetap ada di volume) |
| `docker compose down -v` | Hapus container **dan** datanya (semua sesi login & cache hilang) |

### Masalah umum

| Pesan | Solusi |
|---|---|
| `failed to connect to the docker API ... dockerDesktopLinuxEngine` | Docker Desktop belum dibuka / belum "Engine running" |
| `Conflict. The container name "/nusawis-redis" is already in use` | Container sudah ada → pakai `docker start nusawis-redis` |
| `port is already allocated` (6379) | Ada Redis lain yang jalan. Matikan, atau ubah port di `docker-compose.yml` dan `REDIS_URL` |

---

## 4. Isi File `.env`

```bash
copy .env.example .env
```

Lalu buka `.env` dan ubah:

| Variabel | Isi |
|---|---|
| `DATABASE_URL` | Ganti `ganti-password` dengan password user `postgres` kamu |
| `SECRET_KEY` | String acak, buat dengan perintah di bawah |
| `CORS_ORIGINS` | Kalau sudah ada frontend: alamatnya, mis. `http://localhost:3000` |

```bash
venv\Scripts\python -c "import secrets; print(secrets.token_urlsafe(48))"
```

> `.env` berisi password dan secret, **jangan di-commit** (sudah ada di `.gitignore`).

---

## 5. Jalankan Backend

```bash
venv\Scripts\fastapi dev app/main.py
```

Buka **http://localhost:8000/docs** (Swagger). Kode yang diubah otomatis dimuat ulang.

Kalau muncul peringatan `SECRET_KEY masih default/terlalu pendek!`, isi `SECRET_KEY` di `.env`.

### Mencoba di Swagger

1. `POST /api/v1/auth/login` → *Try it out* → isi email & password akun dummy → *Execute*.
2. Server menyetel **cookie** `access_token`. Browser otomatis mengirimnya, jadi endpoint
   lain yang butuh login (rating, favorit, usaha, profil) langsung bisa dicoba. Tidak perlu
   tombol *Authorize*.
3. `POST /api/v1/auth/logout` untuk keluar.

Di Postman: cookie juga tersimpan otomatis setelah login. Atau kirim header
`Authorization: Bearer <token>` (token bisa dilihat di tab *Cookies*).

### Untuk frontend

- Isi `CORS_ORIGINS` dengan alamat frontend (bukan `*`), lalu restart backend.
- Setiap request memakai `credentials: "include"` (fetch) atau `withCredentials: true`
  (axios), supaya cookie login ikut terkirim. Frontend tidak perlu menyimpan token.

---

## 6. Test

```bash
venv\Scripts\python -m pytest -q
```

Test memakai SQLite di memori + Redis palsu (`fakeredis`), jadi **tidak butuh** PostgreSQL,
Redis, atau Docker.

Uji ke PostgreSQL sungguhan (disarankan sebelum rilis). Pakai database **kosong khusus
test**: semua tabelnya dihapus & dibuat ulang.

```bash
docker run -d --name nusawis-pg-test -e POSTGRES_PASSWORD=testpass -e POSTGRES_DB=nusawis_test -p 127.0.0.1:5433:5432 postgres:17-alpine
set TEST_DATABASE_URL=postgresql+psycopg2://postgres:testpass@127.0.0.1:5433/nusawis_test
venv\Scripts\python -m pytest -q
docker rm -f nusawis-pg-test
```

---

## Ringkasan Harian

```bash
# 1. Buka Docker Desktop, lalu (biasanya Redis sudah menyala sendiri):
docker start nusawis-redis
# 2. Pastikan PostgreSQL jalan (service postgresql-x64-17)
# 3. Jalankan backend:
venv\Scripts\fastapi dev app/main.py
# 4. Buka http://localhost:8000/docs
```

| Gejala | Solusi |
|---|---|
| Login dibalas 503 | Redis belum jalan → cek `docker ps`, lalu `docker start nusawis-redis` |
| Data baru (dari DBeaver) tidak muncul di pencarian | `docker exec nusawis-redis redis-cli INCR cache:search:ver` |
| Keramaian semua "tidak diketahui" | Data keramaian > 6 jam dianggap kedaluwarsa. Jalankan blok "Segarkan keramaian" di bawah `sql/dummy_data.sql` |

---

## Struktur Folder

```
app/
├── api/v1/endpoints/   # endpoint (auth, users, destinations, ratings, favorites, businesses,
│                       #   recommendations, itineraries, pengelola, admin)
├── api/deps.py         # cek login, role, kepemilikan usaha
├── core/               # config, database, security, Redis, cache, waktu WIB, storage foto, error
├── crud/               # query database
├── services/           # aturan bisnis (fuzzy, rekomendasi, itinerary, keramaian, audit, statistik)
├── schemas/            # bentuk data masuk & keluar (Pydantic)
├── models/             # struktur tabel (SQLAlchemy)
└── main.py             # titik masuk aplikasi
sql/                    # script database (TIDAK di repo, dibagikan langsung)
media/                  # foto hasil upload (TIDAK di repo)
tests/                  # test otomatis (pytest)
docker-compose.yml      # Redis
```
