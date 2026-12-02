-- =====================================================================
-- NUSAWIS - DATA DUMMY untuk development / testing
--
-- Cara pakai: jalankan sql/semua_perubahan_schema.sql dulu, lalu buka
--             file ini di DBeaver (koneksi "nusawis") -> Execute SQL Script (Alt+X).
--
-- Isi:
--   - 6 kategori (sesuai SDD) dan 8 kecamatan (Kabupaten ABC, fiktif)
--   - 50 destinasi: 45 PUBLISHED, 3 DRAFT, 2 VERIFIED
--     (harga gratis / berbayar / kosong, fasilitas, jam buka, koordinat)
--   - 82 foto (picsum.photos), 4 destinasi sengaja tanpa foto
--   - 41 data keramaian (SEPI/SEDANG/RAMAI; sebagian sengaja kedaluwarsa)
--   - 12 akun: dummy01..dummy10@nusawis.example.com (USER), pengelola@nusawis.example.com,
--     admin@nusawis.example.com. Password semua: Rahasia#123
--   - 184 rating + ulasan, 24 favorit
--   - 3 pengajuan usaha (PENDING / APPROVED / REJECTED), 3 banner
--   - avg_rating & rating_count dihitung ulang dari tabel ratings
--
-- Aman dijalankan berulang kali: data yang sudah ada dilewati (ON CONFLICT /
-- NOT EXISTS), tidak ada data yang ditimpa. Semua dalam satu transaksi.
-- Semua destinasi dummy ditandai attributes->>'sumber' = 'dummy'.
--
-- Setelah dijalankan:
--   1. Hitung quality_score (fuzzy) dari rating dummy (perintah ada di sql/005).
--   2. Hapus cache pencarian supaya data langsung muncul:
--      docker exec nusawis-redis redis-cli INCR cache:search:ver
-- Data keramaian dianggap kedaluwarsa setelah 6 jam; untuk menyegarkan,
-- jalankan blok "Segarkan keramaian" di bagian bawah.
--
-- File ini dibuat otomatis dari script generator; nilai acak memakai seed
-- tetap, jadi isinya selalu sama.
-- =====================================================================

BEGIN;

-- ---------------------------------------------------------------------
-- 1. Kategori & kecamatan
-- ---------------------------------------------------------------------
INSERT INTO categories (name, slug) VALUES
    ('Objek Wisata', 'objek-wisata'),
    ('Kuliner', 'kuliner'),
    ('Akomodasi', 'akomodasi'),
    ('Transportasi', 'transportasi'),
    ('Jasa Pemandu', 'jasa-pemandu'),
    ('Kegiatan & Layanan Wisata', 'kegiatan-wisata')
ON CONFLICT DO NOTHING;

INSERT INTO districts (name) VALUES
    ('Sukamaju'),
    ('Tanjung Sari'),
    ('Bukit Indah'),
    ('Sumber Rejo'),
    ('Pesisir Barat'),
    ('Kota Lama'),
    ('Lembah Hijau'),
    ('Karang Anyar')
ON CONFLICT DO NOTHING;

