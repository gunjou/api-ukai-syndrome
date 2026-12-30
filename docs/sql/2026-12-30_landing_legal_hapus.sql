-- Hapus tabel halaman legal: isinya kini statis di kode v2-landing-ukaisyndrome (keputusan user 2026-12-30).
-- JALANKAN SETELAH backend tanpa legal di-deploy. Backend lama masih membaca tabel ini: GET /landing akan error 500.
BEGIN;
DROP TABLE landing_legal;
COMMIT;

-- Pemeriksaan: harus tampil 9 tabel, tanpa landing_legal.
SELECT table_name FROM information_schema.tables
WHERE table_schema = current_schema() AND table_name LIKE 'landing\_%' ORDER BY table_name;
