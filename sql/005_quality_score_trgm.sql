-- =====================================================================
-- NUSAWIS - skor kualitas fuzzy + pencarian cadangan (sesuai SDD)
--
-- Cara pakai: buka di DBeaver (koneksi database "nusawis"),
--             lalu Execute SQL Script (Alt+X).
-- Aman dijalankan berulang kali (IF NOT EXISTS). Tidak menghapus data.
--
-- 1. destinations.quality_score  NUMERIC(5,2), 0-100, default 50
--    SDD 5 (kolom destinations) & 7.4: skor fuzzy Sugeno dari rata-rata rating
--    dan jumlah ulasan, dihitung ulang aplikasi setiap ada rating masuk.
--    50 = nilai untuk destinasi tanpa rating (R netral 3, N = 0).
--    Destinasi yang SUDAH punya rating tetap 50 sampai ada rating baru;
--    hitung ulang dengan perintah di bagian bawah file ini.
--
-- 2. Extension pg_trgm
--    SDD 7.1 langkah 3: kalau full-text search tidak menemukan apa-apa,
--    cari ulang dengan similarity(name, q) > 0.3. Fungsi similarity()
--    berasal dari extension ini. Tanpa extension, pencarian yang tidak
--    menemukan hasil akan error 500.
--    Butuh hak superuser / pemilik database (user postgres lokal: bisa).
-- =====================================================================

BEGIN;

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
-- Hitung ulang quality_score semua destinasi (setelah script ini atau
-- setelah sql/dummy_data.sql), dari folder project:
--
--   venv\Scripts\python -c "from app.core.database import SessionLocal; from app.services.rating_service import recompute_all_quality_scores as r; print(r(SessionLocal()))"
-- ---------------------------------------------------------------------

-- ---------------------------------------------------------------------
-- Cek hasil (jalankan terpisah, Ctrl+Enter):
-- ---------------------------------------------------------------------
-- SELECT extname FROM pg_extension WHERE extname = 'pg_trgm';
-- SELECT column_name, data_type, column_default FROM information_schema.columns
-- WHERE table_name = 'destinations' AND column_name = 'quality_score';

-- ---------------------------------------------------------------------
-- Membatalkan (hati-hati: skor yang sudah dihitung ikut hilang):
-- ---------------------------------------------------------------------
-- ALTER TABLE destinations DROP CONSTRAINT IF EXISTS ck_destinations_quality_score_range;
-- ALTER TABLE destinations DROP COLUMN IF EXISTS quality_score;
-- DROP EXTENSION IF EXISTS pg_trgm;
