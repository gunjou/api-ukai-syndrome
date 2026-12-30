# Modul landing: konten landing page (v2-landing-ukaisyndrome).
# Publik: GET /landing... (tanpa login, hanya baca). Admin: /landing/admin/... (kelola konten).
import math
import re
import uuid
from datetime import date, datetime
from functools import wraps
from io import BytesIO

import pytz
from flask import request
from flask_jwt_extended import get_jwt_identity
from flask_jwt_extended.exceptions import JWTExtendedException
from flask_restx import Namespace, Resource, reqparse
from jwt.exceptions import PyJWTError
from PIL import Image
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from werkzeug.datastructures import FileStorage

from .query import q_landing as q
from .utils.cdn import upload_image_to_cdn
from .utils.decorator import role_required
from .utils.helper import get_wib

landing_ns = Namespace("landing", description="Landing page: konten publik & pengelolaan oleh admin")


# ============================================================================ #
#                              #ANCHOR - VALIDASI                              #
# ============================================================================ #
# Tiap pemeriksa menerima nilai dari JSON, mengembalikan nilai bersih, atau raise ValueError(pesan).

INT_MAX = 2_147_483_647
SKEMA_BAHAYA = re.compile(r"^\s*(javascript|data|vbscript)\s*:", re.I)


def teks(maks=5000):
    def cek(v):
        if not isinstance(v, str) or not v.strip():
            raise ValueError("wajib berupa teks dan tidak boleh kosong")
        v = v.strip()
        if len(v) > maks:
            raise ValueError(f"maksimal {maks} karakter")
        if "\x00" in v:
            raise ValueError("mengandung karakter yang tidak didukung")
        return v
    return cek


def slug(v):
    v = teks(100)(v)
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", v):
        raise ValueError("hanya huruf kecil, angka, dan tanda hubung, mis. strategi-lulus-ukai")
    return v


def bulat(min_=0, maks=INT_MAX):
    def cek(v):
        if isinstance(v, bool) or not isinstance(v, int) or not min_ <= v <= maks:
            raise ValueError(f"harus angka bulat {min_} sampai {maks}")
        return v
    return cek


def desimal(min_, maks):
    def cek(v):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not min_ <= v <= maks:  # NaN ikut tertolak
            raise ValueError(f"harus angka {min_} sampai {maks}")
        return v
    return cek


def boolean(v):
    if not isinstance(v, bool):
        raise ValueError("harus true atau false")
    return v


def pilihan(*opsi):
    def cek(v):
        if isinstance(v, bool) or v not in opsi:
            raise ValueError(f"harus salah satu dari: {', '.join(map(str, opsi))}")
        return v
    return cek


def tanggal(v):
    try:
        return date.fromisoformat(v)
    except (TypeError, ValueError):
        raise ValueError("harus tanggal dengan format YYYY-MM-DD")


def waktu(v):
    """Waktu WIB. Nilai dengan zona waktu (mis. akhiran Z) dikonversi ke WIB."""
    try:
        w = datetime.fromisoformat(re.sub(r"Z$", "+00:00", v))
        return w.astimezone(pytz.timezone("Asia/Jakarta")).replace(tzinfo=None) if w.tzinfo else w
    except (TypeError, ValueError, OverflowError):
        raise ValueError("harus waktu dengan format YYYY-MM-DD HH:MM")


def url(v):
    v = teks(1000)(v)
    if not re.match(r"https?://[^\s]+$", v):
        raise ValueError("harus alamat http(s) yang lengkap")
    return v


def daftar(cek_item, maks=50):
    def cek(v):
        if not isinstance(v, list) or len(v) > maks:
            raise ValueError(f"harus berupa daftar, maksimal {maks} isi")
        hasil = []
        for i, item in enumerate(v, 1):
            try:
                hasil.append(cek_item(item))
            except ValueError as e:
                raise ValueError(f"nomor {i}: {e}")
        return hasil
    return cek


