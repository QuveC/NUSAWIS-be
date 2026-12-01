-- =====================================================================
-- NUSAWIS - index untuk pendaftaran usaha (sisi User)
--
-- Cara pakai: buka di DBeaver (koneksi database "nusawis"),
--             lalu Execute SQL Script (Alt+X).
-- Aman dijalankan berulang kali (IF NOT EXISTS).
--
-- Struktur tabel businesses TIDAK diubah. Script ini hanya menambah index:
--
-- 1. ux_businesses_owner_active (UNIQUE, parsial)
--    Aturan "satu usaha per user": paling banyak satu usaha berstatus
--    PENDING atau APPROVED per user. Usaha REJECTED tidak dihitung, jadi
--    user yang ditolak boleh mengajukan lagi. Dijaga oleh database supaya
--    dua pengajuan yang dikirim bersamaan tidak bisa sama-sama masuk.
--
--    CATATAN: kalau sudah ada data yang melanggar (satu user punya >1 usaha
--    PENDING/APPROVED), pembuatan index ini GAGAL. Cek dulu dengan:
--      SELECT owner_id, count(*) FROM businesses
--      WHERE status IN ('PENDING', 'APPROVED')
--      GROUP BY owner_id HAVING count(*) > 1;
--
-- 2. ix_businesses_owner_created
--    Daftar "usaha saya" (cek status verifikasi), urut terbaru.
-- =====================================================================

BEGIN;

CREATE UNIQUE INDEX IF NOT EXISTS ux_businesses_owner_active
    ON businesses (owner_id)
    WHERE status IN ('PENDING', 'APPROVED');

CREATE INDEX IF NOT EXISTS ix_businesses_owner_created
    ON businesses (owner_id, created_at);

COMMENT ON TABLE businesses IS 'Pengajuan usaha user. Maks. satu PENDING/APPROVED per user; REJECTED final.';

COMMIT;


-- ---------------------------------------------------------------------
-- Membatalkan:
-- ---------------------------------------------------------------------
-- DROP INDEX IF EXISTS ix_businesses_owner_created;
-- DROP INDEX IF EXISTS ux_businesses_owner_active;
