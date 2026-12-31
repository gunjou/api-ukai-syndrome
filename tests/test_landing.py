"""Uji /landing di Postgres SEMENTARA (initdb lokal), tidak pernah menyentuh database di .env.
Dilewati bila initdb/pg_ctl/psql tidak terpasang."""
import io
import shutil
import subprocess
import sys
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import pytest
from flask import Flask
from flask_jwt_extended import JWTManager, create_access_token
from flask_restx import Api
from PIL import Image
from sqlalchemy import create_engine, text
from werkzeug.datastructures import FileStorage

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import api.landing as L  # noqa: E402
import api.query.q_landing as Q  # noqa: E402
import api.utils.cdn as cdn  # noqa: E402
from api.utils.helper import get_wib  # noqa: E402

pytestmark = pytest.mark.skipif(
    not all(map(shutil.which, ("initdb", "pg_ctl", "psql"))), reason="butuh initdb, pg_ctl, psql")

app = Flask(__name__)
app.config.update(JWT_SECRET_KEY="test-secret-test-secret-test-secret-123")
JWTManager(app)
Api(app).add_namespace(L.landing_ns, path="/landing")
client = app.test_client()


def token(role):
    with app.app_context():
        return {"Authorization": "Bearer " + create_access_token(identity="7", additional_claims={"role": role})}


ADMIN = token("admin")
FOTO = {"url": "https://cdn.example.com/a.jpg", "width": 400, "height": 500}
PROGRAM = {"slug": "gold", "nama": "Gold", "jumlah_pertemuan": 73}
KELULUSAN = {"label_periode": "Agustus 2026", "tanggal_periode": "2026-08-01", "persen_cbt": 93, "persen_osce": 94,
             "persen_cbt_nasional": 63, "persen_osce_nasional": 73, "jumlah_peserta": 498}
ARTIKEL = {"slug": "strategi-lulus", "judul": "Strategi", "kategori": "Tips", "ringkasan": "R",
           "isi": [{"type": "paragraf", "text": "TD < 140 mmHg"}]}


@pytest.fixture(scope="module")
def engine():
    folder = Path(tempfile.mkdtemp(prefix="pgl", dir="/tmp"))  # path socket Postgres maks ±100 karakter
    data = str(folder / "data")
    subprocess.run(["initdb", "-D", data, "-U", "uji", "-A", "trust", "-E", "UTF8", "--no-locale"], check=True, capture_output=True)
    subprocess.run(["pg_ctl", "-D", data, "-w", "-l", str(folder / "log"), "-o", f"-c listen_addresses='' -k {folder}", "start"],
                   check=True, stdout=subprocess.DEVNULL)
    try:
        psql = ["psql", "-h", str(folder), "-U", "uji", "-d", "postgres", "-v", "ON_ERROR_STOP=1"]
        subprocess.run([*psql, "-c", "CREATE TABLE users (id_user INTEGER PRIMARY KEY); INSERT INTO users VALUES (7)"],
                       check=True, capture_output=True)
        for sql in ("landing_tabel", "landing_legal_hapus"):
            subprocess.run([*psql, "-f", str(ROOT / f"docs/sql/2026-12-30_{sql}.sql")], check=True, capture_output=True)
        eng = create_engine(f"postgresql+psycopg2://uji@/postgres?host={folder}")
        yield eng
        eng.dispose()
    finally:
        subprocess.run(["pg_ctl", "-D", data, "-m", "immediate", "stop"], stdout=subprocess.DEVNULL)
        shutil.rmtree(folder, ignore_errors=True)


@pytest.fixture(autouse=True)
def db(engine):
    with patch.object(Q, "get_connection", return_value=engine):
        yield engine
    with engine.begin() as c:
        tabel = [*(e["tabel"] for e in Q.ENTITAS.values()), "landing_konten"]
        c.execute(text(f"TRUNCATE {', '.join(tabel)} RESTART IDENTITY CASCADE"))