-- ---------------------------------------------------------------------
-- 2. Akun dummy (password: Rahasia#123)
-- ---------------------------------------------------------------------
INSERT INTO users (name, email, password_hash, role)
SELECT v.name, v.email, '$2b$12$/mnCU4aDWRaCWB5hvvmpzOjGeUPNLQmgeiSZn1RXIfb7m/Ft1q50y', v.role::user_role
FROM (VALUES
    ('Dummy User 01', 'dummy01@nusawis.example.com', 'USER'),
    ('Dummy User 02', 'dummy02@nusawis.example.com', 'USER'),
    ('Dummy User 03', 'dummy03@nusawis.example.com', 'USER'),
    ('Dummy User 04', 'dummy04@nusawis.example.com', 'USER'),
    ('Dummy User 05', 'dummy05@nusawis.example.com', 'USER'),
    ('Dummy User 06', 'dummy06@nusawis.example.com', 'USER'),
    ('Dummy User 07', 'dummy07@nusawis.example.com', 'USER'),
    ('Dummy User 08', 'dummy08@nusawis.example.com', 'USER'),
    ('Dummy User 09', 'dummy09@nusawis.example.com', 'USER'),
    ('Dummy User 10', 'dummy10@nusawis.example.com', 'USER'),
    ('Pengelola Dummy', 'pengelola@nusawis.example.com', 'PENGELOLA'),
    ('Admin Dummy', 'admin@nusawis.example.com', 'ADMIN')
) AS v(name, email, role)
ON CONFLICT (email) DO NOTHING;

-- ---------------------------------------------------------------------
-- 3. Destinasi (50)
-- ---------------------------------------------------------------------
INSERT INTO destinations (
    slug, name, category_id, district_id, description, address, lat, lng, contact,
    open_hours, price_min, price_max, facilities, capacity, status, attributes,
    created_by, created_at, updated_at
)
SELECT
    v.slug, v.name, c.id, d.id, v.description, v.address, v.lat, v.lng, v.contact,
    v.open_hours::jsonb, v.price_min, v.price_max, v.facilities, v.capacity,
    v.status::data_status, '{"sumber": "dummy"}'::jsonb,
    (SELECT id FROM users WHERE email = 'admin@nusawis.example.com'),
    now() - v.age::interval, now() - v.age::interval
FROM (VALUES
    ('pantai-pasir-putih', 'Pantai Pasir Putih', 'objek-wisata', 'Pesisir Barat', 'Pantai berpasir putih dengan air jernih dan ombak tenang, cocok untuk berenang dan bermain bersama keluarga.', 'Jl. Pesisir Barat No. 1, Kec. Pesisir Barat, Kabupaten ABC', -8.117453, 112.898235, '0816-4761-3298', '{"senin-jumat": "08:00-17:00", "sabtu-minggu": "07:00-18:00"}', 0, 0, ARRAY['Tempat Sampah', 'Toilet', 'Warung Makan']::text[], 700, 'PUBLISHED', '42 days'),
    ('pantai-karang-bolong', 'Pantai Karang Bolong', 'objek-wisata', 'Pesisir Barat', 'Pantai dengan batu karang berlubang besar, spot favorit untuk melihat matahari terbenam.', 'Jl. Pesisir Barat No. 2, Kec. Pesisir Barat, Kabupaten ABC', -7.769825, 112.66332, '0852-6397-5128', '{"senin-jumat": "08:00-17:00", "sabtu-minggu": "07:00-18:00"}', 0, 0, ARRAY['Gazebo', 'Tempat Sampah']::text[], 640, 'PUBLISHED', '51 days'),
    ('pantai-tanjung-sari', 'Pantai Tanjung Sari', 'objek-wisata', 'Tanjung Sari', 'Pantai landai dengan deretan pohon kelapa, tempat bersantai dan berselancar pemula.', 'Jl. Tanjung Sari No. 3, Kec. Tanjung Sari, Kabupaten ABC', -7.75558, 112.320706, '0850-6581-3914', '{"senin-jumat": "08:00-17:00", "sabtu-minggu": "07:00-18:00"}', 0, 0, ARRAY['Gazebo', 'Mushola', 'Parkir', 'Spot Foto', 'Tempat Sampah']::text[], 670, 'PUBLISHED', '40 days'),
    ('air-terjun-coban-sewu', 'Air Terjun Coban Sewu', 'objek-wisata', 'Lembah Hijau', 'Air terjun bertingkat setinggi 60 meter di tengah hutan, perlu trekking sekitar 30 menit.', 'Jl. Lembah Hijau No. 4, Kec. Lembah Hijau, Kabupaten ABC', -8.065094, 112.541565, '0837-4815-9906', '{"senin-jumat": "08:00-17:00", "sabtu-minggu": "07:00-18:00"}', 15000, 30000, ARRAY['Gazebo', 'Toilet', 'Warung Makan']::text[], 1640, 'PUBLISHED', '75 days'),
    ('air-terjun-tujuh-bidadari', 'Air Terjun Tujuh Bidadari', 'objek-wisata', 'Sumber Rejo', 'Tujuh air terjun kecil berderet dengan kolam alami yang jernih dan sejuk.', 'Jl. Sumber Rejo No. 5, Kec. Sumber Rejo, Kabupaten ABC', -7.7218, 112.884628, '0856-6303-9694', '{"senin-jumat": "08:00-17:00", "sabtu-minggu": "07:00-18:00"}', 20000, 25000, ARRAY['Gazebo', 'Toilet']::text[], 1840, 'PUBLISHED', '25 days'),
    ('bukit-teletubbies', 'Bukit Teletubbies', 'objek-wisata', 'Bukit Indah', 'Hamparan bukit hijau bergelombang, ramai dikunjungi untuk foto saat pagi hari.', 'Jl. Bukit Indah No. 6, Kec. Bukit Indah, Kabupaten ABC', -8.148483, 112.674307, '0818-8981-1374', '{"senin-jumat": "08:00-17:00", "sabtu-minggu": "07:00-18:00"}', 15000, 20000, ARRAY['Pos Kesehatan', 'Spot Foto', 'Tempat Sampah', 'Toilet', 'Warung Makan']::text[], 820, 'PUBLISHED', '85 days'),
    ('bukit-bintang', 'Bukit Bintang', 'objek-wisata', 'Bukit Indah', 'Puncak bukit dengan pemandangan lampu kota di malam hari dan langit penuh bintang.', 'Jl. Bukit Indah No. 7, Kec. Bukit Indah, Kabupaten ABC', -7.87074, 112.807481, '0842-6507-3285', '{"senin-jumat": "08:00-17:00", "sabtu-minggu": "07:00-18:00"}', 0, 0, ARRAY['Pos Kesehatan', 'Spot Foto']::text[], 990, 'PUBLISHED', '77 days'),
    ('danau-biru', 'Danau Biru', 'objek-wisata', 'Lembah Hijau', 'Danau berwarna biru toska dikelilingi tebing kapur, tersedia perahu sewa.', 'Jl. Lembah Hijau No. 8, Kec. Lembah Hijau, Kabupaten ABC', -8.103684, 112.448338, '0836-7095-5091', '{"senin-jumat": "08:00-17:00", "sabtu-minggu": "07:00-18:00"}', 10000, 20000, ARRAY['Gazebo', 'Parkir', 'Pos Kesehatan', 'Tempat Sampah', 'Warung Makan']::text[], 1180, 'PUBLISHED', '66 days'),
    ('telaga-warna', 'Telaga Warna', 'objek-wisata', 'Sumber Rejo', 'Telaga yang warnanya berubah tergantung cuaca dan sinar matahari.', 'Jl. Sumber Rejo No. 9, Kec. Sumber Rejo, Kabupaten ABC', -8.059099, 112.482001, '0835-3402-5266', '{"senin-jumat": "08:00-17:00", "sabtu-minggu": "07:00-18:00"}', 10000, 30000, ARRAY['Gazebo', 'Parkir']::text[], 1380, 'PUBLISHED', '86 days'),
    ('goa-lawa', 'Goa Lawa', 'objek-wisata', 'Karang Anyar', 'Goa alam dengan stalaktit dan ribuan kelelawar, dilengkapi jalur dan lampu penerangan.', 'Jl. Karang Anyar No. 10, Kec. Karang Anyar, Kabupaten ABC', -7.808363, 112.882167, '0835-5585-7699', '{"senin-jumat": "08:00-17:00", "sabtu-minggu": "07:00-18:00"}', 5000, 5000, ARRAY['Gazebo', 'Mushola', 'Spot Foto', 'Tempat Sampah', 'Toilet']::text[], 820, 'PUBLISHED', '58 days'),
    ('goa-kristal', 'Goa Kristal', 'objek-wisata', 'Karang Anyar', 'Goa dengan ornamen batuan berkilau seperti kristal, wajib didampingi pemandu.', 'Jl. Karang Anyar No. 11, Kec. Karang Anyar, Kabupaten ABC', -8.021159, 112.702763, '0828-9879-2825', '{"senin-jumat": "08:00-17:00", "sabtu-minggu": "07:00-18:00"}', 20000, 20000, ARRAY['Gazebo', 'Toilet']::text[], 320, 'DRAFT', '68 days'),
    ('kebun-teh-lembah-hijau', 'Kebun Teh Lembah Hijau', 'objek-wisata', 'Lembah Hijau', 'Perkebunan teh berhawa sejuk dengan jalur jalan kaki dan kedai teh lokal.', 'Jl. Lembah Hijau No. 12, Kec. Lembah Hijau, Kabupaten ABC', -8.106532, 112.384158, '0818-2615-9816', '{"senin-jumat": "08:00-17:00", "sabtu-minggu": "07:00-18:00"}', 20000, 35000, ARRAY['Gazebo', 'Pos Kesehatan', 'Spot Foto', 'Toilet', 'Warung Makan']::text[], 1060, 'PUBLISHED', '76 days'),
    ('hutan-pinus-sumber-rejo', 'Hutan Pinus Sumber Rejo', 'objek-wisata', 'Sumber Rejo', 'Hutan pinus rindang dengan gardu pandang, ayunan, dan area piknik.', 'Jl. Sumber Rejo No. 13, Kec. Sumber Rejo, Kabupaten ABC', -8.022048, 112.806896, '0813-7006-3869', '{"senin-jumat": "08:00-17:00", "sabtu-minggu": "07:00-18:00"}', 15000, 35000, ARRAY['Gazebo', 'Mushola', 'Pos Kesehatan', 'Tempat Sampah']::text[], 1040, 'PUBLISHED', '26 days'),
    ('taman-bunga-bukit-indah', 'Taman Bunga Bukit Indah', 'objek-wisata', 'Bukit Indah', 'Taman bunga warna-warni yang ditata bertingkat, cocok untuk foto keluarga.', 'Jl. Bukit Indah No. 14, Kec. Bukit Indah, Kabupaten ABC', -7.898628, 112.691463, '0829-3562-8355', '{"senin-jumat": "08:00-17:00", "sabtu-minggu": "07:00-18:00"}', 10000, 10000, ARRAY['Gazebo', 'Parkir', 'Toilet', 'Warung Makan']::text[], 640, 'PUBLISHED', '39 days'),
    ('museum-kota-lama', 'Museum Kota Lama', 'objek-wisata', 'Kota Lama', 'Museum sejarah daerah berisi koleksi naskah kuno, keramik, dan senjata tradisional.', 'Jl. Kota Lama No. 15, Kec. Kota Lama, Kabupaten ABC', -7.940286, 112.533001, '0812-5310-5533', '{"senin-jumat": "08:00-17:00", "sabtu-minggu": "07:00-18:00"}', 5000, 10000, ARRAY['Gazebo', 'Mushola', 'Spot Foto', 'Warung Makan']::text[], 1620, 'PUBLISHED', '23 days'),
    ('benteng-tua-kota-lama', 'Benteng Tua Kota Lama', 'objek-wisata', 'Kota Lama', 'Benteng peninggalan masa kolonial dengan dinding tebal dan lorong bawah tanah.', 'Jl. Kota Lama No. 16, Kec. Kota Lama, Kabupaten ABC', -8.129783, 112.675035, '0835-6049-5272', '{"senin-jumat": "08:00-17:00", "sabtu-minggu": "07:00-18:00"}', 5000, 25000, ARRAY['Pos Kesehatan', 'Tempat Sampah', 'Toilet']::text[], 1700, 'PUBLISHED', '1 days'),
    ('desa-wisata-kampung-batik', 'Desa Wisata Kampung Batik', 'objek-wisata', 'Sukamaju', 'Kampung pengrajin batik tulis, pengunjung bisa melihat proses membatik secara langsung.', 'Jl. Sukamaju No. 17, Kec. Sukamaju, Kabupaten ABC', -7.791985, 112.604889, '0859-9243-2012', '{"senin-jumat": "08:00-17:00", "sabtu-minggu": "07:00-18:00"}', NULL, NULL, ARRAY['Gazebo', 'Mushola', 'Spot Foto', 'Tempat Sampah', 'Warung Makan']::text[], 1220, 'PUBLISHED', '56 days'),
    ('pemandian-air-panas-karang-anyar', 'Pemandian Air Panas Karang Anyar', 'objek-wisata', 'Karang Anyar', 'Kolam air panas alami bersumber dari pegunungan, dipercaya baik untuk kesehatan kulit.', 'Jl. Karang Anyar No. 18, Kec. Karang Anyar, Kabupaten ABC', -7.790716, 112.822592, '0852-3982-9238', '{"senin-jumat": "08:00-17:00", "sabtu-minggu": "07:00-18:00"}', 20000, 20000, ARRAY['Pos Kesehatan', 'Spot Foto', 'Toilet']::text[], 1870, 'PUBLISHED', '65 days'),
    ('mercusuar-pesisir-barat', 'Mercusuar Pesisir Barat', 'objek-wisata', 'Pesisir Barat', 'Mercusuar setinggi 40 meter yang bisa dinaiki untuk melihat laut lepas.', 'Jl. Pesisir Barat No. 19, Kec. Pesisir Barat, Kabupaten ABC', -7.743344, 112.480329, '0816-9707-8028', '{"senin-jumat": "08:00-17:00", "sabtu-minggu": "07:00-18:00"}', 20000, 20000, ARRAY['Mushola', 'Parkir', 'Tempat Sampah']::text[], 1740, 'VERIFIED', '77 days'),
    ('alun-alun-sukamaju', 'Alun-Alun Sukamaju', 'objek-wisata', 'Sukamaju', 'Alun-alun kota dengan taman bermain anak, jogging track, dan pusat jajanan sore.', 'Jl. Sukamaju No. 20, Kec. Sukamaju, Kabupaten ABC', -7.833401, 112.410154, '0819-3092-9063', '{"senin-jumat": "08:00-17:00", "sabtu-minggu": "07:00-18:00"}', 0, 0, ARRAY['Gazebo', 'Spot Foto', 'Tempat Sampah', 'Toilet', 'Warung Makan']::text[], 1770, 'PUBLISHED', '88 days'),
    ('sate-kambing-pak-darto', 'Sate Kambing Pak Darto', 'kuliner', 'Sukamaju', 'Sate kambing muda bakar arang dengan bumbu kecap dan gulai, buka sejak 1985.', 'Jl. Sukamaju No. 21, Kec. Sukamaju, Kabupaten ABC', -7.806418, 112.84399, '0858-5402-8545', '{"setiap_hari": "09:00-21:00"}', 35000, 45000, ARRAY['Ruang Ber-AC', 'WiFi']::text[], 50, 'PUBLISHED', '85 days'),
    ('bakso-mbok-sri', 'Bakso Mbok Sri', 'kuliner', 'Kota Lama', 'Bakso urat dan bakso beranak dengan kuah kaldu sapi gurih.', 'Jl. Kota Lama No. 22, Kec. Kota Lama, Kabupaten ABC', -8.129947, 112.780086, '0826-7634-2688', '{"setiap_hari": "09:00-21:00"}', 25000, 25000, ARRAY['Area Merokok', 'Mushola', 'Parkir', 'Ruang Ber-AC', 'Toilet']::text[], 60, 'PUBLISHED', '78 days'),
    ('seafood-pesisir-barat', 'Seafood Pesisir Barat', 'kuliner', 'Pesisir Barat', 'Rumah makan hidangan laut segar, ikan dan cumi dibakar sesuai pesanan.', 'Jl. Pesisir Barat No. 23, Kec. Pesisir Barat, Kabupaten ABC', -7.91591, 112.685661, '0851-2744-7428', '{"setiap_hari": "09:00-21:00"}', 25000, 25000, ARRAY['Parkir', 'Ruang Ber-AC']::text[], 60, 'PUBLISHED', '43 days'),
    ('kopi-lembah-hijau', 'Kopi Lembah Hijau', 'kuliner', 'Lembah Hijau', 'Kedai kopi dengan biji kopi lokal yang disangrai sendiri dan pemandangan kebun teh.', 'Jl. Lembah Hijau No. 24, Kec. Lembah Hijau, Kabupaten ABC', -7.718509, 112.451571, '0845-1985-2152', '{"setiap_hari": "09:00-21:00"}', 35000, 35000, ARRAY['Area Merokok', 'Mushola', 'Parkir', 'Toilet', 'WiFi']::text[], 150, 'PUBLISHED', '1 days'),
    ('pasar-kuliner-kota-lama', 'Pasar Kuliner Kota Lama', 'kuliner', 'Kota Lama', 'Pusat jajanan malam dengan puluhan lapak makanan khas daerah.', 'Jl. Kota Lama No. 25, Kec. Kota Lama, Kabupaten ABC', -7.805006, 112.834118, '0813-4817-9502', '{"setiap_hari": "09:00-21:00"}', NULL, NULL, ARRAY['Area Merokok', 'Mushola', 'Parkir', 'Toilet', 'WiFi']::text[], 50, 'PUBLISHED', '17 days'),
    ('soto-ayam-bu-tini', 'Soto Ayam Bu Tini', 'kuliner', 'Tanjung Sari', 'Soto ayam kampung kuah bening dengan koya dan sambal khas.', 'Jl. Tanjung Sari No. 26, Kec. Tanjung Sari, Kabupaten ABC', -8.006443, 112.61472, '0842-8961-3384', '{"setiap_hari": "09:00-21:00"}', 35000, 40000, ARRAY['Toilet', 'WiFi']::text[], 100, 'PUBLISHED', '18 days'),
    ('gudeg-mbah-karto', 'Gudeg Mbah Karto', 'kuliner', 'Sumber Rejo', 'Gudeg nangka muda dengan krecek dan ayam opor, cocok untuk sarapan.', 'Jl. Sumber Rejo No. 27, Kec. Sumber Rejo, Kabupaten ABC', -7.894493, 112.608599, '0848-5705-3065', '{"setiap_hari": "09:00-21:00"}', 15000, 15000, ARRAY['Area Merokok', 'WiFi']::text[], 130, 'PUBLISHED', '32 days'),
    ('kedai-es-kelapa-muda-tanjung', 'Kedai Es Kelapa Muda Tanjung', 'kuliner', 'Tanjung Sari', 'Es kelapa muda langsung dari pohon dengan gula aren, tepat di bibir pantai.', 'Jl. Tanjung Sari No. 28, Kec. Tanjung Sari, Kabupaten ABC', -8.139978, 112.856931, '0818-4553-6221', '{"setiap_hari": "09:00-21:00"}', 10000, 40000, ARRAY['Area Merokok', 'Mushola', 'WiFi']::text[], 70, 'PUBLISHED', '16 days'),
    ('homestay-pinus-asri', 'Homestay Pinus Asri', 'akomodasi', 'Sumber Rejo', 'Homestay rumah kayu di tepi hutan pinus, termasuk sarapan untuk dua orang.', 'Jl. Sumber Rejo No. 29, Kec. Sumber Rejo, Kabupaten ABC', -7.874374, 112.59415, '0835-7293-8777', '{"check_in": "14:00", "check_out": "12:00"}', 535000, 805000, ARRAY['Kolam Renang', 'Mushola', 'Parkir', 'Restoran', 'Ruang Ber-AC']::text[], 120, 'PUBLISHED', '57 days'),
    ('hotel-kota-lama', 'Hotel Kota Lama', 'akomodasi', 'Kota Lama', 'Hotel bergaya kolonial di pusat kota, dekat museum dan pasar kuliner.', 'Jl. Kota Lama No. 30, Kec. Kota Lama, Kabupaten ABC', -8.14186, 112.786399, '0832-1444-4933', '{"check_in": "14:00", "check_out": "12:00"}', 415000, 415000, ARRAY['Kolam Renang', 'Mushola', 'Parkir', 'Sarapan', 'WiFi']::text[], 40, 'PUBLISHED', '88 days'),
    ('villa-bukit-indah', 'Villa Bukit Indah', 'akomodasi', 'Bukit Indah', 'Villa tiga kamar dengan kolam renang pribadi dan pemandangan perbukitan.', 'Jl. Bukit Indah No. 31, Kec. Bukit Indah, Kabupaten ABC', -7.872737, 112.522062, '0856-7057-7956', '{"check_in": "14:00", "check_out": "12:00"}', 825000, 1200000, ARRAY['Kolam Renang', 'Mushola', 'Ruang Ber-AC', 'Sarapan', 'WiFi']::text[], 100, 'PUBLISHED', '24 days'),
    ('glamping-telaga-warna', 'Glamping Telaga Warna', 'akomodasi', 'Sumber Rejo', 'Tenda glamping lengkap dengan kasur dan kamar mandi, menghadap telaga.', 'Jl. Sumber Rejo No. 32, Kec. Sumber Rejo, Kabupaten ABC', -7.898514, 112.787754, '0831-9940-8142', '{"check_in": "14:00", "check_out": "12:00"}', 295000, 295000, ARRAY['Kolam Renang', 'Parkir', 'Ruang Ber-AC']::text[], 80, 'PUBLISHED', '76 days'),
    ('penginapan-pantai-pasir-putih', 'Penginapan Pantai Pasir Putih', 'akomodasi', 'Pesisir Barat', 'Penginapan sederhana lima menit jalan kaki ke pantai.', 'Jl. Pesisir Barat No. 33, Kec. Pesisir Barat, Kabupaten ABC', -7.936461, 112.77795, '0839-8783-4712', '{"check_in": "14:00", "check_out": "12:00"}', 860000, 1265000, ARRAY['Mushola', 'Parkir', 'WiFi']::text[], 70, 'PUBLISHED', '69 days'),
    ('guest-house-sukamaju', 'Guest House Sukamaju', 'akomodasi', 'Sukamaju', 'Guest house bersih dan terjangkau untuk rombongan, dekat terminal wisata.', 'Jl. Sukamaju No. 34, Kec. Sukamaju, Kabupaten ABC', -7.935864, 112.774592, '0821-5216-9813', '{"check_in": "14:00", "check_out": "12:00"}', 425000, 620000, ARRAY['Kolam Renang', 'Ruang Ber-AC']::text[], 70, 'PUBLISHED', '44 days'),
    ('resort-tanjung-sari', 'Resort Tanjung Sari', 'akomodasi', 'Tanjung Sari', 'Resort tepi pantai dengan restoran, spa, dan akses pantai pribadi.', 'Jl. Tanjung Sari No. 35, Kec. Tanjung Sari, Kabupaten ABC', -7.938776, 112.319546, '0836-7085-9171', '{"check_in": "14:00", "check_out": "12:00"}', 340000, 340000, ARRAY['Mushola', 'Parkir', 'Restoran', 'Ruang Ber-AC']::text[], 110, 'PUBLISHED', '86 days'),
    ('hostel-backpacker-karang-anyar', 'Hostel Backpacker Karang Anyar', 'akomodasi', 'Karang Anyar', 'Hostel kamar bersama untuk pelancong hemat, tersedia loker dan dapur umum.', 'Jl. Karang Anyar No. 36, Kec. Karang Anyar, Kabupaten ABC', -8.14188, 112.433715, '0839-5241-3157', '{"check_in": "14:00", "check_out": "12:00"}', 680000, 1310000, ARRAY['Restoran', 'Sarapan', 'WiFi']::text[], 80, 'DRAFT', '69 days'),
    ('terminal-wisata-sukamaju', 'Terminal Wisata Sukamaju', 'transportasi', 'Sukamaju', 'Terminal angkutan wisata dengan rute ke pantai, air terjun, dan kebun teh.', 'Jl. Sukamaju No. 37, Kec. Sukamaju, Kabupaten ABC', -7.809167, 112.421978, '0841-1561-7290', '{"setiap_hari": "05:00-22:00"}', 135000, 135000, ARRAY['Pembayaran Non-Tunai', 'Toilet']::text[], 240, 'PUBLISHED', '50 days'),
    ('rental-motor-pesisir', 'Rental Motor Pesisir', 'transportasi', 'Pesisir Barat', 'Sewa motor harian lengkap dengan helm dan jas hujan.', 'Jl. Pesisir Barat No. 38, Kec. Pesisir Barat, Kabupaten ABC', -8.117692, 112.863073, '0818-3261-1726', '{"setiap_hari": "05:00-22:00"}', NULL, NULL, ARRAY['Parkir', 'Pembayaran Non-Tunai', 'Ruang Tunggu', 'Toilet']::text[], 170, 'PUBLISHED', '15 days'),
    ('perahu-wisata-danau-biru', 'Perahu Wisata Danau Biru', 'transportasi', 'Lembah Hijau', 'Perahu kayu untuk berkeliling danau selama 30 menit bersama pengemudi.', 'Jl. Lembah Hijau No. 39, Kec. Lembah Hijau, Kabupaten ABC', -8.18426, 112.874659, '0825-1528-7157', '{"setiap_hari": "05:00-22:00"}', 200000, 290000, ARRAY['Pembayaran Non-Tunai', 'Ruang Tunggu']::text[], 100, 'PUBLISHED', '43 days'),
    ('shuttle-bandara-kota-lama', 'Shuttle Bandara Kota Lama', 'transportasi', 'Kota Lama', 'Layanan antar jemput bandara ke hotel-hotel di pusat kota.', 'Jl. Kota Lama No. 40, Kec. Kota Lama, Kabupaten ABC', -7.750504, 112.499797, '0819-3308-4346', '{"setiap_hari": "05:00-22:00"}', 40000, 50000, ARRAY['Parkir', 'Toilet']::text[], 180, 'VERIFIED', '83 days'),
    ('pemandu-trekking-coban-sewu', 'Pemandu Trekking Coban Sewu', 'jasa-pemandu', 'Lembah Hijau', 'Pemandu lokal bersertifikat untuk jalur trekking air terjun dan hutan.', 'Jl. Lembah Hijau No. 41, Kec. Lembah Hijau, Kabupaten ABC', -7.768912, 112.584236, '0836-9601-4769', '{"setiap_hari": "07:00-17:00", "catatan": "booking H-1"}', 195000, 295000, ARRAY['Pemandu Bersertifikat', 'Peralatan Keselamatan']::text[], NULL, 'PUBLISHED', '38 days'),
    ('pemandu-selam-karang-bolong', 'Pemandu Selam Karang Bolong', 'jasa-pemandu', 'Pesisir Barat', 'Instruktur selam berlisensi, tersedia paket untuk pemula dan penyelam berpengalaman.', 'Jl. Pesisir Barat No. 42, Kec. Pesisir Barat, Kabupaten ABC', -8.143387, 112.339557, '0826-8591-4665', '{"setiap_hari": "07:00-17:00", "catatan": "booking H-1"}', 245000, 245000, ARRAY['Asuransi', 'Peralatan Keselamatan']::text[], NULL, 'PUBLISHED', '6 days'),
    ('tour-guide-sejarah-kota-lama', 'Tour Guide Sejarah Kota Lama', 'jasa-pemandu', 'Kota Lama', 'Pemandu wisata sejarah keliling benteng, museum, dan bangunan tua.', 'Jl. Kota Lama No. 43, Kec. Kota Lama, Kabupaten ABC', -7.812856, 112.404779, '0812-1434-3068', '{"setiap_hari": "07:00-17:00", "catatan": "booking H-1"}', 150000, 290000, ARRAY['Asuransi', 'Pemandu Bersertifikat', 'Peralatan Keselamatan']::text[], NULL, 'PUBLISHED', '20 days'),
    ('jasa-fotografer-wisata-bukit-bintang', 'Jasa Fotografer Wisata Bukit Bintang', 'jasa-pemandu', 'Bukit Indah', 'Fotografer profesional untuk foto prewedding dan foto keluarga di spot wisata.', 'Jl. Bukit Indah No. 44, Kec. Bukit Indah, Kabupaten ABC', -7.998258, 112.609691, '0812-5622-5648', '{"setiap_hari": "07:00-17:00", "catatan": "booking H-1"}', 285000, 495000, ARRAY['Asuransi', 'Pemandu Bersertifikat', 'Peralatan Keselamatan']::text[], NULL, 'PUBLISHED', '89 days'),
    ('paralayang-bukit-bintang', 'Paralayang Bukit Bintang', 'kegiatan-wisata', 'Bukit Indah', 'Terbang tandem paralayang bersama pilot berpengalaman selama 15 menit.', 'Jl. Bukit Indah No. 45, Kec. Bukit Indah, Kabupaten ABC', -8.06533, 112.784446, '0845-8998-5808', '{"setiap_hari": "08:00-16:00"}', 185000, 460000, ARRAY['Parkir', 'Pemandu Bersertifikat', 'Ruang Ganti']::text[], 140, 'PUBLISHED', '64 days'),
    ('rafting-sungai-lembah-hijau', 'Rafting Sungai Lembah Hijau', 'kegiatan-wisata', 'Lembah Hijau', 'Arung jeram sepanjang 8 km dengan jeram kelas dua dan tiga.', 'Jl. Lembah Hijau No. 46, Kec. Lembah Hijau, Kabupaten ABC', -7.915478, 112.617015, '0835-3807-9041', '{"setiap_hari": "08:00-16:00"}', 235000, 235000, ARRAY['Parkir', 'Pemandu Bersertifikat', 'Peralatan Keselamatan', 'Ruang Ganti', 'Toilet']::text[], 40, 'PUBLISHED', '70 days'),
    ('snorkeling-tanjung-sari', 'Snorkeling Tanjung Sari', 'kegiatan-wisata', 'Tanjung Sari', 'Paket snorkeling melihat terumbu karang dan ikan warna-warni, alat sudah termasuk.', 'Jl. Tanjung Sari No. 47, Kec. Tanjung Sari, Kabupaten ABC', -7.96385, 112.632323, '0817-3452-7612', '{"setiap_hari": "08:00-16:00"}', 370000, 370000, ARRAY['Asuransi', 'Parkir', 'Toilet']::text[], 20, 'PUBLISHED', '72 days'),
    ('kelas-membatik-kampung-batik', 'Kelas Membatik Kampung Batik', 'kegiatan-wisata', 'Sukamaju', 'Belajar membatik tulis selama dua jam, hasil karya boleh dibawa pulang.', 'Jl. Sukamaju No. 48, Kec. Sukamaju, Kabupaten ABC', -8.176283, 112.805256, '0851-3917-8402', '{"setiap_hari": "08:00-16:00"}', 110000, 630000, ARRAY['Pemandu Bersertifikat', 'Peralatan Keselamatan', 'Toilet']::text[], 130, 'PUBLISHED', '82 days'),
    ('camping-ground-hutan-pinus', 'Camping Ground Hutan Pinus', 'kegiatan-wisata', 'Sumber Rejo', 'Area berkemah dengan sewa tenda, kayu bakar, dan api unggun.', 'Jl. Sumber Rejo No. 49, Kec. Sumber Rejo, Kabupaten ABC', -8.164081, 112.633139, '0818-1939-4491', '{"setiap_hari": "08:00-16:00"}', 325000, 455000, ARRAY['Asuransi', 'Pemandu Bersertifikat', 'Toilet']::text[], 90, 'PUBLISHED', '84 days'),
    ('festival-budaya-kota-lama', 'Festival Budaya Kota Lama', 'kegiatan-wisata', 'Kota Lama', 'Festival tahunan berisi pawai budaya, tari tradisional, dan bazar UMKM.', 'Jl. Kota Lama No. 50, Kec. Kota Lama, Kabupaten ABC', -7.836524, 112.838651, '0835-5610-7266', '{"setiap_hari": "08:00-16:00"}', 385000, 385000, ARRAY['Asuransi', 'Ruang Ganti']::text[], 190, 'DRAFT', '89 days')
) AS v(slug, name, category_slug, district_name, description, address, lat, lng, contact,
       open_hours, price_min, price_max, facilities, capacity, status, age)
JOIN categories c ON c.slug = v.category_slug
JOIN districts d ON d.name = v.district_name
ON CONFLICT DO NOTHING;

-- ---------------------------------------------------------------------
-- 4. Foto (urutan 0 = sampul)
-- ---------------------------------------------------------------------
INSERT INTO destination_photos (destination_id, url, caption, sort_order)
SELECT d.id, v.url, v.caption, v.sort_order
FROM (VALUES
    ('pantai-pasir-putih', 'https://picsum.photos/seed/pantai-pasir-putih-1/800/600', 'Pantai Pasir Putih', 0),
    ('pantai-karang-bolong', 'https://picsum.photos/seed/pantai-karang-bolong-1/800/600', 'Pantai Karang Bolong', 0),
    ('pantai-karang-bolong', 'https://picsum.photos/seed/pantai-karang-bolong-2/800/600', 'Pantai Karang Bolong (2)', 1),
    ('pantai-tanjung-sari', 'https://picsum.photos/seed/pantai-tanjung-sari-1/800/600', 'Pantai Tanjung Sari', 0),
    ('pantai-tanjung-sari', 'https://picsum.photos/seed/pantai-tanjung-sari-2/800/600', 'Pantai Tanjung Sari (2)', 1),
    ('air-terjun-coban-sewu', 'https://picsum.photos/seed/air-terjun-coban-sewu-1/800/600', 'Air Terjun Coban Sewu', 0),
    ('air-terjun-tujuh-bidadari', 'https://picsum.photos/seed/air-terjun-tujuh-bidadari-1/800/600', 'Air Terjun Tujuh Bidadari', 0),
    ('air-terjun-tujuh-bidadari', 'https://picsum.photos/seed/air-terjun-tujuh-bidadari-2/800/600', 'Air Terjun Tujuh Bidadari (2)', 1),
    ('bukit-teletubbies', 'https://picsum.photos/seed/bukit-teletubbies-1/800/600', 'Bukit Teletubbies', 0),
    ('bukit-bintang', 'https://picsum.photos/seed/bukit-bintang-1/800/600', 'Bukit Bintang', 0),
    ('danau-biru', 'https://picsum.photos/seed/danau-biru-1/800/600', 'Danau Biru', 0),
    ('danau-biru', 'https://picsum.photos/seed/danau-biru-2/800/600', 'Danau Biru (2)', 1),
    ('telaga-warna', 'https://picsum.photos/seed/telaga-warna-1/800/600', 'Telaga Warna', 0),
    ('telaga-warna', 'https://picsum.photos/seed/telaga-warna-2/800/600', 'Telaga Warna (2)', 1),
    ('goa-lawa', 'https://picsum.photos/seed/goa-lawa-1/800/600', 'Goa Lawa', 0),
    ('goa-lawa', 'https://picsum.photos/seed/goa-lawa-2/800/600', 'Goa Lawa (2)', 1),
    ('goa-lawa', 'https://picsum.photos/seed/goa-lawa-3/800/600', 'Goa Lawa (3)', 2),
    ('goa-kristal', 'https://picsum.photos/seed/goa-kristal-1/800/600', 'Goa Kristal', 0),
    ('kebun-teh-lembah-hijau', 'https://picsum.photos/seed/kebun-teh-lembah-hijau-1/800/600', 'Kebun Teh Lembah Hijau', 0),
    ('kebun-teh-lembah-hijau', 'https://picsum.photos/seed/kebun-teh-lembah-hijau-2/800/600', 'Kebun Teh Lembah Hijau (2)', 1),
    ('hutan-pinus-sumber-rejo', 'https://picsum.photos/seed/hutan-pinus-sumber-rejo-1/800/600', 'Hutan Pinus Sumber Rejo', 0),
    ('taman-bunga-bukit-indah', 'https://picsum.photos/seed/taman-bunga-bukit-indah-1/800/600', 'Taman Bunga Bukit Indah', 0),
    ('museum-kota-lama', 'https://picsum.photos/seed/museum-kota-lama-1/800/600', 'Museum Kota Lama', 0),
    ('benteng-tua-kota-lama', 'https://picsum.photos/seed/benteng-tua-kota-lama-1/800/600', 'Benteng Tua Kota Lama', 0),
    ('benteng-tua-kota-lama', 'https://picsum.photos/seed/benteng-tua-kota-lama-2/800/600', 'Benteng Tua Kota Lama (2)', 1),
    ('desa-wisata-kampung-batik', 'https://picsum.photos/seed/desa-wisata-kampung-batik-1/800/600', 'Desa Wisata Kampung Batik', 0),
    ('desa-wisata-kampung-batik', 'https://picsum.photos/seed/desa-wisata-kampung-batik-2/800/600', 'Desa Wisata Kampung Batik (2)', 1),
    ('pemandian-air-panas-karang-anyar', 'https://picsum.photos/seed/pemandian-air-panas-karang-anyar-1/800/600', 'Pemandian Air Panas Karang Anyar', 0),
    ('pemandian-air-panas-karang-anyar', 'https://picsum.photos/seed/pemandian-air-panas-karang-anyar-2/800/600', 'Pemandian Air Panas Karang Anyar (2)', 1),
    ('mercusuar-pesisir-barat', 'https://picsum.photos/seed/mercusuar-pesisir-barat-1/800/600', 'Mercusuar Pesisir Barat', 0),
    ('mercusuar-pesisir-barat', 'https://picsum.photos/seed/mercusuar-pesisir-barat-2/800/600', 'Mercusuar Pesisir Barat (2)', 1),
    ('alun-alun-sukamaju', 'https://picsum.photos/seed/alun-alun-sukamaju-1/800/600', 'Alun-Alun Sukamaju', 0),
    ('alun-alun-sukamaju', 'https://picsum.photos/seed/alun-alun-sukamaju-2/800/600', 'Alun-Alun Sukamaju (2)', 1),
    ('sate-kambing-pak-darto', 'https://picsum.photos/seed/sate-kambing-pak-darto-1/800/600', 'Sate Kambing Pak Darto', 0),
    ('bakso-mbok-sri', 'https://picsum.photos/seed/bakso-mbok-sri-1/800/600', 'Bakso Mbok Sri', 0),
    ('bakso-mbok-sri', 'https://picsum.photos/seed/bakso-mbok-sri-2/800/600', 'Bakso Mbok Sri (2)', 1),
    ('bakso-mbok-sri', 'https://picsum.photos/seed/bakso-mbok-sri-3/800/600', 'Bakso Mbok Sri (3)', 2),
    ('seafood-pesisir-barat', 'https://picsum.photos/seed/seafood-pesisir-barat-1/800/600', 'Seafood Pesisir Barat', 0),
    ('seafood-pesisir-barat', 'https://picsum.photos/seed/seafood-pesisir-barat-2/800/600', 'Seafood Pesisir Barat (2)', 1),
    ('seafood-pesisir-barat', 'https://picsum.photos/seed/seafood-pesisir-barat-3/800/600', 'Seafood Pesisir Barat (3)', 2),
    ('kopi-lembah-hijau', 'https://picsum.photos/seed/kopi-lembah-hijau-1/800/600', 'Kopi Lembah Hijau', 0),
    ('kopi-lembah-hijau', 'https://picsum.photos/seed/kopi-lembah-hijau-2/800/600', 'Kopi Lembah Hijau (2)', 1),
    ('pasar-kuliner-kota-lama', 'https://picsum.photos/seed/pasar-kuliner-kota-lama-1/800/600', 'Pasar Kuliner Kota Lama', 0),
    ('kedai-es-kelapa-muda-tanjung', 'https://picsum.photos/seed/kedai-es-kelapa-muda-tanjung-1/800/600', 'Kedai Es Kelapa Muda Tanjung', 0),
    ('homestay-pinus-asri', 'https://picsum.photos/seed/homestay-pinus-asri-1/800/600', 'Homestay Pinus Asri', 0),
    ('hotel-kota-lama', 'https://picsum.photos/seed/hotel-kota-lama-1/800/600', 'Hotel Kota Lama', 0),
    ('villa-bukit-indah', 'https://picsum.photos/seed/villa-bukit-indah-1/800/600', 'Villa Bukit Indah', 0),
    ('glamping-telaga-warna', 'https://picsum.photos/seed/glamping-telaga-warna-1/800/600', 'Glamping Telaga Warna', 0),
    ('glamping-telaga-warna', 'https://picsum.photos/seed/glamping-telaga-warna-2/800/600', 'Glamping Telaga Warna (2)', 1),
    ('glamping-telaga-warna', 'https://picsum.photos/seed/glamping-telaga-warna-3/800/600', 'Glamping Telaga Warna (3)', 2),
    ('penginapan-pantai-pasir-putih', 'https://picsum.photos/seed/penginapan-pantai-pasir-putih-1/800/600', 'Penginapan Pantai Pasir Putih', 0),
    ('penginapan-pantai-pasir-putih', 'https://picsum.photos/seed/penginapan-pantai-pasir-putih-2/800/600', 'Penginapan Pantai Pasir Putih (2)', 1),
    ('resort-tanjung-sari', 'https://picsum.photos/seed/resort-tanjung-sari-1/800/600', 'Resort Tanjung Sari', 0),
    ('resort-tanjung-sari', 'https://picsum.photos/seed/resort-tanjung-sari-2/800/600', 'Resort Tanjung Sari (2)', 1),
    ('hostel-backpacker-karang-anyar', 'https://picsum.photos/seed/hostel-backpacker-karang-anyar-1/800/600', 'Hostel Backpacker Karang Anyar', 0),
    ('hostel-backpacker-karang-anyar', 'https://picsum.photos/seed/hostel-backpacker-karang-anyar-2/800/600', 'Hostel Backpacker Karang Anyar (2)', 1),
    ('hostel-backpacker-karang-anyar', 'https://picsum.photos/seed/hostel-backpacker-karang-anyar-3/800/600', 'Hostel Backpacker Karang Anyar (3)', 2),
    ('rental-motor-pesisir', 'https://picsum.photos/seed/rental-motor-pesisir-1/800/600', 'Rental Motor Pesisir', 0),
    ('rental-motor-pesisir', 'https://picsum.photos/seed/rental-motor-pesisir-2/800/600', 'Rental Motor Pesisir (2)', 1),
    ('perahu-wisata-danau-biru', 'https://picsum.photos/seed/perahu-wisata-danau-biru-1/800/600', 'Perahu Wisata Danau Biru', 0),
    ('shuttle-bandara-kota-lama', 'https://picsum.photos/seed/shuttle-bandara-kota-lama-1/800/600', 'Shuttle Bandara Kota Lama', 0),
    ('shuttle-bandara-kota-lama', 'https://picsum.photos/seed/shuttle-bandara-kota-lama-2/800/600', 'Shuttle Bandara Kota Lama (2)', 1),
    ('shuttle-bandara-kota-lama', 'https://picsum.photos/seed/shuttle-bandara-kota-lama-3/800/600', 'Shuttle Bandara Kota Lama (3)', 2),
    ('pemandu-trekking-coban-sewu', 'https://picsum.photos/seed/pemandu-trekking-coban-sewu-1/800/600', 'Pemandu Trekking Coban Sewu', 0),
    ('pemandu-trekking-coban-sewu', 'https://picsum.photos/seed/pemandu-trekking-coban-sewu-2/800/600', 'Pemandu Trekking Coban Sewu (2)', 1),
    ('pemandu-selam-karang-bolong', 'https://picsum.photos/seed/pemandu-selam-karang-bolong-1/800/600', 'Pemandu Selam Karang Bolong', 0),
    ('tour-guide-sejarah-kota-lama', 'https://picsum.photos/seed/tour-guide-sejarah-kota-lama-1/800/600', 'Tour Guide Sejarah Kota Lama', 0),
    ('tour-guide-sejarah-kota-lama', 'https://picsum.photos/seed/tour-guide-sejarah-kota-lama-2/800/600', 'Tour Guide Sejarah Kota Lama (2)', 1),
    ('tour-guide-sejarah-kota-lama', 'https://picsum.photos/seed/tour-guide-sejarah-kota-lama-3/800/600', 'Tour Guide Sejarah Kota Lama (3)', 2),
    ('jasa-fotografer-wisata-bukit-bintang', 'https://picsum.photos/seed/jasa-fotografer-wisata-bukit-bintang-1/800/600', 'Jasa Fotografer Wisata Bukit Bintang', 0),
    ('paralayang-bukit-bintang', 'https://picsum.photos/seed/paralayang-bukit-bintang-1/800/600', 'Paralayang Bukit Bintang', 0),
    ('paralayang-bukit-bintang', 'https://picsum.photos/seed/paralayang-bukit-bintang-2/800/600', 'Paralayang Bukit Bintang (2)', 1),
    ('rafting-sungai-lembah-hijau', 'https://picsum.photos/seed/rafting-sungai-lembah-hijau-1/800/600', 'Rafting Sungai Lembah Hijau', 0),
    ('rafting-sungai-lembah-hijau', 'https://picsum.photos/seed/rafting-sungai-lembah-hijau-2/800/600', 'Rafting Sungai Lembah Hijau (2)', 1),
    ('snorkeling-tanjung-sari', 'https://picsum.photos/seed/snorkeling-tanjung-sari-1/800/600', 'Snorkeling Tanjung Sari', 0),
    ('kelas-membatik-kampung-batik', 'https://picsum.photos/seed/kelas-membatik-kampung-batik-1/800/600', 'Kelas Membatik Kampung Batik', 0),
    ('kelas-membatik-kampung-batik', 'https://picsum.photos/seed/kelas-membatik-kampung-batik-2/800/600', 'Kelas Membatik Kampung Batik (2)', 1),
    ('kelas-membatik-kampung-batik', 'https://picsum.photos/seed/kelas-membatik-kampung-batik-3/800/600', 'Kelas Membatik Kampung Batik (3)', 2),
    ('camping-ground-hutan-pinus', 'https://picsum.photos/seed/camping-ground-hutan-pinus-1/800/600', 'Camping Ground Hutan Pinus', 0),
    ('camping-ground-hutan-pinus', 'https://picsum.photos/seed/camping-ground-hutan-pinus-2/800/600', 'Camping Ground Hutan Pinus (2)', 1),
    ('camping-ground-hutan-pinus', 'https://picsum.photos/seed/camping-ground-hutan-pinus-3/800/600', 'Camping Ground Hutan Pinus (3)', 2),
    ('festival-budaya-kota-lama', 'https://picsum.photos/seed/festival-budaya-kota-lama-1/800/600', 'Festival Budaya Kota Lama', 0)
) AS v(slug, url, caption, sort_order)
JOIN destinations d ON d.slug = v.slug
ON CONFLICT (destination_id, url) DO NOTHING;

-- ---------------------------------------------------------------------
-- 5. Keramaian (hanya destinasi PUBLISHED yang punya kapasitas)
--    SEPI < 40% kapasitas <= SEDANG < 75% <= RAMAI
-- ---------------------------------------------------------------------
INSERT INTO crowd_status (destination_id, current_visitors, level, updated_at)
SELECT d.id, v.visitors, v.level::crowd_lvl, now() - v.ago::interval
FROM (VALUES
    ('pantai-pasir-putih', 560, 'RAMAI', '80 minutes'),
    ('pantai-karang-bolong', 96, 'SEPI', '71 minutes'),
    ('pantai-tanjung-sari', 100, 'SEPI', '49 minutes'),
    ('air-terjun-coban-sewu', 1476, 'RAMAI', '37 minutes'),
    ('air-terjun-tujuh-bidadari', 276, 'SEPI', '61 minutes'),
    ('bukit-teletubbies', 533, 'SEDANG', '87 minutes'),
    ('bukit-bintang', 346, 'SEPI', '12 minutes'),
    ('danau-biru', 295, 'SEPI', '11 minutes'),
    ('telaga-warna', 1104, 'RAMAI', '1 day'),
    ('goa-lawa', 738, 'RAMAI', '60 minutes'),
    ('kebun-teh-lembah-hijau', 848, 'RAMAI', '62 minutes'),
    ('hutan-pinus-sumber-rejo', 260, 'SEPI', '116 minutes'),
    ('taman-bunga-bukit-indah', 96, 'SEPI', '1 day'),
    ('museum-kota-lama', 891, 'SEDANG', '117 minutes'),
    ('benteng-tua-kota-lama', 1530, 'RAMAI', '107 minutes'),
    ('desa-wisata-kampung-batik', 793, 'SEDANG', '35 minutes'),
    ('pemandian-air-panas-karang-anyar', 1215, 'SEDANG', '1 day'),
    ('alun-alun-sukamaju', 619, 'SEPI', '80 minutes'),
    ('sate-kambing-pak-darto', 32, 'SEDANG', '18 minutes'),
    ('bakso-mbok-sri', 33, 'SEDANG', '50 minutes'),
    ('seafood-pesisir-barat', 9, 'SEPI', '82 minutes'),
    ('kopi-lembah-hijau', 52, 'SEPI', '53 minutes'),
    ('pasar-kuliner-kota-lama', 7, 'SEPI', '52 minutes'),
    ('soto-ayam-bu-tini', 65, 'SEDANG', '16 minutes'),
    ('gudeg-mbah-karto', 104, 'RAMAI', '102 minutes'),
    ('kedai-es-kelapa-muda-tanjung', 3, 'SEPI', '84 minutes'),
    ('homestay-pinus-asri', 54, 'SEDANG', '53 minutes'),
    ('hotel-kota-lama', 36, 'RAMAI', '85 minutes'),
    ('villa-bukit-indah', 35, 'SEPI', '14 minutes'),
    ('glamping-telaga-warna', 12, 'SEPI', '44 minutes'),
    ('penginapan-pantai-pasir-putih', 10, 'SEPI', '101 minutes'),
    ('guest-house-sukamaju', 24, 'SEPI', '55 minutes'),
    ('resort-tanjung-sari', 71, 'SEDANG', '7 minutes'),
    ('terminal-wisata-sukamaju', 108, 'SEDANG', '58 minutes'),
    ('rental-motor-pesisir', 8, 'SEPI', '50 minutes'),
    ('perahu-wisata-danau-biru', 5, 'SEPI', '24 minutes'),
    ('paralayang-bukit-bintang', 77, 'SEDANG', '50 minutes'),
    ('rafting-sungai-lembah-hijau', 6, 'SEPI', '70 minutes'),
    ('snorkeling-tanjung-sari', 5, 'SEPI', '21 minutes'),
    ('kelas-membatik-kampung-batik', 84, 'SEDANG', '29 minutes'),
    ('camping-ground-hutan-pinus', 13, 'SEPI', '51 minutes')
) AS v(slug, visitors, level, ago)
JOIN destinations d ON d.slug = v.slug
ON CONFLICT (destination_id) DO NOTHING;

-- ---------------------------------------------------------------------
-- 6. Pengelola dummy memegang 5 destinasi
-- ---------------------------------------------------------------------
INSERT INTO destination_managers (user_id, destination_id)
SELECT u.id, d.id
FROM users u
JOIN destinations d ON d.slug IN ('pantai-pasir-putih', 'pantai-karang-bolong', 'air-terjun-coban-sewu', 'danau-biru', 'kebun-teh-lembah-hijau')
WHERE u.email = 'pengelola@nusawis.example.com'
ON CONFLICT DO NOTHING;

-- ---------------------------------------------------------------------
-- 7. Rating & ulasan
-- ---------------------------------------------------------------------
INSERT INTO ratings (user_id, destination_id, score, comment, created_at)
SELECT u.id, d.id, v.score, v.comment, now() - v.ago::interval
FROM (VALUES
    ('dummy07@nusawis.example.com', 'pantai-pasir-putih', 3, NULL, '14 days 12 hours'),
    ('dummy04@nusawis.example.com', 'pantai-pasir-putih', 2, 'Kurang terawat, toilet kotor.', '24 days 3 hours'),
    ('dummy06@nusawis.example.com', 'pantai-karang-bolong', 1, 'Kecewa, tidak sesuai foto.', '47 days 1 hours'),
    ('dummy10@nusawis.example.com', 'pantai-karang-bolong', 2, 'Kurang terawat, toilet kotor.', '51 days 4 hours'),
    ('dummy01@nusawis.example.com', 'pantai-karang-bolong', 2, 'Kurang terawat, toilet kotor.', '25 days 19 hours'),
    ('dummy03@nusawis.example.com', 'pantai-karang-bolong', 2, 'Kurang terawat, toilet kotor.', '3 days 18 hours'),
    ('dummy08@nusawis.example.com', 'pantai-karang-bolong', 2, 'Terlalu ramai saat akhir pekan.', '22 days 19 hours'),
    ('dummy05@nusawis.example.com', 'pantai-karang-bolong', 2, 'Kurang terawat, toilet kotor.', '15 days 1 hours'),
    ('dummy07@nusawis.example.com', 'pantai-tanjung-sari', 5, 'Pemandangannya bagus banget, bakal balik lagi.', '27 days 2 hours'),
    ('dummy01@nusawis.example.com', 'pantai-tanjung-sari', 5, NULL, '49 days 0 hours'),
    ('dummy04@nusawis.example.com', 'pantai-tanjung-sari', 3, 'Biasa saja, harga agak mahal.', '16 days 7 hours'),
    ('dummy05@nusawis.example.com', 'pantai-tanjung-sari', 4, 'Seru untuk liburan keluarga.', '2 days 23 hours'),
    ('dummy08@nusawis.example.com', 'pantai-tanjung-sari', 3, 'Lumayan, tapi akses jalannya rusak.', '25 days 16 hours'),
    ('dummy02@nusawis.example.com', 'pantai-tanjung-sari', 4, 'Seru untuk liburan keluarga.', '7 days 15 hours'),
    ('dummy09@nusawis.example.com', 'pantai-tanjung-sari', 3, NULL, '51 days 22 hours'),
    ('dummy02@nusawis.example.com', 'air-terjun-coban-sewu', 2, 'Terlalu ramai saat akhir pekan.', '13 days 21 hours'),
    ('dummy01@nusawis.example.com', 'air-terjun-coban-sewu', 2, 'Kurang terawat, toilet kotor.', '31 days 19 hours'),
    ('dummy10@nusawis.example.com', 'air-terjun-coban-sewu', 2, 'Terlalu ramai saat akhir pekan.', '34 days 13 hours'),
    ('dummy03@nusawis.example.com', 'air-terjun-coban-sewu', 3, 'Lumayan, tapi akses jalannya rusak.', '19 days 11 hours'),
    ('dummy06@nusawis.example.com', 'air-terjun-coban-sewu', 3, 'Lumayan, tapi akses jalannya rusak.', '30 days 5 hours'),
    ('dummy09@nusawis.example.com', 'air-terjun-coban-sewu', 2, 'Kurang terawat, toilet kotor.', '15 days 12 hours'),
    ('dummy07@nusawis.example.com', 'air-terjun-coban-sewu', 1, 'Pelayanan lambat dan kurang ramah.', '51 days 9 hours'),
    ('dummy10@nusawis.example.com', 'air-terjun-tujuh-bidadari', 4, 'Seru untuk liburan keluarga.', '45 days 1 hours'),
    ('dummy07@nusawis.example.com', 'air-terjun-tujuh-bidadari', 5, NULL, '44 days 21 hours'),
    ('dummy02@nusawis.example.com', 'air-terjun-tujuh-bidadari', 4, 'Bagus, cuma parkirnya agak sempit.', '3 days 5 hours'),
    ('dummy09@nusawis.example.com', 'air-terjun-tujuh-bidadari', 4, 'Bagus, cuma parkirnya agak sempit.', '56 days 10 hours'),
    ('dummy10@nusawis.example.com', 'bukit-teletubbies', 4, 'Bagus, cuma parkirnya agak sempit.', '11 days 5 hours'),
    ('dummy02@nusawis.example.com', 'bukit-teletubbies', 5, 'Pemandangannya bagus banget, bakal balik lagi.', '15 days 21 hours'),
    ('dummy09@nusawis.example.com', 'bukit-bintang', 2, 'Terlalu ramai saat akhir pekan.', '52 days 4 hours'),
    ('dummy07@nusawis.example.com', 'bukit-bintang', 3, 'Biasa saja, harga agak mahal.', '42 days 18 hours'),
    ('dummy05@nusawis.example.com', 'bukit-bintang', 2, 'Kurang terawat, toilet kotor.', '52 days 15 hours'),
    ('dummy06@nusawis.example.com', 'bukit-bintang', 1, 'Kecewa, tidak sesuai foto.', '41 days 4 hours'),
    ('dummy10@nusawis.example.com', 'bukit-bintang', 3, NULL, '54 days 19 hours'),
    ('dummy04@nusawis.example.com', 'bukit-bintang', 2, 'Kurang terawat, toilet kotor.', '5 days 2 hours'),
    ('dummy08@nusawis.example.com', 'bukit-bintang', 2, 'Terlalu ramai saat akhir pekan.', '15 days 2 hours'),
    ('dummy03@nusawis.example.com', 'bukit-bintang', 2, 'Terlalu ramai saat akhir pekan.', '53 days 15 hours'),
    ('dummy01@nusawis.example.com', 'bukit-bintang', 2, 'Kurang terawat, toilet kotor.', '49 days 20 hours'),
    ('dummy02@nusawis.example.com', 'danau-biru', 2, 'Terlalu ramai saat akhir pekan.', '6 days 20 hours'),
    ('dummy07@nusawis.example.com', 'danau-biru', 3, NULL, '55 days 3 hours'),
    ('dummy03@nusawis.example.com', 'danau-biru', 3, NULL, '18 days 3 hours'),
    ('dummy01@nusawis.example.com', 'danau-biru', 2, 'Terlalu ramai saat akhir pekan.', '38 days 23 hours'),
    ('dummy06@nusawis.example.com', 'danau-biru', 2, 'Terlalu ramai saat akhir pekan.', '20 days 2 hours'),
    ('dummy08@nusawis.example.com', 'danau-biru', 4, 'Seru untuk liburan keluarga.', '17 days 23 hours'),
    ('dummy10@nusawis.example.com', 'danau-biru', 3, NULL, '39 days 0 hours'),
    ('dummy05@nusawis.example.com', 'danau-biru', 3, 'Lumayan, tapi akses jalannya rusak.', '36 days 3 hours'),
    ('dummy05@nusawis.example.com', 'goa-lawa', 4, 'Seru untuk liburan keluarga.', '29 days 0 hours'),
    ('dummy03@nusawis.example.com', 'goa-lawa', 3, 'Lumayan, tapi akses jalannya rusak.', '22 days 19 hours'),
    ('dummy01@nusawis.example.com', 'kebun-teh-lembah-hijau', 4, NULL, '15 days 18 hours'),
    ('dummy10@nusawis.example.com', 'kebun-teh-lembah-hijau', 4, 'Bagus, cuma parkirnya agak sempit.', '25 days 1 hours'),
    ('dummy02@nusawis.example.com', 'kebun-teh-lembah-hijau', 4, NULL, '6 days 16 hours'),
    ('dummy04@nusawis.example.com', 'kebun-teh-lembah-hijau', 4, NULL, '50 days 6 hours'),
    ('dummy05@nusawis.example.com', 'kebun-teh-lembah-hijau', 3, 'Lumayan, tapi akses jalannya rusak.', '35 days 18 hours'),
    ('dummy06@nusawis.example.com', 'hutan-pinus-sumber-rejo', 4, 'Bagus, cuma parkirnya agak sempit.', '57 days 19 hours'),
    ('dummy09@nusawis.example.com', 'hutan-pinus-sumber-rejo', 4, 'Seru untuk liburan keluarga.', '46 days 19 hours'),
    ('dummy08@nusawis.example.com', 'hutan-pinus-sumber-rejo', 4, 'Bagus, cuma parkirnya agak sempit.', '27 days 19 hours'),
    ('dummy02@nusawis.example.com', 'hutan-pinus-sumber-rejo', 4, 'Recommended, datang pagi biar tidak ramai.', '21 days 21 hours'),
    ('dummy01@nusawis.example.com', 'hutan-pinus-sumber-rejo', 4, 'Seru untuk liburan keluarga.', '34 days 0 hours'),
    ('dummy10@nusawis.example.com', 'hutan-pinus-sumber-rejo', 4, 'Recommended, datang pagi biar tidak ramai.', '10 days 13 hours'),
    ('dummy04@nusawis.example.com', 'hutan-pinus-sumber-rejo', 4, 'Seru untuk liburan keluarga.', '60 days 8 hours'),
    ('dummy05@nusawis.example.com', 'hutan-pinus-sumber-rejo', 3, 'Lumayan, tapi akses jalannya rusak.', '1 days 4 hours'),
    ('dummy03@nusawis.example.com', 'hutan-pinus-sumber-rejo', 4, NULL, '45 days 20 hours'),
    ('dummy09@nusawis.example.com', 'taman-bunga-bukit-indah', 1, 'Pelayanan lambat dan kurang ramah.', '35 days 7 hours'),
    ('dummy02@nusawis.example.com', 'taman-bunga-bukit-indah', 2, 'Terlalu ramai saat akhir pekan.', '59 days 9 hours'),
    ('dummy10@nusawis.example.com', 'museum-kota-lama', 3, NULL, '57 days 20 hours'),
    ('dummy01@nusawis.example.com', 'benteng-tua-kota-lama', 4, 'Bagus, cuma parkirnya agak sempit.', '30 days 9 hours'),
    ('dummy06@nusawis.example.com', 'benteng-tua-kota-lama', 4, 'Recommended, datang pagi biar tidak ramai.', '34 days 7 hours'),
    ('dummy03@nusawis.example.com', 'desa-wisata-kampung-batik', 5, 'Luar biasa, wajib dikunjungi!', '1 days 13 hours'),
    ('dummy03@nusawis.example.com', 'alun-alun-sukamaju', 4, 'Recommended, datang pagi biar tidak ramai.', '20 days 22 hours'),
    ('dummy09@nusawis.example.com', 'alun-alun-sukamaju', 5, 'Tempatnya bersih dan pelayanannya ramah.', '32 days 10 hours'),
    ('dummy05@nusawis.example.com', 'alun-alun-sukamaju', 3, 'Biasa saja, harga agak mahal.', '49 days 8 hours'),
    ('dummy05@nusawis.example.com', 'sate-kambing-pak-darto', 4, 'Recommended, datang pagi biar tidak ramai.', '1 days 19 hours'),
    ('dummy01@nusawis.example.com', 'sate-kambing-pak-darto', 5, NULL, '55 days 5 hours'),
    ('dummy06@nusawis.example.com', 'sate-kambing-pak-darto', 3, NULL, '23 days 22 hours'),
    ('dummy02@nusawis.example.com', 'sate-kambing-pak-darto', 4, 'Seru untuk liburan keluarga.', '48 days 22 hours'),
    ('dummy09@nusawis.example.com', 'bakso-mbok-sri', 4, 'Seru untuk liburan keluarga.', '36 days 23 hours'),
    ('dummy03@nusawis.example.com', 'bakso-mbok-sri', 5, NULL, '35 days 0 hours'),
    ('dummy04@nusawis.example.com', 'bakso-mbok-sri', 4, NULL, '24 days 3 hours'),
    ('dummy07@nusawis.example.com', 'bakso-mbok-sri', 5, 'Pemandangannya bagus banget, bakal balik lagi.', '19 days 17 hours'),
    ('dummy05@nusawis.example.com', 'bakso-mbok-sri', 4, NULL, '57 days 3 hours'),
    ('dummy01@nusawis.example.com', 'bakso-mbok-sri', 4, 'Seru untuk liburan keluarga.', '52 days 3 hours'),
    ('dummy08@nusawis.example.com', 'bakso-mbok-sri', 4, 'Bagus, cuma parkirnya agak sempit.', '39 days 15 hours'),
    ('dummy02@nusawis.example.com', 'bakso-mbok-sri', 4, 'Seru untuk liburan keluarga.', '12 days 18 hours'),
    ('dummy10@nusawis.example.com', 'seafood-pesisir-barat', 3, 'Biasa saja, harga agak mahal.', '31 days 4 hours'),
    ('dummy02@nusawis.example.com', 'seafood-pesisir-barat', 4, 'Seru untuk liburan keluarga.', '19 days 11 hours'),
    ('dummy06@nusawis.example.com', 'seafood-pesisir-barat', 3, 'Biasa saja, harga agak mahal.', '3 days 1 hours'),
    ('dummy07@nusawis.example.com', 'seafood-pesisir-barat', 3, NULL, '58 days 11 hours'),
    ('dummy08@nusawis.example.com', 'seafood-pesisir-barat', 3, 'Lumayan, tapi akses jalannya rusak.', '22 days 1 hours'),
    ('dummy03@nusawis.example.com', 'seafood-pesisir-barat', 3, NULL, '35 days 17 hours'),
    ('dummy01@nusawis.example.com', 'seafood-pesisir-barat', 3, 'Biasa saja, harga agak mahal.', '32 days 4 hours'),
    ('dummy09@nusawis.example.com', 'seafood-pesisir-barat', 2, 'Terlalu ramai saat akhir pekan.', '36 days 0 hours'),
    ('dummy04@nusawis.example.com', 'seafood-pesisir-barat', 3, 'Biasa saja, harga agak mahal.', '27 days 7 hours'),
    ('dummy01@nusawis.example.com', 'pasar-kuliner-kota-lama', 5, NULL, '50 days 5 hours'),
    ('dummy09@nusawis.example.com', 'pasar-kuliner-kota-lama', 4, 'Seru untuk liburan keluarga.', '8 days 19 hours'),
    ('dummy05@nusawis.example.com', 'pasar-kuliner-kota-lama', 4, NULL, '31 days 15 hours'),
    ('dummy06@nusawis.example.com', 'pasar-kuliner-kota-lama', 5, NULL, '2 days 15 hours'),
    ('dummy04@nusawis.example.com', 'pasar-kuliner-kota-lama', 5, NULL, '37 days 15 hours'),
    ('dummy02@nusawis.example.com', 'pasar-kuliner-kota-lama', 5, 'Tempatnya bersih dan pelayanannya ramah.', '29 days 23 hours'),
    ('dummy10@nusawis.example.com', 'pasar-kuliner-kota-lama', 5, 'Pemandangannya bagus banget, bakal balik lagi.', '14 days 0 hours'),
    ('dummy07@nusawis.example.com', 'soto-ayam-bu-tini', 5, 'Tempatnya bersih dan pelayanannya ramah.', '43 days 11 hours'),
    ('dummy10@nusawis.example.com', 'soto-ayam-bu-tini', 4, 'Bagus, cuma parkirnya agak sempit.', '9 days 22 hours'),
    ('dummy03@nusawis.example.com', 'soto-ayam-bu-tini', 5, 'Luar biasa, wajib dikunjungi!', '21 days 10 hours'),
    ('dummy07@nusawis.example.com', 'gudeg-mbah-karto', 3, 'Lumayan, tapi akses jalannya rusak.', '35 days 6 hours'),
    ('dummy05@nusawis.example.com', 'kedai-es-kelapa-muda-tanjung', 3, 'Lumayan, tapi akses jalannya rusak.', '26 days 21 hours'),
    ('dummy07@nusawis.example.com', 'kedai-es-kelapa-muda-tanjung', 3, 'Biasa saja, harga agak mahal.', '55 days 6 hours'),
    ('dummy04@nusawis.example.com', 'kedai-es-kelapa-muda-tanjung', 2, 'Terlalu ramai saat akhir pekan.', '7 days 18 hours'),
    ('dummy05@nusawis.example.com', 'homestay-pinus-asri', 3, 'Biasa saja, harga agak mahal.', '40 days 15 hours'),
    ('dummy09@nusawis.example.com', 'homestay-pinus-asri', 2, 'Kurang terawat, toilet kotor.', '26 days 1 hours'),
    ('dummy02@nusawis.example.com', 'homestay-pinus-asri', 3, 'Biasa saja, harga agak mahal.', '51 days 14 hours'),
    ('dummy06@nusawis.example.com', 'homestay-pinus-asri', 3, NULL, '23 days 9 hours'),
    ('dummy07@nusawis.example.com', 'homestay-pinus-asri', 3, NULL, '59 days 11 hours'),
    ('dummy10@nusawis.example.com', 'homestay-pinus-asri', 2, 'Kurang terawat, toilet kotor.', '9 days 16 hours'),
    ('dummy04@nusawis.example.com', 'homestay-pinus-asri', 3, NULL, '33 days 11 hours'),
    ('dummy08@nusawis.example.com', 'homestay-pinus-asri', 2, 'Terlalu ramai saat akhir pekan.', '41 days 3 hours'),
    ('dummy01@nusawis.example.com', 'homestay-pinus-asri', 3, 'Lumayan, tapi akses jalannya rusak.', '25 days 22 hours'),
    ('dummy10@nusawis.example.com', 'hotel-kota-lama', 4, 'Recommended, datang pagi biar tidak ramai.', '18 days 7 hours'),
    ('dummy06@nusawis.example.com', 'hotel-kota-lama', 4, 'Bagus, cuma parkirnya agak sempit.', '13 days 14 hours'),
    ('dummy04@nusawis.example.com', 'hotel-kota-lama', 4, 'Seru untuk liburan keluarga.', '2 days 16 hours'),
    ('dummy07@nusawis.example.com', 'hotel-kota-lama', 3, NULL, '41 days 6 hours'),
    ('dummy01@nusawis.example.com', 'hotel-kota-lama', 4, NULL, '17 days 7 hours'),
    ('dummy02@nusawis.example.com', 'hotel-kota-lama', 4, NULL, '54 days 21 hours'),
    ('dummy03@nusawis.example.com', 'glamping-telaga-warna', 5, 'Pemandangannya bagus banget, bakal balik lagi.', '5 days 1 hours'),
    ('dummy04@nusawis.example.com', 'glamping-telaga-warna', 4, 'Recommended, datang pagi biar tidak ramai.', '24 days 21 hours'),
    ('dummy02@nusawis.example.com', 'glamping-telaga-warna', 3, 'Biasa saja, harga agak mahal.', '60 days 21 hours'),
    ('dummy06@nusawis.example.com', 'penginapan-pantai-pasir-putih', 5, NULL, '40 days 23 hours'),
    ('dummy10@nusawis.example.com', 'guest-house-sukamaju', 4, 'Bagus, cuma parkirnya agak sempit.', '34 days 10 hours'),
    ('dummy02@nusawis.example.com', 'guest-house-sukamaju', 4, 'Recommended, datang pagi biar tidak ramai.', '47 days 12 hours'),
    ('dummy04@nusawis.example.com', 'guest-house-sukamaju', 4, 'Recommended, datang pagi biar tidak ramai.', '31 days 8 hours'),
    ('dummy06@nusawis.example.com', 'guest-house-sukamaju', 3, NULL, '34 days 8 hours'),
    ('dummy05@nusawis.example.com', 'guest-house-sukamaju', 4, 'Recommended, datang pagi biar tidak ramai.', '58 days 3 hours'),
    ('dummy09@nusawis.example.com', 'guest-house-sukamaju', 3, 'Lumayan, tapi akses jalannya rusak.', '44 days 13 hours'),
    ('dummy07@nusawis.example.com', 'guest-house-sukamaju', 4, 'Seru untuk liburan keluarga.', '43 days 2 hours'),
    ('dummy03@nusawis.example.com', 'resort-tanjung-sari', 2, 'Terlalu ramai saat akhir pekan.', '55 days 2 hours'),
    ('dummy08@nusawis.example.com', 'resort-tanjung-sari', 3, NULL, '53 days 16 hours'),
    ('dummy10@nusawis.example.com', 'resort-tanjung-sari', 3, 'Lumayan, tapi akses jalannya rusak.', '13 days 8 hours'),
    ('dummy06@nusawis.example.com', 'resort-tanjung-sari', 3, 'Biasa saja, harga agak mahal.', '31 days 5 hours'),
    ('dummy05@nusawis.example.com', 'resort-tanjung-sari', 4, 'Recommended, datang pagi biar tidak ramai.', '24 days 0 hours'),
    ('dummy04@nusawis.example.com', 'resort-tanjung-sari', 3, NULL, '59 days 4 hours'),
    ('dummy09@nusawis.example.com', 'resort-tanjung-sari', 3, 'Biasa saja, harga agak mahal.', '54 days 2 hours'),
    ('dummy01@nusawis.example.com', 'resort-tanjung-sari', 3, 'Lumayan, tapi akses jalannya rusak.', '15 days 18 hours'),
    ('dummy06@nusawis.example.com', 'terminal-wisata-sukamaju', 2, 'Kurang terawat, toilet kotor.', '22 days 3 hours'),
    ('dummy09@nusawis.example.com', 'rental-motor-pesisir', 3, NULL, '23 days 16 hours'),
    ('dummy09@nusawis.example.com', 'perahu-wisata-danau-biru', 1, 'Pelayanan lambat dan kurang ramah.', '47 days 23 hours'),
    ('dummy05@nusawis.example.com', 'perahu-wisata-danau-biru', 1, 'Pelayanan lambat dan kurang ramah.', '27 days 22 hours'),
    ('dummy01@nusawis.example.com', 'perahu-wisata-danau-biru', 2, 'Kurang terawat, toilet kotor.', '9 days 17 hours'),
    ('dummy08@nusawis.example.com', 'perahu-wisata-danau-biru', 1, 'Pelayanan lambat dan kurang ramah.', '34 days 13 hours'),
    ('dummy04@nusawis.example.com', 'perahu-wisata-danau-biru', 2, 'Kurang terawat, toilet kotor.', '1 days 9 hours'),
    ('dummy10@nusawis.example.com', 'perahu-wisata-danau-biru', 2, 'Terlalu ramai saat akhir pekan.', '6 days 8 hours'),
    ('dummy07@nusawis.example.com', 'perahu-wisata-danau-biru', 2, 'Terlalu ramai saat akhir pekan.', '15 days 7 hours'),
    ('dummy01@nusawis.example.com', 'pemandu-trekking-coban-sewu', 3, NULL, '33 days 16 hours'),
    ('dummy05@nusawis.example.com', 'pemandu-trekking-coban-sewu', 4, 'Seru untuk liburan keluarga.', '9 days 14 hours'),
    ('dummy02@nusawis.example.com', 'pemandu-trekking-coban-sewu', 4, 'Recommended, datang pagi biar tidak ramai.', '53 days 5 hours'),
    ('dummy02@nusawis.example.com', 'pemandu-selam-karang-bolong', 3, NULL, '29 days 10 hours'),
    ('dummy10@nusawis.example.com', 'pemandu-selam-karang-bolong', 3, NULL, '27 days 5 hours'),
    ('dummy07@nusawis.example.com', 'pemandu-selam-karang-bolong', 3, NULL, '13 days 9 hours'),
    ('dummy05@nusawis.example.com', 'tour-guide-sejarah-kota-lama', 3, 'Biasa saja, harga agak mahal.', '45 days 12 hours'),
    ('dummy09@nusawis.example.com', 'tour-guide-sejarah-kota-lama', 4, NULL, '25 days 19 hours'),
    ('dummy01@nusawis.example.com', 'tour-guide-sejarah-kota-lama', 4, 'Seru untuk liburan keluarga.', '24 days 6 hours'),
    ('dummy08@nusawis.example.com', 'tour-guide-sejarah-kota-lama', 4, 'Seru untuk liburan keluarga.', '44 days 4 hours'),
    ('dummy03@nusawis.example.com', 'jasa-fotografer-wisata-bukit-bintang', 1, 'Pelayanan lambat dan kurang ramah.', '57 days 3 hours'),
    ('dummy08@nusawis.example.com', 'paralayang-bukit-bintang', 4, 'Bagus, cuma parkirnya agak sempit.', '7 days 8 hours'),
    ('dummy10@nusawis.example.com', 'rafting-sungai-lembah-hijau', 3, NULL, '41 days 17 hours'),
    ('dummy04@nusawis.example.com', 'rafting-sungai-lembah-hijau', 3, 'Biasa saja, harga agak mahal.', '53 days 15 hours'),
    ('dummy09@nusawis.example.com', 'rafting-sungai-lembah-hijau', 3, NULL, '31 days 16 hours'),
    ('dummy08@nusawis.example.com', 'rafting-sungai-lembah-hijau', 2, 'Kurang terawat, toilet kotor.', '24 days 1 hours'),
    ('dummy03@nusawis.example.com', 'snorkeling-tanjung-sari', 5, NULL, '53 days 11 hours'),
    ('dummy02@nusawis.example.com', 'snorkeling-tanjung-sari', 4, NULL, '50 days 4 hours'),
    ('dummy10@nusawis.example.com', 'snorkeling-tanjung-sari', 4, 'Seru untuk liburan keluarga.', '35 days 16 hours'),
    ('dummy07@nusawis.example.com', 'snorkeling-tanjung-sari', 4, 'Bagus, cuma parkirnya agak sempit.', '7 days 20 hours'),
    ('dummy06@nusawis.example.com', 'snorkeling-tanjung-sari', 3, NULL, '3 days 12 hours'),
    ('dummy09@nusawis.example.com', 'snorkeling-tanjung-sari', 4, 'Seru untuk liburan keluarga.', '39 days 7 hours'),
    ('dummy08@nusawis.example.com', 'snorkeling-tanjung-sari', 4, NULL, '38 days 16 hours'),
    ('dummy09@nusawis.example.com', 'kelas-membatik-kampung-batik', 4, 'Bagus, cuma parkirnya agak sempit.', '14 days 14 hours'),
    ('dummy03@nusawis.example.com', 'kelas-membatik-kampung-batik', 3, 'Biasa saja, harga agak mahal.', '48 days 6 hours'),
    ('dummy08@nusawis.example.com', 'kelas-membatik-kampung-batik', 5, 'Pemandangannya bagus banget, bakal balik lagi.', '5 days 23 hours'),
    ('dummy01@nusawis.example.com', 'kelas-membatik-kampung-batik', 5, 'Tempatnya bersih dan pelayanannya ramah.', '4 days 20 hours'),
    ('dummy04@nusawis.example.com', 'camping-ground-hutan-pinus', 4, NULL, '4 days 3 hours'),
    ('dummy05@nusawis.example.com', 'camping-ground-hutan-pinus', 5, 'Luar biasa, wajib dikunjungi!', '14 days 5 hours'),
    ('dummy01@nusawis.example.com', 'camping-ground-hutan-pinus', 4, NULL, '0 days 10 hours'),
    ('dummy09@nusawis.example.com', 'camping-ground-hutan-pinus', 4, 'Bagus, cuma parkirnya agak sempit.', '39 days 20 hours'),
    ('dummy08@nusawis.example.com', 'camping-ground-hutan-pinus', 4, 'Recommended, datang pagi biar tidak ramai.', '35 days 1 hours'),
    ('dummy10@nusawis.example.com', 'camping-ground-hutan-pinus', 4, 'Seru untuk liburan keluarga.', '14 days 2 hours'),
    ('dummy02@nusawis.example.com', 'camping-ground-hutan-pinus', 4, 'Recommended, datang pagi biar tidak ramai.', '25 days 22 hours'),
    ('dummy07@nusawis.example.com', 'camping-ground-hutan-pinus', 5, 'Luar biasa, wajib dikunjungi!', '37 days 2 hours'),
    ('dummy03@nusawis.example.com', 'camping-ground-hutan-pinus', 4, 'Bagus, cuma parkirnya agak sempit.', '41 days 9 hours')
) AS v(email, slug, score, comment, ago)
JOIN users u ON u.email = v.email
JOIN destinations d ON d.slug = v.slug
ON CONFLICT (user_id, destination_id) DO NOTHING;

-- Hitung ulang rata-rata & jumlah rating destinasi dummy dari tabel ratings
-- (sama seperti yang dilakukan API setiap ada rating baru).
UPDATE destinations d
SET avg_rating   = COALESCE(s.avg_rating, 0),
    rating_count = COALESCE(s.rating_count, 0)
FROM destinations d2
LEFT JOIN (
    SELECT destination_id, round(avg(score)::numeric, 2) AS avg_rating, count(*) AS rating_count
    FROM ratings
    GROUP BY destination_id
) s ON s.destination_id = d2.id
WHERE d.id = d2.id
  AND d.attributes ->> 'sumber' = 'dummy';

-- ---------------------------------------------------------------------
-- 8. Favorit
-- ---------------------------------------------------------------------
INSERT INTO favorites (user_id, destination_id, created_at)
SELECT u.id, d.id, now() - v.ago::interval
FROM (VALUES
    ('dummy01@nusawis.example.com', 'soto-ayam-bu-tini', '27 days'),
    ('dummy02@nusawis.example.com', 'sate-kambing-pak-darto', '28 days'),
    ('dummy02@nusawis.example.com', 'rental-motor-pesisir', '10 days'),
    ('dummy02@nusawis.example.com', 'paralayang-bukit-bintang', '14 days'),
    ('dummy03@nusawis.example.com', 'rental-motor-pesisir', '30 days'),
    ('dummy03@nusawis.example.com', 'penginapan-pantai-pasir-putih', '22 days'),
    ('dummy04@nusawis.example.com', 'pasar-kuliner-kota-lama', '0 days'),
    ('dummy04@nusawis.example.com', 'alun-alun-sukamaju', '14 days'),
    ('dummy04@nusawis.example.com', 'bukit-teletubbies', '19 days'),
    ('dummy04@nusawis.example.com', 'danau-biru', '23 days'),
    ('dummy04@nusawis.example.com', 'kelas-membatik-kampung-batik', '27 days'),
    ('dummy05@nusawis.example.com', 'seafood-pesisir-barat', '24 days'),
    ('dummy05@nusawis.example.com', 'guest-house-sukamaju', '6 days'),
    ('dummy06@nusawis.example.com', 'hotel-kota-lama', '23 days'),
    ('dummy06@nusawis.example.com', 'goa-lawa', '30 days'),
    ('dummy06@nusawis.example.com', 'taman-bunga-bukit-indah', '15 days'),
    ('dummy06@nusawis.example.com', 'alun-alun-sukamaju', '15 days'),
    ('dummy06@nusawis.example.com', 'perahu-wisata-danau-biru', '13 days'),
    ('dummy06@nusawis.example.com', 'kelas-membatik-kampung-batik', '22 days'),
    ('dummy07@nusawis.example.com', 'tour-guide-sejarah-kota-lama', '30 days'),
    ('dummy07@nusawis.example.com', 'pemandu-trekking-coban-sewu', '18 days'),
    ('dummy09@nusawis.example.com', 'hutan-pinus-sumber-rejo', '28 days'),
    ('dummy10@nusawis.example.com', 'camping-ground-hutan-pinus', '8 days'),
    ('dummy10@nusawis.example.com', 'pasar-kuliner-kota-lama', '22 days')
) AS v(email, slug, ago)
JOIN users u ON u.email = v.email
JOIN destinations d ON d.slug = v.slug
ON CONFLICT DO NOTHING;

-- ---------------------------------------------------------------------
-- 9. Pengajuan usaha (dummy01 PENDING, dummy02 APPROVED, dummy03 REJECTED)
-- ---------------------------------------------------------------------
INSERT INTO businesses (owner_id, category_id, name, description, address, contact,
                        status, reject_reason, reviewed_by, reviewed_at)
SELECT u.id, c.id, v.name, v.description, v.address, v.contact,
       v.status::biz_status, v.reject_reason,
       CASE WHEN v.status = 'PENDING' THEN NULL ELSE p.id END,
       CASE WHEN v.status = 'PENDING' THEN NULL ELSE now() - interval '1 day' END
FROM (VALUES
    ('dummy01@nusawis.example.com', 'kuliner', 'Warung Nasi Pecel Bu Rini', 'Nasi pecel sayur dengan peyek kacang, buka pagi sampai siang.', 'Jl. Sukamaju No. 12', '0812-1111-2222', 'PENDING', NULL),
    ('dummy02@nusawis.example.com', 'akomodasi', 'Homestay Kenanga', 'Dua kamar dengan kipas angin, dekat Alun-Alun Sukamaju.', 'Jl. Kenanga No. 3, Sukamaju', '0813-3333-4444', 'APPROVED', NULL),
    ('dummy03@nusawis.example.com', 'transportasi', 'Ojek Wisata Pak Budi', 'Antar jemput ke objek wisata sekitar Pesisir Barat.', NULL, '0856-5555-6666', 'REJECTED', 'Alamat usaha belum diisi dan nomor kontak tidak bisa dihubungi.')
) AS v(email, category_slug, name, description, address, contact, status, reject_reason)
JOIN users u ON u.email = v.email
JOIN categories c ON c.slug = v.category_slug
CROSS JOIN (SELECT id FROM users WHERE email = 'pengelola@nusawis.example.com') p
WHERE NOT EXISTS (SELECT 1 FROM businesses b WHERE b.owner_id = u.id AND b.name = v.name)
  -- aturan satu usaha aktif per user
  AND (v.status = 'REJECTED' OR NOT EXISTS (
        SELECT 1 FROM businesses b
        WHERE b.owner_id = u.id AND b.status IN ('PENDING', 'APPROVED')));

-- ---------------------------------------------------------------------
-- 10. Banner home
-- ---------------------------------------------------------------------
INSERT INTO banners (title, image_url, link_url, is_active, sort_order)
SELECT v.title, v.image_url, v.link_url, v.is_active, v.sort_order
FROM (VALUES
    ('Jelajahi Pantai Pesisir Barat', 'https://picsum.photos/seed/banner-pantai/1200/400', '/home/destinations?q=pantai', TRUE, 1),
    ('Promo Akhir Tahun Penginapan', 'https://picsum.photos/seed/banner-promo/1200/400', '/home/destinations?category=akomodasi', TRUE, 2),
    ('Festival Budaya (segera hadir)', 'https://picsum.photos/seed/banner-festival/1200/400', NULL, FALSE, 3)
) AS v(title, image_url, link_url, is_active, sort_order)
WHERE NOT EXISTS (SELECT 1 FROM banners b WHERE b.title = v.title);

COMMIT;


-- ---------------------------------------------------------------------
-- Cek hasil (jalankan terpisah, Ctrl+Enter):
-- ---------------------------------------------------------------------
-- SELECT status, count(*) FROM destinations WHERE attributes->>'sumber' = 'dummy' GROUP BY status;
-- SELECT c.name, count(*) FROM destinations d JOIN categories c ON c.id = d.category_id GROUP BY c.name;
-- SELECT name, avg_rating, rating_count FROM destinations ORDER BY avg_rating DESC LIMIT 10;
-- SELECT level, count(*) FROM crowd_status GROUP BY level;


-- ---------------------------------------------------------------------
-- Segarkan keramaian (data > 6 jam dianggap kedaluwarsa oleh API).
-- Hapus tanda -- lalu jalankan:
-- ---------------------------------------------------------------------
-- UPDATE crowd_status SET updated_at = now()
-- WHERE destination_id IN (SELECT id FROM destinations WHERE attributes->>'sumber' = 'dummy');


-- ---------------------------------------------------------------------
-- Menghapus SEMUA data dummy (hapus tanda -- lalu jalankan semuanya):
-- Foto, keramaian, rating, favorit, dan penugasan pengelola ikut terhapus
-- otomatis (ON DELETE CASCADE). Kategori & kecamatan tidak dihapus.
-- ---------------------------------------------------------------------
-- BEGIN;
-- DELETE FROM businesses
--  WHERE owner_id IN (SELECT id FROM users WHERE email LIKE '%@nusawis.example.com');
-- DELETE FROM destinations WHERE attributes->>'sumber' = 'dummy';
-- DELETE FROM users WHERE email LIKE '%@nusawis.example.com';
-- DELETE FROM banners WHERE title IN ('Jelajahi Pantai Pesisir Barat', 'Promo Akhir Tahun Penginapan', 'Festival Budaya (segera hadir)');
-- -- hitung ulang rating destinasi lain (rating dari user dummy ikut terhapus)
-- UPDATE destinations d
-- SET avg_rating   = COALESCE((SELECT round(avg(score)::numeric, 2) FROM ratings r WHERE r.destination_id = d.id), 0),
--     rating_count = (SELECT count(*) FROM ratings r WHERE r.destination_id = d.id);
-- COMMIT;
