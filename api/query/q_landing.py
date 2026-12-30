import json

from sqlalchemy import text

from ..utils.config import get_connection
from ..utils.helper import get_wib, serialize_value

# Query di modul ini sengaja TIDAK menelan error database: bila gagal, endpoint harus menjawab 500,
# bukan data kosong yang membuat landing page tampil kosong.
#
# Nama tabel/kolom di f-string hanya berasal dari kamus di bawah ini; semua nilai lewat bind parameter.

# `publik` = kolom yang boleh dibaca tanpa login (selain id).
ENTITAS = {
    "kelulusan": {
        "tabel": "landing_kelulusan", "pk": "id_kelulusan", "urut": "tanggal_periode, id_kelulusan",
        "publik": ["label_periode", "tanggal_periode", "persen_cbt", "persen_osce", "persen_cbt_nasional",
                   "persen_osce_nasional", "sumber_nasional", "jumlah_peserta"],
    },
    "program": {
        "tabel": "landing_program", "pk": "id_program", "urut": "urutan, id_program",
        "publik": ["slug", "nama", "jumlah_pertemuan", "favorit", "fitur", "cocok_untuk", "silabus", "jadwal",
                   "pesan_wa", "seo", "updated_at"],
    },
    "alumni": {"tabel": "landing_alumni", "pk": "id_alumni", "urut": "urutan, id_alumni"},
    "mentor": {
        "tabel": "landing_mentor", "pk": "id_mentor_landing", "urut": "urutan, id_mentor_landing",
        "publik": ["nama", "foto", "mode", "kampus", "ipk", "prestasi"],
    },
    "modul": {
        "tabel": "landing_modul", "pk": "id_modul_landing", "urut": "urutan, id_modul_landing",
        "publik": ["nama", "jumlah_halaman", "cover", "deskripsi"],
    },
    "kota": {
        "tabel": "landing_kota", "pk": "id_kota", "urut": "jumlah_kelompok DESC, nama",
        "publik": ["nama", "jumlah_kelompok", "longitude", "latitude"],
    },
    "faq": {
        "tabel": "landing_faq", "pk": "id_faq", "urut": "urutan, id_faq",
        "publik": ["pertanyaan", "jawaban"],
    },
    "artikel": {"tabel": "landing_artikel", "pk": "id_artikel", "urut": "terbit_pada DESC NULLS FIRST, id_artikel DESC"},
}
BISA_DIURUTKAN = ("program", "alumni", "mentor", "modul", "faq")

KOLOM_JSON = {"fitur", "cocok_untuk", "silabus", "seo", "foto", "cover", "prestasi", "isi", "bagian", "tombol_email"}


def _bind(kolom):
    return f"CAST(:{kolom} AS jsonb)" if kolom in KOLOM_JSON else f":{kolom}"


def _params(data):
    return {k: json.dumps(v) if k in KOLOM_JSON and v is not None else v for k, v in data.items()}


def _semua(conn, sql, **params):
    return [serialize_value(r) for r in conn.execute(text(sql), params).mappings()]


def _satu(conn, sql, **params):
    row = conn.execute(text(sql), params).mappings().fetchone()
    return serialize_value(row) if row else None


def menit_baca(isi):
    """Perkiraan waktu baca (±200 kata/menit), minimal 1 menit."""
    kata = sum(len(" ".join([b.get("text") or "", *b.get("items", [])]).split()) for b in isi)
    return max(1, round(kata / 200))


# ============================================================================ #
#                               #ANCHOR - PUBLIK                               #
# ============================================================================ #

def get_landing():
    """Konten umum + isi beranda. Alumni & artikel punya endpoint sendiri."""
    with get_connection().connect() as conn:
        hasil = {"konten": {r["kunci"]: r["isi"] for r in _semua(conn, "SELECT kunci, isi FROM landing_konten")}}
        for nama, e in ENTITAS.items():
            if "publik" in e:
                hasil[nama] = _semua(conn, f"""
                    SELECT {e['pk']}, {', '.join(e['publik'])}
                    FROM {e['tabel']} WHERE status = 1 ORDER BY {e['urut']}
                """)
        hasil["legal"] = _semua(conn, """
            SELECT slug, bahasa, slug_alternatif, judul, deskripsi, updated_at FROM landing_legal ORDER BY slug
        """)
        return hasil


def get_alumni_publik():
    with get_connection().connect() as conn:
        return _semua(conn, """
            SELECT a.id_alumni, a.nama, a.kampus, a.foto, a.label_periode, p.nama AS nama_program, a.skor, a.kisah
            FROM landing_alumni a
            LEFT JOIN landing_program p ON p.id_program = a.id_program
            WHERE a.status = 1 AND a.izin_tampil
            ORDER BY a.urutan, a.id_alumni
        """)


SQL_ARTIKEL_TERBIT = """
    SELECT id_artikel, slug, judul, kategori, ringkasan, cover, isi, seo, terbit_pada, updated_at
    FROM landing_artikel
    WHERE status = 1 AND terbit_pada <= :sekarang
"""


def _ringkas(artikel):
    """Artikel untuk daftar: tanpa isi, dengan waktu baca."""
    return {**{k: v for k, v in artikel.items() if k != "isi"}, "menit_baca": menit_baca(artikel["isi"])}