def kirim(metode, path, body=None, harap=200, headers=ADMIN):
    res = client.open(f"/landing{path}", method=metode, json=body, headers=headers)
    assert res.status_code == harap, res.get_json()
    return res.get_json()


def publik(path=""):
    return kirim("GET", path, headers={})["data"]


def test_semua_rute_admin_dijaga():
    rute = [(r.rule, m) for r in app.url_map.iter_rules() if r.rule.startswith("/landing/admin") for m in r.methods - {"HEAD", "OPTIONS"}]
    assert len(rute) == 10
    for rule, metode in rute:
        path = (rule.replace("<int:id_>", "1").replace("<string:kunci>", "hero").replace("<string:slug>", "x"))
        path = path if "<any" not in path else path[:path.index("<any")] + "faq" + path[path.index(":data>") + 6:]
        assert client.open(path, method=metode).status_code == 401, (metode, path)
        for role in ("mentor", "peserta"):
            assert client.open(path, method=metode, headers=token(role)).status_code == 403, (metode, path, role)


def test_swagger_terbentuk():
    assert client.get("/swagger.json").status_code == 200


def test_publik_kosong_dan_error_database():
    data = publik()
    assert data["konten"] == {} and data["program"] == [] and "legal" not in data
    # Database mati harus 500, bukan data kosong
    with patch.object(Q, "get_connection", return_value=create_engine("postgresql+psycopg2://x@/x?host=/tmp/tidak-ada")):
        body = kirim("GET", "", harap=500, headers={})
    assert body["message"] == "Internal server error"


def test_crud_semua_entitas():
    contoh = {
        "kelulusan": (KELULUSAN, {"persen_cbt": 95}),
        "program": ({**PROGRAM, "favorit": True, "fitur": [{"label": "Online", "value": "60x"}, {"label": "OSCE", "value": None}]}, {"nama": "G"}),
        "alumni": ({"nama": "A", "label_periode": "P", "kisah": "K", "foto": FOTO, "skor": 78.5}, {"kampus": "U"}),
        "mentor": ({"nama": "apt. M", "mode": "online", "ipk": 3.89, "prestasi": ["Cumlaude"]}, {"mode": "offline"}),
        "modul": ({"nama": "Klinis", "jumlah_halaman": 600, "cover": FOTO}, {"cover": None}),
        "kota": ({"nama": "Bandung", "jumlah_kelompok": 35, "longitude": 107.6, "latitude": -6.9}, {"jumlah_kelompok": 36}),
        "faq": ({"pertanyaan": "Q?", "jawaban": "A"}, {"jawaban": "B"}),
        "artikel": (ARTIKEL, {"judul": "Baru"}),
    }
    assert set(contoh) == set(Q.ENTITAS)
    for nama, (body, ubah) in contoh.items():
        baru = kirim("POST", f"/admin/{nama}", body, 201)["data"]
        assert {k: baru[k] for k in body} == body or nama == "kelulusan" or nama == "artikel", nama
        assert baru["updated_by"] == 7
        id_ = baru[Q.ENTITAS[nama]["pk"]]
        hasil = kirim("PUT", f"/admin/{nama}/{id_}", ubah)["data"]
        assert {k: hasil[k] for k in ubah} == ubah
        assert {k: v for k, v in hasil.items() if k not in ubah and k != "updated_at"} == \
               {k: v for k, v in baru.items() if k not in ubah and k != "updated_at"}  # kolom lain utuh
        # Hasil GET bisa dikirim balik apa adanya (alur form edit)
        kirim("PUT", f"/admin/{nama}/{id_}", kirim("GET", f"/admin/{nama}/{id_}")["data"])
        kirim("DELETE", f"/admin/{nama}/{id_}")
        assert kirim("GET", f"/admin/{nama}")["data"][0]["status"] == 0
        assert not publik().get(nama)
        kirim("PUT", f"/admin/{nama}/{id_}", {"status": 1})
        kirim("GET", f"/admin/{nama}/999", harap=404)
        kirim("PUT", f"/admin/{nama}/999", ubah, 404)
        kirim("DELETE", f"/admin/{nama}/999", harap=404)
    data = publik()
    assert all(len(data[n]) == 1 for n in contoh if n not in ("alumni", "artikel"))
    assert "updated_by" not in data["mentor"][0] and "status" not in data["mentor"][0]


