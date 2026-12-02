-- =====================================================================
-- NUSAWIS - SEMUA perubahan tabel & index dalam satu script
--
-- Isi (sama dengan script bernomor, digabung supaya cukup sekali jalan):
--   1. sql/001  tabel foto destinasi (destination_photos)
--   2. sql/002  kolom created_at + index favorit
--   3. sql/003  index daftar ulasan (rating)
--   4. sql/004  index pendaftaran usaha ("satu usaha per user")
--   5. index home/search/filter/keramaian (sama dengan migrasi Alembic 0001-0003)
--   6. sql/005  kolom destinations.quality_score + extension pg_trgm
--
-- Cara pakai: buka di DBeaver (koneksi database "nusawis"),
--             lalu Execute SQL Script (Alt+X).
-- Aman dijalankan berulang kali: semua memakai IF NOT EXISTS, bagian yang
-- sudah pernah dijalankan (mis. 001 & 002 di DB lokal) dilewati otomatis.
-- Semua dalam satu transaksi: kalau ada yang gagal, tidak ada yang berubah.
--
-- Tidak menghapus / mengubah data yang sudah ada.
-- Jalankan script ini SEBELUM sql/dummy_data.sql.
-- =====================================================================

BEGIN;

-- ---------------------------------------------------------------------
-- 1. Foto destinasi (sql/001)
--    Satu destinasi boleh punya banyak foto. sort_order terkecil = sampul.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS destination_photos (
    id             BIGSERIAL    PRIMARY KEY,
    destination_id UUID         NOT NULL REFERENCES destinations (id) ON DELETE CASCADE,
    url            VARCHAR(500) NOT NULL,
    caption        VARCHAR(150),
    sort_order     INTEGER      NOT NULL DEFAULT 0,
    created_at     TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT uq_destination_photos_destination_url UNIQUE (destination_id, url),
    CONSTRAINT ck_destination_photos_url_http CHECK (url LIKE 'http://%' OR url LIKE 'https://%')
);

CREATE INDEX IF NOT EXISTS ix_destination_photos_destination
    ON destination_photos (destination_id, sort_order, id);

COMMENT ON TABLE destination_photos IS 'Foto destinasi wisata. sort_order terkecil = foto sampul (cover).';
COMMENT ON COLUMN destination_photos.url IS 'URL gambar, wajib diawali http:// atau https://';
COMMENT ON COLUMN destination_photos.caption IS 'Keterangan / alt text foto (opsional)';
COMMENT ON COLUMN destination_photos.sort_order IS 'Urutan tampil, 0 = foto sampul';

-- ---------------------------------------------------------------------
-- 2. Favorit (sql/002)
-- ---------------------------------------------------------------------
ALTER TABLE favorites
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT now();

-- Daftar favorit satu user, urut terbaru
CREATE INDEX IF NOT EXISTS ix_favorites_user_created
    ON favorites (user_id, created_at, destination_id);

-- Hapus berantai saat destinasi dihapus + hitung favorit per destinasi
CREATE INDEX IF NOT EXISTS ix_favorites_destination
    ON favorites (destination_id);

COMMENT ON TABLE favorites IS 'Wisata favorit user. Satu baris per (user, destinasi).';
COMMENT ON COLUMN favorites.created_at IS 'Waktu destinasi ditambahkan ke favorit';

-- ---------------------------------------------------------------------
-- 3. Rating (sql/003)
-- ---------------------------------------------------------------------
-- Daftar ulasan satu destinasi urut terbaru + hitung ulang rata-rata
CREATE INDEX IF NOT EXISTS ix_ratings_destination_created
    ON ratings (destination_id, created_at, id);

COMMENT ON TABLE ratings IS 'Rating 1-5 + ulasan user untuk destinasi. Satu baris per (user, destinasi).';

-- ---------------------------------------------------------------------
-- 4. Pendaftaran usaha (sql/004)
--    GAGAL kalau sudah ada user dengan >1 usaha PENDING/APPROVED.
--    Cek dulu: SELECT owner_id, count(*) FROM businesses
--              WHERE status IN ('PENDING','APPROVED') GROUP BY owner_id HAVING count(*) > 1;
-- ---------------------------------------------------------------------
-- Satu usaha PENDING/APPROVED per user (REJECTED tidak dihitung)
CREATE UNIQUE INDEX IF NOT EXISTS ux_businesses_owner_active
    ON businesses (owner_id)
    WHERE status IN ('PENDING', 'APPROVED');

