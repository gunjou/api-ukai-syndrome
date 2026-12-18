import sys
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pytest
from flask import Flask
from flask_jwt_extended import JWTManager, create_access_token
from flask_restx import Api

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import api.absensi as A  # noqa: E402
import api.query.q_absensi as Q  # noqa: E402
from api.query.q_absensi import build_rekap_peserta  # noqa: E402

app = Flask(__name__)
app.config.update(JWT_SECRET_KEY="test-secret-test-secret-test-secret-123")
JWTManager(app)
Api(app).add_namespace(A.absensi_ns, path="/absensi")
with app.app_context():
    HEADERS = {"Authorization": "Bearer " + create_access_token(identity="7", additional_claims={"role": "mentor"})}


def row(id_peserta, tipe, status, jumlah):
    return {"id_peserta": id_peserta, "nama": f"P{id_peserta}", "nickname": None, "no_hp": "0812",
            "email": None, "id_kelompok": None, "nama_kelompok": None,
            "type_pertemuan": tipe, "status_kehadiran": status, "jumlah": jumlah}


def test_build_rekap_peserta():
    result = build_rekap_peserta([
        row(1, "ONLINE", "HADIR", 3),
        row(1, "ONLINE", "ALPHA", 1),
        row(1, "OFFLINE", "HADIR", 2),
        row(1, "OFFLINE", "IZIN", 2),
        row(1, "ONLINE", "BELUM", 2),  # jadwal belum dimulai
        row(1, "OFFLINE", "BELUM_DICATAT", 2),  # mentor tidak check-in, tanpa catatan
        row(2, None, None, 0),  # peserta tanpa jadwal
    ])

    p1, p2 = result
    assert (p1["total_pertemuan"], p1["terlaksana"], p1["belum_terlaksana"]) == (12, 8, 2)
    assert p1["belum_dicatat"] == 2
    assert (p1["hadir"], p1["izin"], p1["alpha"]) == (5, 2, 1)
    assert p1["persentase_hadir"] == 62.5        # 5 dari 8 terlaksana
    assert p1["persentase_keseluruhan"] == 41.67  # 5 dari 12 jadwal
    assert p1["online"] == {
        "total_pertemuan": 6, "terlaksana": 4, "belum_terlaksana": 2, "belum_dicatat": 0,
        "hadir": 3, "izin": 0, "sakit": 0, "alpha": 1,
        "persentase_hadir": 75.0, "persentase_keseluruhan": 50.0,
    }
    assert p1["offline"]["persentase_hadir"] == 50.0
    assert p2["total_pertemuan"] == 0 and p2["persentase_hadir"] == 0 == p2["persentase_keseluruhan"]


def test_bukan_wali_kelas_ditolak():
    with patch.object(A, "is_wali_kelas", return_value=False), \
         patch.object(A, "get_rekap_absensi_kelas") as rekap:
        res = app.test_client().get("/absensi/rekap/kelas/5", headers=HEADERS)
    assert res.status_code == 404
    rekap.assert_not_called()


def test_filter_bulan():
    data = {"daftar_bulan": ["2026-09", "2026-10"], "peserta": build_rekap_peserta([row(1, "ONLINE", "HADIR", 1)])}
    with patch.object(A, "is_wali_kelas", return_value=True), \
         patch.object(A, "get_rekap_absensi_kelas", return_value=data) as rekap:
        client = app.test_client()
        bad = client.get("/absensi/rekap/kelas/5?bulan=2026-13", headers=HEADERS)
        ok = client.get("/absensi/rekap/kelas/5?bulan=2026-10", headers=HEADERS)

    assert bad.status_code == 400
    assert ok.status_code == 200
    rekap.assert_called_once_with(5, date(2026, 10, 1))
    meta = ok.get_json()["meta"]
    assert meta["filter"] == "BULAN" and meta["persentase_hadir_kelas"] == 100.0
    assert meta["persentase_keseluruhan_kelas"] == 100.0


def test_export_pdf():
    peserta = build_rekap_peserta([row(1, "ONLINE", "HADIR", 1), row(2, None, None, 0)])
    kelas = {"nama_kelas": "Beri & Beri", "nama_wali_kelas": "W", "nama_batch": "B",
             "tanggal_mulai": date(2026, 4, 4), "tanggal_selesai": date(2027, 2, 28)}
    with patch.object(A, "is_wali_kelas", return_value=True), \
         patch.object(A, "get_info_kelas_rekap", return_value=kelas), \
         patch.object(A, "get_rekap_absensi_kelas", return_value={"daftar_bulan": [], "peserta": peserta}):
        res = app.test_client().get("/absensi/rekap/kelas/5/export?bulan=2026-11", headers=HEADERS)

    assert res.status_code == 200 and res.data.startswith(b"%PDF")
    assert "rekap_kehadiran_beri_beri_2026-11.pdf" in res.headers["Content-Disposition"]