def objek(wajib, opsional=None):
    """Objek dengan field tertentu; field tak dikenal dibuang, field opsional yang null/kosong tidak disimpan."""
    def cek(v):
        if not isinstance(v, dict):
            raise ValueError("harus berupa objek")
        hasil = {}
        for nama, fn in {**wajib, **(opsional or {})}.items():
            nilai = v.get(nama)
            if nama not in wajib and nilai in (None, ""):
                continue
            try:
                hasil[nama] = fn(nilai)
            except ValueError as e:
                raise ValueError(f"{nama} {e}")
        return hasil
    return cek


gambar = objek({"url": url, "width": bulat(1), "height": bulat(1)}, {"alt": teks(300)})
seo = objek({}, {"judul": teks(200), "deskripsi": teks(500), "gambar": gambar, "noindex": boolean})
fitur_paket = objek({"label": teks(100)}, {"value": teks(100)})

BLOK = {
    "paragraf": objek({"text": teks(10000)}),
    "subjudul": objek({"text": teks(250)}),
    "daftar": objek({"items": daftar(teks(2000))}),
    "gambar": gambar,
}


def blok_artikel(v):
    tipe = v.get("type") if isinstance(v, dict) else None
    if not isinstance(tipe, str) or tipe not in BLOK:
        raise ValueError(f"type harus salah satu dari: {', '.join(BLOK)}")
    return {"type": tipe, **BLOK[tipe](v)}


def item_legal(v):
    return teks()(v) if isinstance(v, str) else objek({"label": teks(200), "text": teks()})(v)


bagian_legal = objek({"heading": teks(250)},
                     {"body": teks(10000), "items": daftar(item_legal), "footnote": teks()})


class Kolom:
    def __init__(self, cek, wajib=False, null=False):
        self.cek, self.wajib, self.null = cek, wajib, null


def wajib(cek):
    return Kolom(cek, wajib=True)


def boleh_null(cek):
    return Kolom(cek, null=True)


persen = bulat(0, 100)
status = Kolom(pilihan(0, 1))

KOLOM = {
    "kelulusan": {
        "label_periode": wajib(teks(50)), "tanggal_periode": wajib(tanggal),
        "persen_cbt": wajib(persen), "persen_osce": wajib(persen),
        "persen_cbt_nasional": wajib(persen), "persen_osce_nasional": wajib(persen),
        "sumber_nasional": boleh_null(teks(500)), "jumlah_peserta": wajib(bulat()), "status": status,
    },
    "program": {
        "slug": wajib(slug), "nama": wajib(teks(100)), "jumlah_pertemuan": wajib(bulat()), "favorit": Kolom(boolean),
        "fitur": Kolom(lambda v: [{"value": None, **f} for f in daftar(fitur_paket)(v)]),  # value null = dicoret
        "cocok_untuk": Kolom(daftar(teks(300))), "silabus": Kolom(daftar(teks(300))),
        "jadwal": boleh_null(teks(500)), "pesan_wa": boleh_null(teks(500)), "seo": Kolom(seo), "status": status,
    },
    "alumni": {
        "nama": wajib(teks(150)), "kampus": boleh_null(teks(150)), "foto": boleh_null(gambar),
        "label_periode": wajib(teks(50)), "id_program": boleh_null(bulat(1)), "skor": boleh_null(desimal(0, 100)),
        "kisah": wajib(teks(1000)), "izin_tampil": Kolom(boolean), "status": status,
    },
    "mentor": {
        "nama": wajib(teks(150)), "foto": boleh_null(gambar), "mode": wajib(pilihan("online", "offline")),
        "kampus": boleh_null(teks(150)), "ipk": boleh_null(desimal(0, 4)), "prestasi": Kolom(daftar(teks(300))),
        "status": status,
    },
    "modul": {
        "nama": wajib(teks(100)), "jumlah_halaman": wajib(bulat(1)), "cover": boleh_null(gambar),
        "deskripsi": boleh_null(teks(1000)), "status": status,
    },
    "kota": {
        "nama": wajib(teks(100)), "jumlah_kelompok": wajib(bulat(1)),
        "longitude": wajib(desimal(94, 142)), "latitude": wajib(desimal(-12, 7)), "status": status,
    },
    "faq": {"pertanyaan": wajib(teks(500)), "jawaban": wajib(teks(3000)), "status": status},
    "artikel": {
        "slug": wajib(slug), "judul": wajib(teks(250)), "kategori": wajib(teks(100)), "ringkasan": wajib(teks(500)),
        "cover": boleh_null(gambar), "isi": Kolom(daftar(blok_artikel, 300)), "seo": Kolom(seo),
        "terbit_pada": boleh_null(waktu), "status": status,
    },
}
KOLOM_LEGAL = {
    "judul": Kolom(teks(200)), "deskripsi": Kolom(teks(500)), "keterangan": boleh_null(teks(150)),
    "pembuka": Kolom(teks(10000)), "bagian": Kolom(daftar(bagian_legal)),
    "tombol_email": boleh_null(objek({"label": teks(100), "email": teks(200), "subject": teks(200)})), "seo": Kolom(seo),
}