def test_waktu_disimpan_wib(db):
    kirim("POST", "/admin/faq", {"pertanyaan": "Q", "jawaban": "A"}, 201)
    with db.connect() as c:
        dibuat = c.execute(text("SELECT created_at FROM landing_faq")).scalar()
    assert abs(get_wib() - dibuat) < timedelta(minutes=1)
    assert L.waktu("2026-12-30T03:00:00.000Z").hour == 10
    assert L.waktu("2026-12-30 03:00").hour == 3


def test_validasi():
    errors = kirim("POST", "/admin/kelulusan", {"persen_cbt": 101, "tanggal_periode": "2026-13-01"}, 400)["errors"]
    assert {"label_periode", "persen_cbt", "tanggal_periode", "jumlah_peserta"} <= set(errors)
    salah = [
        ("program", {**PROGRAM, "slug": "Gold Baru"}, "slug"),
        ("program", {**PROGRAM, "jumlah_pertemuan": True}, "jumlah_pertemuan"),
        ("program", {**PROGRAM, "fitur": [{"value": "x"}]}, "fitur"),
        ("mentor", {"nama": "M", "mode": "keduanya"}, "mode"),
        ("mentor", {"nama": "M", "mode": "online", "foto": {**FOTO, "url": "javascript:alert(1)"}}, "foto"),
        ("mentor", {"nama": "  ", "mode": "online"}, "nama"),
        ("kota", {"nama": "X", "jumlah_kelompok": 1, "longitude": -6.9, "latitude": 107.6}, "longitude"),
        ("artikel", {**ARTIKEL, "isi": [{"type": "html", "text": "<b>"}]}, "isi"),
        ("artikel", {**ARTIKEL, "isi": [], "terbit_pada": "2026-01-01 08:00"}, "isi"),
        ("alumni", {"nama": "A", "label_periode": "P", "kisah": "K", "id_program": 99}, "id_program"),
        ("faq", {"pertanyaan": "a\u0000b", "jawaban": "x"}, "pertanyaan"),
    ]
    for nama, body, kolom in salah:
        assert kolom in kirim("POST", f"/admin/{nama}", body, 400)["errors"], (nama, kolom)
    kirim("POST", "/admin/faq", [1], 400)
    kirim("POST", "/admin/tidak-ada", {}, 404)


def test_bentrok():
    kirim("POST", "/admin/program", {**PROGRAM, "favorit": True}, 201)
    assert "slug" in kirim("POST", "/admin/program", PROGRAM, 409)["errors"]
    assert "favorit" in kirim("POST", "/admin/program", {**PROGRAM, "slug": "silver", "favorit": True}, 409)["errors"]
    kirim("POST", "/admin/kelulusan", KELULUSAN, 201)
    assert "tanggal_periode" in kirim("POST", "/admin/kelulusan", KELULUSAN, 409)["errors"]


def test_alumni_hanya_yang_berizin():
    id_program = kirim("POST", "/admin/program", PROGRAM, 201)["data"]["id_program"]
    id_ = kirim("POST", "/admin/alumni", {"nama": "A", "label_periode": "P", "kisah": "K", "id_program": id_program}, 201)["data"]["id_alumni"]
    assert publik("/alumni") == []
    kirim("PUT", f"/admin/alumni/{id_}", {"izin_tampil": True})
    alumni, = publik("/alumni")
    assert alumni["nama_program"] == "Gold" and "izin_tampil" not in alumni


