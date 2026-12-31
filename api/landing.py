# Modul landing: konten landing page (v2-landing-ukaisyndrome).
# Publik: GET /landing... (tanpa login, hanya baca). Admin: /landing/admin/... (kelola konten).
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

# ============================================================================ #
#                        #ANCHOR - SUSUNAN KONTEN SITUS                        #
# ============================================================================ #
# Kata di judul yang diapit *bintang* diberi stabilo. Tanda {nama} diganti angka/nama asli oleh landing.

TANDA_UMUM = {"nama_situs", "tahun", "jumlah_mentor", "jumlah_kota", "jumlah_kelompok", "jumlah_halaman"}


def kalimat(maks, *tanda):
    """Teks situs. `tanda` = tanda {…} tambahan yang hanya berlaku di teks ini."""
    boleh = TANDA_UMUM | set(tanda)

    def cek(v):
        v = teks(maks)(v)
        asing = [t for t in re.findall(r"\{([^{}]*)\}", v) if t not in boleh]
        if asing:
            raise ValueError(f"tanda {{{asing[0]}}} tidak dikenal, yang bisa dipakai: {', '.join(f'{{{t}}}' for t in sorted(boleh))}")
        return v
    return cek


def tujuan(v):
    """Tujuan tautan: "whatsapp" (nomor admin di bagian umum), bagian halaman, halaman situs, atau alamat lengkap."""
    v = teks(1000)(v)
    if not re.fullmatch(r"whatsapp|#[\w-]+|/(?![/\\])\S*|https?://\S+|mailto:\S+@\S+|tel:\+?\d+", v):
        raise ValueError("harus halaman situs (mis. /alumni) atau alamat https yang lengkap")
    return v


def pola(regex, pesan):
    def cek(v):
        v = teks(150)(v)
        if not re.fullmatch(regex, v):
            raise ValueError(pesan)
        return v
    return cek


pendek, sedang, panjang = kalimat(100), kalimat(200), kalimat(600)
tombol = objek({"label": pendek, "tujuan": tujuan})
tautan = daftar(tombol, 20)

TAMPIL = {"tampil": wajib(boolean)}
KEPALA = {"label": boleh_null(pendek), "judul": wajib(sedang), "deskripsi": boleh_null(panjang)}
KARTU = {"kartu_judul": wajib(sedang), "kartu_deskripsi": boleh_null(panjang), "tombol": boleh_null(tombol)}
GAMBAR = {"gambar": boleh_null(gambar)}  # null = ilustrasi bawaan landing