def test_format_nama_dan_no_hp():
    from api.query.q_absensi import format_nama, format_no_hp

    assert format_nama("MUH  IKHSAN") == "Muh Ikhsan"
    assert format_nama("Friska masuang") == "Friska Masuang"
    assert format_nama("qori'atul hafizah") == "Qori'atul Hafizah"
    assert format_nama("A.Saskia Dwi Miranda") == "A.Saskia Dwi Miranda"
    assert format_nama("ribka angelina c.s") == "Ribka Angelina C.S"

    assert format_no_hp("82154665020") == "082154665020"
    assert format_no_hp("085241609302") == "085241609302"
    assert format_no_hp("+62 851-5684-8275") == "085156848275"
    assert format_no_hp("‪+62\xa0877‑3689‑3156‬") == "087736893156"
    assert format_no_hp("0813 1037 4757 ") == "081310374757"
    assert format_no_hp("0895324+11") == "0895324+11"  # rusak, tidak ditebak
    assert format_no_hp(None) is None


def riwayat_row(id_jadwal, status, id_kelompok=None):
    return {"id_peserta": 1, "nama": "P", "nickname": None, "no_hp": None, "email": "p@x",
            "id_kelompok_peserta": 9, "nama_kelompok_peserta": "Kini",
            "id_jadwal": id_jadwal, "tanggal_efektif": date(2026, 10, 1), "waktu_mulai_efektif": None,
            "waktu_selesai_efektif": None, "type_pertemuan": "OFFLINE" if id_jadwal else None, "topik": None,
            "id_mentor": 7, "nama_mentor": "M", "id_paketkelas": None, "nama_kelas": None,
            "id_kelompok": id_kelompok, "nama_kelompok": "Lama", "mentor_check_in": True,
            "status_kehadiran": status, "jenis_absensi": None}


def test_riwayat_peserta():
    rows = [riwayat_row(11, "HADIR", 3), riwayat_row(12, "ALPHA", 9)]
    with patch.object(Q, "_query_rekap", return_value=([], rows)):
        result = Q.get_riwayat_peserta_kelas(5, 1)
    # Kelompok peserta = yang sekarang; kelompok tiap sesi tetap miliknya
    assert (result["peserta"]["id_kelompok"], result["peserta"]["persentase_hadir"]) == (9, 50.0)
    assert [(s["id_jadwal"], s["id_kelompok"], s["status_kehadiran"]) for s in result["sesi"]] == [
        (11, 3, "HADIR"), (12, 9, "ALPHA")]
    assert result["sesi"][0]["tanggal_efektif"] == "2026-10-01"

    with patch.object(Q, "_query_rekap", return_value=([], [riwayat_row(None, None)])):
        kosong = Q.get_riwayat_peserta_kelas(5, 1)
    assert kosong["sesi"] == [] and kosong["peserta"]["total_pertemuan"] == 0

    with patch.object(Q, "_query_rekap", return_value=([], [])):
        assert Q.get_riwayat_peserta_kelas(5, 1) is None


@pytest.mark.parametrize("path, query, hasil", [
    ("sesi", "get_rekap_sesi", {"daftar_bulan": [], "sesi": [{"id_jadwal": 1}]}),
    ("peserta/3", "get_riwayat_peserta", {"daftar_bulan": [], "peserta": {}, "sesi": []}),
])
@pytest.mark.parametrize("target", ["kelas", "kelompok"])
def test_endpoint_sesi_dan_riwayat(target, path, query, hasil):
    url = f"/absensi/rekap/{target}/5/{path}"
    client = app.test_client()
    with patch.object(A, "is_wali_kelas") as wali, \
         patch.object(A, "get_kelompok_rekap") as kelompok, \
         patch.object(A, f"{query}_{target}", return_value=hasil) as run:
        wali.return_value, kelompok.return_value = False, None
        assert client.get(url, headers=HEADERS).status_code == 404
        run.assert_not_called()

        wali.return_value, kelompok.return_value = True, {"id_kelompok": 5}
        assert client.get(f"{url}?bulan=2026-13", headers=HEADERS).status_code == 400
        res = client.get(f"{url}?bulan=2026-10", headers=HEADERS)
        assert res.status_code == 200 and res.get_json()["meta"]["bulan"] == "2026-10"

        if path != "sesi":
            run.return_value = None
            assert client.get(url, headers=HEADERS).status_code == 404