def test_artikel_draft_terjadwal_terbit():
    id_ = kirim("POST", "/admin/artikel", ARTIKEL, 201)["data"]["id_artikel"]

    def tampil():
        ada = client.get("/landing/artikel/strategi-lulus").status_code == 200
        assert ada == bool(publik("/artikel"))
        return ada

    assert not tampil()  # draft
    kirim("PUT", f"/admin/artikel/{id_}", {"terbit_pada": (get_wib() + timedelta(hours=1)).isoformat()})
    assert not tampil()  # terjadwal
    kirim("PUT", f"/admin/artikel/{id_}", {"slug": "strategi-lulus"})
    kirim("PUT", f"/admin/artikel/{id_}", {"terbit_pada": (get_wib() - timedelta(minutes=1)).isoformat()})
    assert tampil()
    assert publik("/artikel/strategi-lulus")["isi"][0]["text"] == "TD < 140 mmHg"
    assert "isi" not in publik("/artikel")[0] and publik("/artikel")[0]["menit_baca"] == 1
    kirim("PUT", f"/admin/artikel/{id_}", {"slug": "lain"}, 409)
    kirim("PUT", f"/admin/artikel/{id_}", {"isi": []}, 400)
    kirim("DELETE", f"/admin/artikel/{id_}")
    assert not tampil()


def test_artikel_terkait_kategori_sama_dulu():
    for i, kategori in enumerate(["Tips", "OSCE", "OSCE", "OSCE", "Tips"]):
        kirim("POST", "/admin/artikel", {**ARTIKEL, "slug": f"a-{i}", "kategori": kategori, "terbit_pada": f"2026-01-0{i + 1} 08:00"}, 201)
    assert [a["slug"] for a in publik("/artikel/a-0")["terkait"]] == ["a-4", "a-3", "a-2"]


def test_slug_program_terkunci():
    id_ = kirim("POST", "/admin/program", PROGRAM, 201)["data"]["id_program"]
    kirim("PUT", f"/admin/program/{id_}", {"slug": "gold-baru"}, 409)


def test_urutan():
    for i in range(3):
        kirim("POST", "/admin/faq", {"pertanyaan": f"Q{i}", "jawaban": "A"}, 201)
    assert [f["pertanyaan"] for f in publik()["faq"]] == ["Q0", "Q1", "Q2"]
    kirim("PUT", "/admin/faq/urutan", {"ids": [3, 1, 2]})
    assert [f["pertanyaan"] for f in publik()["faq"]] == ["Q2", "Q0", "Q1"]
    for ids in ([1, 2], [1, 2, 2], [1, 2, 4]):
        kirim("PUT", "/admin/faq/urutan", {"ids": ids}, 409)
    kirim("PUT", "/admin/faq/urutan", {"ids": "1"}, 400)


def test_konten_awal_lolos_aturan(engine):
    """SQL isi awal: semua bagian terisi, lolos validasi tanpa ada yang terbuang, dan tidak menimpa bila dijalankan ulang."""
    def jalankan():
        subprocess.run(["psql", "-h", engine.url.query["host"], "-U", "uji", "-d", "postgres", "-v", "ON_ERROR_STOP=1",
                        "-f", str(ROOT / "docs/sql/2026-12-30_landing_konten_awal.sql")], check=True, capture_output=True)
    jalankan()
    awal = publik()["konten"]
    assert set(awal) == set(L.KONTEN)
    for kunci, isi in awal.items():
        assert set(isi) == set(L.KONTEN[kunci]), kunci
        assert kirim("PUT", f"/admin/konten/{kunci}", {"isi": isi})["data"]["isi"] == isi
    kirim("PUT", "/admin/konten/blog", {"isi": {"tampil": False, "judul": "Diubah"}})
    jalankan()
    assert publik()["konten"]["blog"] == {"tampil": False, "judul": "Diubah"}


