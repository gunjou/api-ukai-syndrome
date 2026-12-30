-- 10 tabel konten landing page (dikelola admin, dibaca publik lewat API).
-- Sudah dijalankan di database asli 2026-12-30.
-- Hanya membuat tabel baru; tidak mengubah atau menghapus tabel/data yang sudah ada.
-- Jalankan dengan: psql -v ON_ERROR_STOP=1 -f <file ini>
--
-- Pola kolom:
--   status     : 1 = aktif/tampil, 0 = nonaktif (soft delete, sama seperti tabel v1 lain)
--   urutan     : kecil tampil lebih dulu
--   gambar     : JSON {"url", "width", "height", "alt"}; NULL = pakai tampilan bawaan
--   seo        : JSON {"judul", "deskripsi", "gambar", "noindex"}; {} = otomatis dari isi data
--   updated_by : admin yang terakhir mengubah
--   waktu      : WIB tanpa zona waktu, WAJIB diisi backend (get_wib); now() di server ini = UTC
BEGIN;

-- Batal sendiri bila tabel users sedang terkunci lama.
SET LOCAL lock_timeout = '5s';

-- 1. Teks, menu, daftar pendek, dan SEO per bagian. Satu baris per bagian, mis. 'umum', 'menu', 'hero', 'seo_beranda'.
CREATE TABLE landing_konten (
    kunci       VARCHAR(50) PRIMARY KEY,
    isi         JSONB       NOT NULL CHECK (jsonb_typeof(isi) = 'object'),
    created_at  TIMESTAMP   NOT NULL DEFAULT now(),
    updated_at  TIMESTAMP   NOT NULL DEFAULT now(),
    updated_by  INTEGER     REFERENCES users (id_user)
);

-- 2. Bukti kelulusan per periode UKAI
CREATE TABLE landing_kelulusan (
    id_kelulusan          INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    label_periode         VARCHAR(50) NOT NULL,          -- "Agustus 2026"
    tanggal_periode       DATE        NOT NULL,          -- untuk mengurutkan
    persen_cbt            SMALLINT    NOT NULL CHECK (persen_cbt BETWEEN 0 AND 100),
    persen_osce           SMALLINT    NOT NULL CHECK (persen_osce BETWEEN 0 AND 100),
    persen_cbt_nasional   SMALLINT    NOT NULL CHECK (persen_cbt_nasional BETWEEN 0 AND 100),
    persen_osce_nasional  SMALLINT    NOT NULL CHECK (persen_osce_nasional BETWEEN 0 AND 100),
    sumber_nasional       TEXT,
    jumlah_peserta        INTEGER     NOT NULL CHECK (jumlah_peserta >= 0),
    status                SMALLINT    NOT NULL DEFAULT 1 CHECK (status IN (0, 1)),
    created_at            TIMESTAMP   NOT NULL DEFAULT now(),
    updated_at            TIMESTAMP   NOT NULL DEFAULT now(),
    updated_by            INTEGER     REFERENCES users (id_user)
);
CREATE UNIQUE INDEX uq_landing_kelulusan_periode ON landing_kelulusan (tanggal_periode) WHERE status = 1;

-- 3. Paket program (tanpa harga)
CREATE TABLE landing_program (
    id_program        INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    slug              VARCHAR(100) NOT NULL CHECK (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
    nama              VARCHAR(100) NOT NULL,
    jumlah_pertemuan  INTEGER      NOT NULL CHECK (jumlah_pertemuan >= 0),
    favorit           BOOLEAN      NOT NULL DEFAULT FALSE,
    fitur             JSONB        NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(fitur) = 'array'),    -- [{"label", "value"}], value null = dicoret
    cocok_untuk       JSONB        NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(cocok_untuk) = 'array'),
    silabus           JSONB        NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(silabus) = 'array'),
    jadwal            TEXT,
    pesan_wa          TEXT,                              -- NULL = pesan bawaan
    seo               JSONB        NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(seo) = 'object'),
    urutan            INTEGER      NOT NULL DEFAULT 0,
    status            SMALLINT     NOT NULL DEFAULT 1 CHECK (status IN (0, 1)),
    created_at        TIMESTAMP    NOT NULL DEFAULT now(),
    updated_at        TIMESTAMP    NOT NULL DEFAULT now(),
    updated_by        INTEGER      REFERENCES users (id_user)
);
CREATE UNIQUE INDEX uq_landing_program_slug ON landing_program (slug) WHERE status = 1;
-- Paling banyak satu paket "Paling dipilih".
CREATE UNIQUE INDEX uq_landing_program_favorit ON landing_program (favorit) WHERE favorit AND status = 1;