-- Daftar "usaha saya" urut terbaru
CREATE INDEX IF NOT EXISTS ix_businesses_owner_created
    ON businesses (owner_id, created_at);

COMMENT ON TABLE businesses IS 'Pengajuan usaha user. Maks. satu PENDING/APPROVED per user; REJECTED final.';

-- ---------------------------------------------------------------------
-- 5. Home, pencarian, filter, keramaian (= Alembic 0001-0003)
--    Kalau nanti menjalankan `alembic upgrade head`, index yang sudah ada
--    dilewati (IF NOT EXISTS), jadi tidak bentrok.
-- ---------------------------------------------------------------------
-- Pencarian full-text (kolom search_vector sudah GENERATED di database)
CREATE INDEX IF NOT EXISTS ix_destinations_search_vector
    ON destinations USING gin (search_vector);

-- Filter kategori / kecamatan
CREATE INDEX IF NOT EXISTS ix_destinations_status_category
    ON destinations (status, category_id);
CREATE INDEX IF NOT EXISTS ix_destinations_status_district
    ON destinations (status, district_id);

-- Urutan nama + cursor pagination (hanya destinasi terbit)
CREATE INDEX IF NOT EXISTS ix_destinations_published_name
    ON destinations (name, id) WHERE status = 'PUBLISHED';

-- Filter fasilitas
CREATE INDEX IF NOT EXISTS ix_destinations_facilities
    ON destinations USING gin (facilities);

-- Filter tingkat keramaian
CREATE INDEX IF NOT EXISTS ix_crowd_status_level
    ON crowd_status (level, updated_at);

-- ---------------------------------------------------------------------
-- 6. Skor kualitas fuzzy + pencarian cadangan (sql/005)
--    SDD 7.4: destinations.quality_score 0-100 (50 = belum ada rating).
--    SDD 7.1: fallback similarity(name, q) butuh extension pg_trgm.
-- ---------------------------------------------------------------------
CREATE EXTENSION IF NOT EXISTS pg_trgm;

ALTER TABLE destinations
    ADD COLUMN IF NOT EXISTS quality_score NUMERIC(5, 2) NOT NULL DEFAULT 50;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'ck_destinations_quality_score_range'
    ) THEN
        ALTER TABLE destinations
            ADD CONSTRAINT ck_destinations_quality_score_range
            CHECK (quality_score BETWEEN 0 AND 100);
    END IF;
END $$;

COMMENT ON COLUMN destinations.quality_score IS
    'Skor kualitas fuzzy Sugeno 0-100 dari avg_rating & rating_count (SDD 7.4). 50 = belum ada rating.';

COMMIT;


-- ---------------------------------------------------------------------
-- Cek hasil (jalankan terpisah, Ctrl+Enter):
-- ---------------------------------------------------------------------
-- SELECT tablename, indexname FROM pg_indexes
-- WHERE schemaname = 'public' AND (indexname LIKE 'ix_%' OR indexname LIKE 'ux_%')
-- ORDER BY tablename, indexname;
--
-- Hasil yang diharapkan: 13 index
--   businesses         : ix_businesses_owner_created, ux_businesses_owner_active
--   crowd_status       : ix_crowd_status_level
--   destination_photos : ix_destination_photos_destination
--   destinations       : ix_destinations_facilities, ix_destinations_published_name,
--                        ix_destinations_search_vector, ix_destinations_status_category,
--                        ix_destinations_status_district
--   favorites          : ix_favorites_destination, ix_favorites_user_created
--   ratings            : ix_ratings_destination_created
--   (+ ix_banners_id yang sudah ada sebelumnya)


-- ---------------------------------------------------------------------
-- Membatalkan index (tabel destination_photos, kolom favorites.created_at, dan
-- quality_score/pg_trgm tidak ikut dihapus; lihat bagian bawah sql/001, 002, 005):
-- ---------------------------------------------------------------------
-- DROP INDEX IF EXISTS ix_crowd_status_level;
-- DROP INDEX IF EXISTS ix_destinations_facilities;
-- DROP INDEX IF EXISTS ix_destinations_published_name;
-- DROP INDEX IF EXISTS ix_destinations_status_district;
-- DROP INDEX IF EXISTS ix_destinations_status_category;
-- DROP INDEX IF EXISTS ix_destinations_search_vector;
-- DROP INDEX IF EXISTS ix_businesses_owner_created;
-- DROP INDEX IF EXISTS ux_businesses_owner_active;
-- DROP INDEX IF EXISTS ix_ratings_destination_created;