def test_konten():
    assert kirim("GET", "/admin/konten/blog")["data"]["isi"] == {}
    benar = {"tampil": True, "judul": "Untuk *apoteker* di {jumlah_kota} kota"}
    kirim("PUT", "/admin/konten/blog", {"isi": {**benar, "label": "Lama"}})
    kirim("PUT", "/admin/konten/blog", {"isi": {**benar, "tidak_dikenal": 1}})
    assert publik()["konten"] == {"blog": benar}  # seluruh bagian diganti
    kirim("PUT", "/admin/konten/tidak-ada", {"isi": {}}, 404)
    kirim("PUT", "/admin/konten/blog", {"isi": []}, 400)
    assert set(kirim("PUT", "/admin/konten/blog", {"isi": {}}, 400)["errors"]) == {"tampil", "judul"}
    for kolom, nilai in (("judul", ""), ("judul", "Ada {jumlah_kotaa}"), ("judul", "Paket {paket}"), ("tampil", 1), ("tombol", {"label": "Klik"})):
        assert kolom in kirim("PUT", "/admin/konten/blog", {"isi": {**benar, kolom: nilai}}, 400)["errors"], (kolom, nilai)


def test_tujuan_tautan():
    for v in ("whatsapp", "/", "/#program", "#faq", "/program/gold", "https://x.id/a?b=1", "mailto:a@x.id", "tel:+62812"):
        assert L.tujuan(v) == v
    for v in (" JavaScript:alert(1)", "data:text/html,x", "//jahat.com", "/\\jahat.com", "alumni", "https://a b", "/a\njavascript:x"):
        with pytest.raises(ValueError):
            L.tujuan(v)


def berkas(fmt="JPEG", ukuran=(40, 20), exif=None):
    buf = io.BytesIO()
    Image.new("RGB", ukuran).save(buf, fmt, **({"exif": exif} if exif else {}))
    return buf.getvalue()


def test_folder_cdn():
    """Folder CDN ditentukan alamatnya; pemanggil lama (tanpa folder) tetap ke tryout."""
    for kwargs, akhiran in (({}, "/tryout"), ({"folder": "assets"}, "/assets")):
        with patch.object(cdn.requests, "post") as post:
            post.return_value.json.return_value = {"url": "https://cdn/x.jpg"}
            assert cdn.upload_image_to_cdn(FileStorage(io.BytesIO(b"x"), filename="a.jpg"), **kwargs)["success"]
        assert post.call_args.args[0].endswith(akhiran)


def test_upload_gambar():
    def upload(isi, nama="foto.jpg"):
        return client.post("/landing/admin/gambar", headers=ADMIN, data={"file": (io.BytesIO(isi), nama)})

    miring = Image.Exif()
    miring[0x0112] = 6
    with patch.object(L, "upload_image_to_cdn", return_value={"success": True, "url": "https://cdn/x.jpg"}) as cdn:
        res = upload(berkas(), "../../jahat.php")
        assert res.status_code == 201 and res.get_json()["data"] == {"url": "https://cdn/x.jpg", "width": 40, "height": 20}
        file = cdn.call_args.args[0]
        assert file.filename.startswith("landing-") and file.filename.endswith(".jpg") and file.mimetype == "image/jpeg"
        assert file.read() == berkas() and cdn.call_args.kwargs == {"folder": "assets"}
        assert upload(berkas(exif=miring)).get_json()["data"]["width"] == 20  # foto HP miring
        assert upload(berkas("WEBP")).status_code == upload(berkas("PNG")).status_code == 201

        cdn.reset_mock()
        assert upload(b"<svg onload=alert(1)>", "a.png").status_code == 400
        assert upload(berkas("GIF"), "a.jpg").status_code == 400
        assert upload(berkas() + b"0" * L.MAKS_BYTE).status_code == 400
        assert client.post("/landing/admin/gambar", headers=ADMIN).status_code == 400
        cdn.assert_not_called()
    with patch.object(L, "upload_image_to_cdn", return_value={"success": False, "detail": "rahasia"}):
        res = upload(berkas())
        assert res.status_code == 502 and "rahasia" not in res.get_data(as_text=True)