-- 4. Wall of Alumni. Tampil hanya bila status = 1 DAN izin_tampil = true.
CREATE TABLE landing_alumni (
    id_alumni      INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nama           VARCHAR(150) NOT NULL,
    kampus         VARCHAR(150),
    foto           JSONB        CHECK (jsonb_typeof(foto) = 'object' AND foto ? 'url'),
    label_periode  VARCHAR(50)  NOT NULL,
    id_program     INTEGER      REFERENCES landing_program (id_program),
    skor           NUMERIC(5, 2) CHECK (skor BETWEEN 0 AND 100),
    kisah          TEXT         NOT NULL,
    izin_tampil    BOOLEAN      NOT NULL DEFAULT FALSE,
    urutan         INTEGER      NOT NULL DEFAULT 0,
    status         SMALLINT     NOT NULL DEFAULT 1 CHECK (status IN (0, 1)),
    created_at     TIMESTAMP    NOT NULL DEFAULT now(),
    updated_at     TIMESTAMP    NOT NULL DEFAULT now(),
    updated_by     INTEGER      REFERENCES users (id_user)
);

-- 5. Mentor yang ditampilkan (terpisah dari akun mentor di tabel users)
CREATE TABLE landing_mentor (
    id_mentor_landing  INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nama               VARCHAR(150) NOT NULL,            -- lengkap dengan gelar
    foto               JSONB        CHECK (jsonb_typeof(foto) = 'object' AND foto ? 'url'),
    mode               VARCHAR(10)  NOT NULL CHECK (mode IN ('online', 'offline')),
    kampus             VARCHAR(150),
    ipk                NUMERIC(3, 2) CHECK (ipk BETWEEN 0 AND 4),
    prestasi           JSONB        NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(prestasi) = 'array'),
    urutan             INTEGER      NOT NULL DEFAULT 0,
    status             SMALLINT     NOT NULL DEFAULT 1 CHECK (status IN (0, 1)),
    created_at         TIMESTAMP    NOT NULL DEFAULT now(),
    updated_at         TIMESTAMP    NOT NULL DEFAULT now(),
    updated_by         INTEGER      REFERENCES users (id_user)
);

-- 6. Modul fisik (terpisah dari tabel modul milik kelas)
CREATE TABLE landing_modul (
    id_modul_landing  INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nama              VARCHAR(100) NOT NULL,
    jumlah_halaman    INTEGER      NOT NULL CHECK (jumlah_halaman > 0),
    cover             JSONB        CHECK (jsonb_typeof(cover) = 'object' AND cover ? 'url'),
    deskripsi         TEXT,
    urutan            INTEGER      NOT NULL DEFAULT 0,
    status            SMALLINT     NOT NULL DEFAULT 1 CHECK (status IN (0, 1)),
    created_at        TIMESTAMP    NOT NULL DEFAULT now(),
    updated_at        TIMESTAMP    NOT NULL DEFAULT now(),
    updated_by        INTEGER      REFERENCES users (id_user)
);

-- 7. Kota di peta sebaran kelas. Batas koordinat = wilayah Indonesia, agar titik tidak keluar peta.
CREATE TABLE landing_kota (
    id_kota          INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nama             VARCHAR(100)  NOT NULL,
    jumlah_kelompok  INTEGER       NOT NULL CHECK (jumlah_kelompok > 0),
    longitude        NUMERIC(9, 6) NOT NULL CHECK (longitude BETWEEN 94 AND 142),
    latitude         NUMERIC(9, 6) NOT NULL CHECK (latitude BETWEEN -12 AND 7),
    status           SMALLINT      NOT NULL DEFAULT 1 CHECK (status IN (0, 1)),
    created_at       TIMESTAMP     NOT NULL DEFAULT now(),
    updated_at       TIMESTAMP     NOT NULL DEFAULT now(),
    updated_by       INTEGER       REFERENCES users (id_user)
);
CREATE UNIQUE INDEX uq_landing_kota_nama ON landing_kota (lower(nama)) WHERE status = 1;

