-- =====================================================================
-- NUSAWIS - kolom waktu & index untuk tabel favorit
--
-- Cara pakai: buka di DBeaver (koneksi database "nusawis"),
--             lalu Execute SQL Script (Alt+X).
-- Aman dijalankan berulang kali (IF NOT EXISTS).
--
-- Tabel favorites semula hanya (user_id, destination_id). created_at
-- dipakai untuk mengurutkan "Favorit Saya" dari yang terakhir ditambahkan.
-- Baris lama (kalau ada) terisi waktu saat script ini dijalankan.
-- =====================================================================

BEGIN;

ALTER TABLE favorites
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT now();

-- Daftar favorit satu user, urut terbaru, tanpa sort tambahan
-- (dibaca mundur untuk ORDER BY created_at DESC, destination_id DESC)
CREATE INDEX IF NOT EXISTS ix_favorites_user_created
    ON favorites (user_id, created_at, destination_id);

-- PK (user_id, destination_id) tidak bisa dipakai untuk mencari per destinasi.
-- Index ini dipakai ON DELETE CASCADE saat destinasi dihapus dan untuk
-- menghitung jumlah favorit per destinasi.
CREATE INDEX IF NOT EXISTS ix_favorites_destination
    ON favorites (destination_id);

COMMENT ON TABLE favorites IS 'Wisata favorit user. Satu baris per (user, destinasi).';
COMMENT ON COLUMN favorites.created_at IS 'Waktu destinasi ditambahkan ke favorit';

COMMIT;


-- ---------------------------------------------------------------------
-- Membatalkan:
-- ---------------------------------------------------------------------
-- DROP INDEX IF EXISTS ix_favorites_destination;
-- DROP INDEX IF EXISTS ix_favorites_user_created;
-- ALTER TABLE favorites DROP COLUMN IF EXISTS created_at;