# Bagian yang bisa diatur di landing_konten.
# shortcut: susunan `isi` tiap bagian belum diperiksa, tambahkan setelah form admin & landing (tahap 3-4) menetapkannya
KUNCI_KONTEN = (
    "umum", "menu", "seo", "teks", "hero", "kelulusan", "alumni", "mentor", "modul", "sebaran", "alur", "program",
    "faq", "blog", "ajakan", "aplikasi", "halaman_alumni", "halaman_blog", "halaman_artikel", "halaman_program",
    "halaman_404",
)


class InputSalah(Exception):
    def __init__(self, errors):
        self.errors = errors


def baca_json():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise InputSalah({"_": "Body harus berupa objek JSON"})
    return data


def validasi(kolom, data, baru=False):
    """Hanya kolom yang dikirim yang diproses. `baru` → kolom wajib harus ada. Kolom lain (id, created_at, ...) diabaikan."""
    hasil, errors = {}, {}
    for nama, k in kolom.items():
        if nama not in data:
            if baru and k.wajib:
                errors[nama] = "wajib diisi"
            continue
        nilai = data[nama]
        if k.null and nilai in (None, ""):
            hasil[nama] = None
            continue
        try:
            hasil[nama] = k.cek(nilai)
        except ValueError as e:
            errors[nama] = str(e)
    if errors:
        raise InputSalah(errors)
    if not hasil:
        raise InputSalah({"_": "Tidak ada data yang diubah"})
    return hasil


def periksa_konten(v, jalur="isi"):
    """Isi bebas, tetapi harus bisa disimpan sebagai JSONB dan tanpa tautan yang menjalankan skrip."""
    if isinstance(v, dict):
        for k, x in v.items():
            periksa_konten(k, jalur)
            periksa_konten(x, f"{jalur}.{k}")
    elif isinstance(v, list):
        for i, x in enumerate(v, 1):
            periksa_konten(x, f"{jalur}.{i}")
    elif isinstance(v, str) and ("\x00" in v or SKEMA_BAHAYA.match(v)):
        raise InputSalah({jalur: "mengandung karakter atau tautan yang tidak diizinkan"})
    elif isinstance(v, float) and not math.isfinite(v):
        raise InputSalah({jalur: "angka tidak valid"})


# ============================================================================ #
#                               #ANCHOR - HELPER                               #
# ============================================================================ #

BENTROK = {
    "uq_landing_program_slug": ("slug", "sudah dipakai paket lain"),
    "uq_landing_program_favorit": ("favorit", "sudah ada paket lain yang menjadi favorit"),
    "uq_landing_artikel_slug": ("slug", "sudah dipakai artikel lain"),
    "uq_landing_kota_nama": ("nama", "kota sudah ada"),
    "uq_landing_kelulusan_periode": ("tanggal_periode", "periode sudah ada"),
}