KONTEN = {
    "umum": {
        "nama_situs": wajib(teks(100)), "tagline": wajib(panjang), "logo": boleh_null(gambar), "favicon": boleh_null(gambar),
        "whatsapp": wajib(pola(r"[1-9]\d{7,14}", "harus angka dengan kode negara tanpa +, mis. 6281234567890")),
        "telepon": wajib(teks(30)), "email": wajib(pola(r"[^@\s]+@[^@\s]+\.[^@\s]+", "harus alamat email yang benar")),
        "play_store": boleh_null(url), "app_store": boleh_null(url),
        "sosial": wajib(daftar(objek({"nama": teks(50), "akun": teks(100), "url": url}), 10)), "hak_cipta": wajib(sedang),
    },
    "menu": {
        "tautan": wajib(tautan), "masuk": boleh_null(tombol),
        "layanan_judul": wajib(pendek), "layanan": wajib(tautan), "bantuan_judul": wajib(pendek), "bantuan": wajib(tautan),
        "kontak_judul": wajib(pendek),
    },
    "seo": {
        "beranda": wajib(seo), "alumni": wajib(seo), "blog": wajib(seo),
        # Dipakai paket yang kolom SEO-nya kosong
        "program_judul": wajib(kalimat(200, "paket", "pertemuan")),
        "program_deskripsi": wajib(kalimat(500, "paket", "pertemuan", "fitur")),
        "gambar_bagikan": boleh_null(gambar),
    },
    "teks": {nama: wajib(pendek) for nama in (
        "lulus", "garansi", "paling_dipilih", "paket", "pertemuan", "skor_akhir", "baca_artikel", "ikuti")}
        | {"menit_baca": wajib(kalimat(100, "menit"))},
    "hero": {
        **TAMPIL, **KEPALA, "tombol_utama": boleh_null(tombol), "tombol_kedua": boleh_null(tombol), **GAMBAR,
        "statistik": wajib(daftar(objek({"nilai": pendek, "label": pendek}), 4)),
    },
    "kelulusan": {
        **TAMPIL, **KEPALA, "judul": wajib(kalimat(200, "jumlah")),
        "label_nasional": wajib(pendek), "label_kami": wajib(pendek), "teks_jumlah": wajib(kalimat(100, "jumlah")),
        "ringkasan": boleh_null(kalimat(600, "ujian", "periode", "persen", "nasional", "peserta")),
        "judul_periode": wajib(pendek), "teks_peserta": wajib(kalimat(100, "peserta")), **GAMBAR,
    },
    "alumni": {**TAMPIL, **KEPALA, "tombol": boleh_null(tombol), "label_kartu": wajib(pendek)},
    "mentor": {**TAMPIL, **KEPALA, "label_mode": wajib(kalimat(100, "mode")), "label_ipk": wajib(pendek)},
    "modul": {**TAMPIL, **KEPALA, "label_halaman": wajib(kalimat(100, "halaman")), "label_isi": wajib(kalimat(100, "nama"))},
    "sebaran": {
        **TAMPIL, **KEPALA, "jumlah_mentor": wajib(bulat()),
        **{nama: wajib(pendek) for nama in (
            "label_mentor", "label_kelompok", "label_kota", "legenda_sedikit", "legenda_banyak", "judul_teratas", "satuan")},
        "judul_lainnya": wajib(kalimat(100, "jumlah")),
    },
    "alur": {
        **TAMPIL, "label": boleh_null(pendek), "judul": wajib(sedang),
        "langkah": wajib(daftar(objek({"judul": pendek}, {"deskripsi": panjang}), 4)),
    },
    "program": {
        **TAMPIL, **KEPALA, "teks_geser": boleh_null(pendek), "tombol_harga": wajib(kalimat(100, "paket")),
        "pesan_wa": wajib(kalimat(500, "paket")), "tombol_detail": wajib(pendek),
        "judul_termasuk": wajib(pendek), "termasuk": wajib(daftar(sedang, 20)),
        "judul_garansi": wajib(pendek), "info_garansi": boleh_null(sedang), "syarat_garansi": wajib(daftar(sedang, 20)),
        "catatan": boleh_null(sedang),
    },
    "faq": {**TAMPIL, "label": boleh_null(pendek), "judul": wajib(sedang), **KARTU},
    "blog": {**TAMPIL, **KEPALA, "tombol": boleh_null(tombol)},
    "ajakan": {
        **TAMPIL, "judul": wajib(sedang), "deskripsi": boleh_null(panjang), "tombol_utama": boleh_null(tombol),
        "tombol_kedua": boleh_null(tombol), "teks_siswa": boleh_null(sedang), **GAMBAR,
    },
    "aplikasi": {
        **TAMPIL, "judul": wajib(sedang), "deskripsi": boleh_null(panjang), "fitur": wajib(daftar(sedang, 10)),
        "label_toko": wajib(pendek), **GAMBAR,
    },
    "halaman_alumni": {
        **KEPALA, "label_jumlah": wajib(pendek), "label_periode": wajib(pendek), "label_skor": wajib(pendek),
        "filter_semua": wajib(pendek), "kosong": wajib(sedang), "tombol_kosong": wajib(pendek), **GAMBAR,
    },
    "halaman_blog": {
        **KEPALA, "kategori": wajib(daftar(teks(100), 30)), "filter_semua": wajib(pendek), "label_terbaru": wajib(pendek),
        "kosong": wajib(sedang), "tombol_kosong": wajib(pendek),
    },
    "halaman_artikel": {
        **{nama: wajib(pendek) for nama in (
            "tautan_kembali", "penulis", "tombol_bagikan", "tombol_salin", "teks_tersalin", "judul_terkait", "tautan_semua")},
        **KARTU,
    },
    "halaman_program": {
        "judul": wajib(kalimat(200, "paket", "pertemuan")),
        **{nama: wajib(pendek) for nama in (
            "tautan_kembali", "tombol_bandingkan", "label_ringkasan", "cocok_label", "cocok_judul", "silabus_label", "silabus_judul",
            "termasuk_label", "termasuk_judul")},
    },
    "halaman_404": {
        "judul": wajib(sedang), "deskripsi": boleh_null(panjang), "tombol_utama": boleh_null(tombol),
        "tombol_kedua": boleh_null(tombol), "tautan": wajib(tautan),
    },
}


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


# ============================================================================ #
#                      #ANCHOR - ADMIN: KONTEN, GAMBAR                         #
# ============================================================================ #

@landing_ns.route("/admin/konten")
class AdminKontenListResource(AdminResource):
    def get(self):
        """Akses: admin, Semua konten yang sudah diisi + daftar kunci yang tersedia"""
        return sukses({"kunci_tersedia": list(KONTEN), "konten": q.get_list_konten()})


@landing_ns.route("/admin/konten/<string:kunci>")
class AdminKontenResource(AdminResource):
    def get(self, kunci):
        """Akses: admin, Satu bagian konten (isi kosong bila belum pernah diisi)"""
        if kunci not in KONTEN:
            return gagal("Bagian konten tidak dikenal", 404)
        return sukses(q.get_konten(kunci) or {"kunci": kunci, "isi": {}, "updated_at": None})

    def put(self, kunci):
        """Akses: admin, Simpan satu bagian konten. Body: {"isi": {...}} (mengganti seluruh isi bagian itu)"""
        if kunci not in KONTEN:
            return gagal("Bagian konten tidak dikenal", 404)
        isi = baca_json().get("isi")
        if not isinstance(isi, dict):
            raise InputSalah({"isi": "harus berupa objek"})
        isi = validasi(KONTEN[kunci], isi, baru=True)
        return sukses(q.simpan_konten(kunci, isi, id_admin()), "Konten berhasil disimpan")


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
