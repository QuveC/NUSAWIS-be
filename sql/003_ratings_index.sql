-- =====================================================================
-- NUSAWIS - index untuk daftar ulasan (rating) per destinasi
--
-- Cara pakai: buka di DBeaver (koneksi database "nusawis"),
--             lalu Execute SQL Script (Alt+X).
-- Aman dijalankan berulang kali (IF NOT EXISTS).
--
-- Struktur tabel ratings TIDAK diubah. Index UNIQUE (user_id, destination_id)
-- yang sudah ada tidak bisa dipakai untuk mencari per destinasi, jadi:
--   - daftar ulasan satu destinasi, urut terbaru (cursor pagination)
--   - menghitung ulang avg_rating & rating_count destinasi
--   - ON DELETE CASCADE saat destinasi dihapus
-- semuanya memakai index ini.
-- =====================================================================

BEGIN;

-- Dibaca mundur untuk ORDER BY created_at DESC, id DESC
CREATE INDEX IF NOT EXISTS ix_ratings_destination_created
    ON ratings (destination_id, created_at, id);

COMMENT ON TABLE ratings IS 'Rating 1-5 + ulasan user untuk destinasi. Satu baris per (user, destinasi).';

COMMIT;


-- ---------------------------------------------------------------------
-- Membatalkan:
-- ---------------------------------------------------------------------
-- DROP INDEX IF EXISTS ix_ratings_destination_created;