def get_artikel_publik():
    # shortcut: tanpa pagination, tambahkan bila artikel sudah ratusan
    with get_connection().connect() as conn:
        return [_ringkas(a) for a in _semua(
            conn, SQL_ARTIKEL_TERBIT + " ORDER BY terbit_pada DESC, id_artikel DESC", sekarang=get_wib())]


def get_artikel_publik_by_slug(slug):
    """Satu artikel terbit + `terkait`: 3 artikel lain, kategori sama didahulukan lalu terbaru."""
    with get_connection().connect() as conn:
        sekarang = get_wib()
        artikel = _satu(conn, SQL_ARTIKEL_TERBIT + " AND slug = :slug", slug=slug, sekarang=sekarang)
        if not artikel:
            return None
        terkait = _semua(conn, SQL_ARTIKEL_TERBIT + """
            AND id_artikel <> :id ORDER BY (kategori = :kategori) DESC, terbit_pada DESC, id_artikel DESC LIMIT 3
        """, sekarang=sekarang, id=artikel["id_artikel"], kategori=artikel["kategori"])
        return {**artikel, "menit_baca": menit_baca(artikel["isi"]), "terkait": [_ringkas(a) for a in terkait]}


def get_legal(slug):
    with get_connection().connect() as conn:
        return _satu(conn, """
            SELECT slug, bahasa, slug_alternatif, judul, deskripsi, keterangan, pembuka, bagian, tombol_email, seo, updated_at
            FROM landing_legal WHERE slug = :slug
        """, slug=slug)


# ============================================================================ #
#                               #ANCHOR - ADMIN                                #
# ============================================================================ #

def get_list_konten():
    with get_connection().connect() as conn:
        return _semua(conn, "SELECT kunci, isi, updated_at FROM landing_konten ORDER BY kunci")


def get_konten(kunci):
    with get_connection().connect() as conn:
        return _satu(conn, "SELECT kunci, isi, updated_at FROM landing_konten WHERE kunci = :kunci", kunci=kunci)


def simpan_konten(kunci, isi, id_admin):
    with get_connection().begin() as conn:
        return _satu(conn, """
            INSERT INTO landing_konten (kunci, isi, created_at, updated_at, updated_by)
            VALUES (:kunci, CAST(:isi AS jsonb), :now, :now, :admin)
            ON CONFLICT (kunci) DO UPDATE
            SET isi = EXCLUDED.isi, updated_at = EXCLUDED.updated_at, updated_by = EXCLUDED.updated_by
            RETURNING kunci, isi, updated_at
        """, kunci=kunci, isi=json.dumps(isi), now=get_wib(), admin=id_admin)


def get_list_entitas(nama):
    """Semua baris termasuk nonaktif (lihat kolom `status`)."""
    e = ENTITAS[nama]
    with get_connection().connect() as conn:
        rows = _semua(conn, f"SELECT * FROM {e['tabel']} ORDER BY status DESC, {e['urut']}")
    return [_ringkas(r) for r in rows] if nama == "artikel" else rows


def get_entitas(nama, id_):
    e = ENTITAS[nama]
    with get_connection().connect() as conn:
        return _satu(conn, f"SELECT * FROM {e['tabel']} WHERE {e['pk']} = :id", id=id_)


def insert_entitas(nama, data, id_admin):
    e = ENTITAS[nama]
    kolom, nilai = list(data), [_bind(k) for k in data]
    if nama in BISA_DIURUTKAN:  # data baru di urutan paling akhir
        kolom.append("urutan")
        nilai.append(f"(SELECT COALESCE(MAX(urutan), 0) + 1 FROM {e['tabel']})")
    with get_connection().begin() as conn:
        return _satu(conn, f"""
            INSERT INTO {e['tabel']} ({', '.join(kolom)}, created_at, updated_at, updated_by)
            VALUES ({', '.join(nilai)}, :_now, :_now, :_admin)
            RETURNING *
        """, **_params(data), _now=get_wib(), _admin=id_admin)


def _update(conn, tabel, pk, id_, data, id_admin):
    return _satu(conn, f"""
        UPDATE {tabel}
        SET {', '.join(f'{k} = {_bind(k)}' for k in data)}, updated_at = :_now, updated_by = :_admin
        WHERE {pk} = :_id
        RETURNING *
    """, **_params(data), _now=get_wib(), _admin=id_admin, _id=id_)


def update_entitas(nama, id_, data, id_admin):
    e = ENTITAS[nama]
    with get_connection().begin() as conn:
        return _update(conn, e["tabel"], e["pk"], id_, data, id_admin)


def update_urutan(nama, ids, id_admin):
    """False bila `ids` tidak sama persis dengan data aktif (mis. admin lain baru menambah data)."""
    e = ENTITAS[nama]
    with get_connection().begin() as conn:
        aktif = conn.execute(text(f"SELECT {e['pk']} FROM {e['tabel']} WHERE status = 1 FOR UPDATE")).scalars().all()
        if sorted(aktif) != sorted(ids):
            return False
        for urutan, id_ in enumerate(ids, 1):
            _update(conn, e["tabel"], e["pk"], id_, {"urutan": urutan}, id_admin)
        return True


def get_list_legal():
    with get_connection().connect() as conn:
        return _semua(conn, "SELECT slug, bahasa, judul, updated_at FROM landing_legal ORDER BY slug")


def update_legal(slug, data, id_admin):
    with get_connection().begin() as conn:
        return _update(conn, "landing_legal", "slug", slug, data, id_admin)