def sukses(data=None, message=None, kode=200):
    hasil = {"status": "success"}
    if message:
        hasil["message"] = message
    if data is not None:
        hasil["data"] = data
    return hasil, kode


def gagal(message, kode, errors=None):
    return {"status": "error", "message": message, **({"errors": errors} if errors else {})}, kode


def tangani_error(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except InputSalah as e:
            return gagal("Data tidak valid", 400, e.errors)
        except (JWTExtendedException, PyJWTError):  # tanpa ini flask-restx menjawab 500
            return gagal("Sesi tidak valid, silakan login ulang", 401)
        except IntegrityError as e:
            aturan = e.orig.diag.constraint_name
            if aturan in BENTROK:
                kolom, pesan = BENTROK[aturan]
                return gagal("Data bentrok dengan data lain", 409, {kolom: pesan})
            if aturan == "landing_alumni_id_program_fkey":
                return gagal("Data tidak valid", 400, {"id_program": "paket tidak ditemukan"})
            print(f"[{request.method} {request.path}] Error: {e}")
            return gagal("Data tidak valid", 400)
        except SQLAlchemyError as e:
            print(f"[{request.method} {request.path}] Error: {e}")
            return gagal("Internal server error", 500)
    return wrapper


class PublikResource(Resource):
    method_decorators = [tangani_error]


class AdminResource(Resource):
    # Dipasang di kelas agar tidak ada method admin yang lupa dijaga. Yang terakhir = lapisan terluar.
    method_decorators = [role_required("admin"), tangani_error]


def id_admin():
    return int(get_jwt_identity())


# ============================================================================ #
#                               #ANCHOR - PUBLIK                               #
# ============================================================================ #

@landing_ns.route("")
class LandingResource(PublikResource):
    @landing_ns.doc(security=[])
    def get(self):
        """Akses: publik, Konten umum + isi beranda (alumni & artikel di endpoint sendiri)"""
        return sukses(q.get_landing())


@landing_ns.route("/alumni")
class LandingAlumniResource(PublikResource):
    @landing_ns.doc(security=[])
    def get(self):
        """Akses: publik, Alumni aktif yang sudah memberi izin tampil"""
        return sukses(q.get_alumni_publik())


@landing_ns.route("/artikel")
class LandingArtikelListResource(PublikResource):
    @landing_ns.doc(security=[])
    def get(self):
        """Akses: publik, Artikel terbit, terbaru dulu, tanpa isi"""
        return sukses(q.get_artikel_publik())


@landing_ns.route("/artikel/<string:slug>")
class LandingArtikelResource(PublikResource):
    @landing_ns.doc(security=[])
    def get(self, slug):
        """Akses: publik, Satu artikel terbit + artikel terkait"""
        data = q.get_artikel_publik_by_slug(slug)
        return sukses(data) if data else gagal("Artikel tidak ditemukan", 404)


@landing_ns.route("/legal/<string:slug>")
class LandingLegalResource(PublikResource):
    @landing_ns.doc(security=[])
    def get(self, slug):
        """Akses: publik, Satu halaman legal"""
        data = q.get_legal(slug)
        return sukses(data) if data else gagal("Halaman tidak ditemukan", 404)


# ============================================================================ #
#                      #ANCHOR - ADMIN: KONTEN, LEGAL, GAMBAR                  #
# ============================================================================ #

@landing_ns.route("/admin/konten")
class AdminKontenListResource(AdminResource):
    def get(self):
        """Akses: admin, Semua konten yang sudah diisi + daftar kunci yang tersedia"""
        return sukses({"kunci_tersedia": list(KUNCI_KONTEN), "konten": q.get_list_konten()})


@landing_ns.route("/admin/konten/<string:kunci>")
class AdminKontenResource(AdminResource):
    def get(self, kunci):
        """Akses: admin, Satu bagian konten (isi kosong bila belum pernah diisi)"""
        if kunci not in KUNCI_KONTEN:
            return gagal("Bagian konten tidak dikenal", 404)
        return sukses(q.get_konten(kunci) or {"kunci": kunci, "isi": {}, "updated_at": None})

    def put(self, kunci):
        """Akses: admin, Simpan satu bagian konten. Body: {"isi": {...}} (mengganti seluruh isi bagian itu)"""
        if kunci not in KUNCI_KONTEN:
            return gagal("Bagian konten tidak dikenal", 404)
        isi = baca_json().get("isi")
        if not isinstance(isi, dict):
            raise InputSalah({"isi": "harus berupa objek"})
        periksa_konten(isi)
        return sukses(q.simpan_konten(kunci, isi, id_admin()), "Konten berhasil disimpan")


@landing_ns.route("/admin/legal")
class AdminLegalListResource(AdminResource):
    def get(self):
        """Akses: admin, Daftar halaman legal"""
        return sukses(q.get_list_legal())


@landing_ns.route("/admin/legal/<string:slug>")
class AdminLegalResource(AdminResource):
    def get(self, slug):
        """Akses: admin, Satu halaman legal"""
        data = q.get_legal(slug)
        return sukses(data) if data else gagal("Halaman tidak ditemukan", 404)

    def put(self, slug):
        """Akses: admin, Ubah isi halaman legal (slug & bahasa tidak bisa diubah: tertaut di Play Store/App Store)"""
        data = q.update_legal(slug, validasi(KOLOM_LEGAL, baca_json()), id_admin())
        return sukses(data, "Halaman berhasil disimpan") if data else gagal("Halaman tidak ditemukan", 404)


FORMAT_GAMBAR = {"JPEG": ("jpg", "image/jpeg"), "PNG": ("png", "image/png"), "WEBP": ("webp", "image/webp")}
MAKS_BYTE = 5 * 1024 * 1024

gambar_parser = reqparse.RequestParser()
gambar_parser.add_argument("file", type=FileStorage, location="files", required=True, help="JPG, PNG, atau WebP, maks. 5 MB")


def baca_gambar(isi):
    """(format, lebar, tinggi) dari isi file, bukan dari nama/ekstensinya."""
    try:
        # verify() harus dipanggil tepat setelah open dan membuat objeknya tak terpakai lagi, jadi dibuka dua kali.
        with Image.open(BytesIO(isi), formats=list(FORMAT_GAMBAR)) as img:
            img.verify()
        with Image.open(BytesIO(isi), formats=list(FORMAT_GAMBAR)) as img:
            lebar, tinggi, fmt = img.width, img.height, img.format
            # Foto HP sering disimpan miring + penanda EXIF; browser memutarnya, jadi ukuran ikut ditukar.
            if img.getexif().get(0x0112) in (5, 6, 7, 8):
                lebar, tinggi = tinggi, lebar
        return fmt, lebar, tinggi
    except Exception:  # Pillow melempar banyak jenis error untuk file rusak
        raise InputSalah({"file": "harus gambar JPG, PNG, atau WebP yang tidak rusak"})


@landing_ns.route("/admin/gambar")
class AdminGambarResource(AdminResource):
    @landing_ns.expect(gambar_parser)
    def post(self):
        """Akses: admin, Upload gambar ke CDN → {url, width, height} untuk disimpan di data terkait"""
        file = request.files.get("file")
        if not file:
            raise InputSalah({"file": "wajib diisi"})
        isi = file.stream.read(MAKS_BYTE + 1)
        if len(isi) > MAKS_BYTE:
            raise InputSalah({"file": "maksimal 5 MB"})
        fmt, lebar, tinggi = baca_gambar(isi)

        ekstensi, mime = FORMAT_GAMBAR[fmt]
        # Nama acak agar tidak menimpa gambar lain di CDN
        hasil = upload_image_to_cdn(
            FileStorage(BytesIO(isi), filename=f"landing-{uuid.uuid4().hex}.{ekstensi}", content_type=mime),
            folder="assets",  # CDN hanya menerima kategori yang terdaftar; "landing" ditolak
        )
        if not hasil["success"]:
            print(f"[POST /landing/admin/gambar] CDN: {hasil}")
            return gagal("Upload ke CDN gagal, coba lagi", 502)
        return sukses({"url": hasil["url"], "width": lebar, "height": tinggi}, "Gambar berhasil di-upload", 201)


# ============================================================================ #
#                          #ANCHOR - ADMIN: DATA DAFTAR                        #
# ============================================================================ #

def cek_artikel_terbit(data):
    if data.get("terbit_pada") and not data.get("isi"):
        raise InputSalah({"isi": "wajib diisi sebelum artikel diterbitkan"})


RUTE_DATA = f"/admin/<any({', '.join(q.ENTITAS)}):data>"


@landing_ns.route(RUTE_DATA)
class AdminDataListResource(AdminResource):
    def get(self, data):
        """Akses: admin, Semua baris termasuk nonaktif (artikel tanpa isi)"""
        return sukses(q.get_list_entitas(data))

    def post(self, data):
        """Akses: admin, Tambah data"""
        payload = validasi(KOLOM[data], baca_json(), baru=True)
        if data == "artikel":
            cek_artikel_terbit(payload)
        return sukses(q.insert_entitas(data, payload, id_admin()), "Data berhasil ditambahkan", 201)


@landing_ns.route(f"{RUTE_DATA}/<int:id_>")
class AdminDataResource(AdminResource):
    def get(self, data, id_):
        """Akses: admin, Detail satu data"""
        row = q.get_entitas(data, id_)
        return sukses(row) if row else gagal("Data tidak ditemukan", 404)

    def put(self, data, id_):
        """Akses: admin, Ubah data (cukup kirim kolom yang berubah; status 1 = aktifkan lagi)"""
        payload = validasi(KOLOM[data], baca_json())
        lama = q.get_entitas(data, id_)
        if not lama:
            return gagal("Data tidak ditemukan", 404)

        ganti_slug = "slug" in payload and payload["slug"] != lama["slug"]
        if ganti_slug and data == "program":
            return gagal("Slug paket tidak bisa diubah", 409, {"slug": "terkunci agar tautan tidak rusak"})
        if data == "artikel":
            sudah_terbit = lama["terbit_pada"] and datetime.fromisoformat(lama["terbit_pada"]) <= get_wib()
            if ganti_slug and sudah_terbit:
                return gagal("Slug artikel yang sudah terbit tidak bisa diubah", 409, {"slug": "terkunci agar tautan tidak rusak"})
            cek_artikel_terbit({**lama, **payload})

        return sukses(q.update_entitas(data, id_, payload, id_admin()), "Data berhasil diubah")

    def delete(self, data, id_):
        """Akses: admin, Nonaktifkan data (soft delete)"""
        if not q.update_entitas(data, id_, {"status": 0}, id_admin()):
            return gagal("Data tidak ditemukan", 404)
        return sukses(message="Data berhasil dinonaktifkan")


@landing_ns.route(f"/admin/<any({', '.join(q.BISA_DIURUTKAN)}):data>/urutan")
class AdminUrutanResource(AdminResource):
    def put(self, data):
        """Akses: admin, Atur urutan tampil. Body: {"ids": [3, 1, 2]} berisi semua data aktif"""
        ids = baca_json().get("ids")
        try:
            ids = daftar(bulat(1), 1000)(ids)
        except ValueError as e:
            raise InputSalah({"ids": str(e)})
        if not q.update_urutan(data, ids, id_admin()):
            return gagal("Daftar sudah berubah, muat ulang halaman lalu atur lagi", 409)
        return sukses(message="Urutan berhasil disimpan")