-- 8. FAQ
CREATE TABLE landing_faq (
    id_faq      INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    pertanyaan  TEXT      NOT NULL,
    jawaban     TEXT      NOT NULL,
    urutan      INTEGER   NOT NULL DEFAULT 0,
    status      SMALLINT  NOT NULL DEFAULT 1 CHECK (status IN (0, 1)),
    created_at  TIMESTAMP NOT NULL DEFAULT now(),
    updated_at  TIMESTAMP NOT NULL DEFAULT now(),
    updated_by  INTEGER   REFERENCES users (id_user)
);

-- 9. Artikel. Tampil bila status = 1 DAN terbit_pada sudah lewat; NULL = draft, tanggal nanti = terjadwal.
--    isi = blok: {"type": "paragraf" | "subjudul", "text"} | {"type": "daftar", "items": []} | {"type": "gambar", "url", "width", "height", "alt"}
--    Slug dikunci oleh backend setelah terbit.
CREATE TABLE landing_artikel (
    id_artikel   INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    slug         VARCHAR(200) NOT NULL CHECK (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
    judul        VARCHAR(250) NOT NULL,
    kategori     VARCHAR(100) NOT NULL,
    ringkasan    TEXT         NOT NULL,
    cover        JSONB        CHECK (jsonb_typeof(cover) = 'object' AND cover ? 'url'),
    isi          JSONB        NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(isi) = 'array'),
    seo          JSONB        NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(seo) = 'object'),
    terbit_pada  TIMESTAMP,
    status       SMALLINT     NOT NULL DEFAULT 1 CHECK (status IN (0, 1)),
    created_at   TIMESTAMP    NOT NULL DEFAULT now(),
    updated_at   TIMESTAMP    NOT NULL DEFAULT now(),
    updated_by   INTEGER      REFERENCES users (id_user)
);
CREATE UNIQUE INDEX uq_landing_artikel_slug ON landing_artikel (slug) WHERE status = 1;

-- 10. Halaman legal (4 halaman, ID & EN). Slug tidak boleh diubah: tertaut di Play Store / App Store.
CREATE TABLE landing_legal (
    slug            VARCHAR(100) PRIMARY KEY,            -- mis. 'privacy-policy-id'
    bahasa          CHAR(2)      NOT NULL CHECK (bahasa IN ('id', 'en')),
    slug_alternatif VARCHAR(100) NOT NULL,               -- halaman yang sama dalam bahasa lain
    judul           VARCHAR(200) NOT NULL,
    deskripsi       TEXT         NOT NULL,
    keterangan      VARCHAR(150),                        -- "Tanggal berlaku: ..."
    pembuka         TEXT         NOT NULL,
    bagian          JSONB        NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(bagian) = 'array'),   -- [{"heading", "body", "items", "footnote"}]
    tombol_email    JSONB        CHECK (jsonb_typeof(tombol_email) = 'object'),                  -- {"label", "email", "subject"}
    seo             JSONB        NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(seo) = 'object'),
    created_at      TIMESTAMP    NOT NULL DEFAULT now(),
    updated_at      TIMESTAMP    NOT NULL DEFAULT now(),
    updated_by      INTEGER      REFERENCES users (id_user)
);

COMMIT;

-- Pemeriksaan: harus tampil 10 tabel.
SELECT table_name FROM information_schema.tables
WHERE table_schema = current_schema() AND table_name LIKE 'landing\_%' ORDER BY table_name;

-- Rollback (MENGHAPUS semua konten landing; tabel lain tidak tersentuh):
-- BEGIN;
-- DROP TABLE landing_alumni, landing_program, landing_konten, landing_kelulusan, landing_mentor,
--            landing_modul, landing_kota, landing_faq, landing_artikel, landing_legal;
-- COMMIT;
