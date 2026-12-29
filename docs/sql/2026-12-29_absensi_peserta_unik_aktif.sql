-- Aturan unik absensi peserta hanya berlaku untuk catatan aktif (status = 1),
-- supaya peserta yang catatannya dihapus bisa dicatat atau check-in lagi.
-- Sudah dijalankan di database asli 2026-12-29.
-- Tidak mengubah atau menghapus data. Jalankan dengan: psql -v ON_ERROR_STOP=1 -f <file ini>
BEGIN;

-- Batal sendiri bila tabel sedang terkunci lama; aman dijalankan ulang.
SET LOCAL lock_timeout = '5s';

CREATE UNIQUE INDEX uq_absensi_peserta_aktif
    ON absensi_peserta (id_jadwal, id_peserta)
    WHERE status = 1;

-- Aman dilepas: indeks di atas sudah menjaga keunikan catatan aktif.
ALTER TABLE absensi_peserta
    DROP CONSTRAINT uq_absensi_peserta_jadwal_peserta;

COMMIT;

-- Pemeriksaan: harus tampil uq_absensi_peserta_aktif, dan yang lama sudah tidak ada.
SELECT indexname, indexdef FROM pg_indexes WHERE tablename = 'absensi_peserta';

-- Rollback (hanya bisa selama belum ada peserta yang dicatat ulang setelah dihapus):
-- BEGIN;
-- ALTER TABLE absensi_peserta
--     ADD CONSTRAINT uq_absensi_peserta_jadwal_peserta UNIQUE (id_jadwal, id_peserta);
-- DROP INDEX uq_absensi_peserta_aktif;
-- COMMIT;
