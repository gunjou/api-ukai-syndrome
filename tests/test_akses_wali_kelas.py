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
import api.materi as M  # noqa: E402
import api.tryout as T  # noqa: E402

app = Flask(__name__)
app.config.update(JWT_SECRET_KEY="test-secret-test-secret-test-secret-123")
JWTManager(app)
rest = Api(app)
rest.add_namespace(A.absensi_ns, path="/absensi")
rest.add_namespace(M.materi_ns, path="/materi")
rest.add_namespace(T.tryout_ns, path="/tryout")


def get(url, role="mentor"):
    with app.app_context():
        token = create_access_token(identity="7", additional_claims={"role": role})
    return app.test_client().get(url, headers={"Authorization": f"Bearer {token}"})


MONITORING = [
    (M, "get_materi_progress_monitoring", "/materi/progress/monitoring?id_paketkelas=5"),
    (M, "get_materi_progress_peserta", "/materi/progress/monitoring/3?id_paketkelas=5"),
    (T, "get_tunggakan_monitoring", "/tryout/tunggakan/monitoring?id_paketkelas=5"),
]


@pytest.mark.parametrize("module, query, url", MONITORING)
@pytest.mark.parametrize("role, wali, status", [
    ("mentor", False, 403), ("mentor", True, 200), ("admin", False, 200), ("peserta", True, 403),
])
def test_monitoring_khusus_wali_kelas(module, query, url, role, wali, status):
    data = {"data": [], "total": 0, "page": 1, "limit": 20}
    with patch.object(module, "is_wali_kelas", return_value=wali), \
         patch.object(T, "is_valid_paketkelas", return_value=True), \
         patch.object(module, query, return_value=data) as run:
        res = get(url, role)
    assert res.status_code == status
    assert run.called == (status == 200)


def test_rekap_kelompok():
    kelompok = {"id_kelompok": 3, "nama_kelompok": "K", "nama_batch": "B"}
    rekap = {"daftar_bulan": ["2026-10"], "peserta": []}
    with patch.object(A, "get_kelompok_rekap", return_value=kelompok) as akses, \
         patch.object(A, "get_rekap_absensi_kelompok", return_value=rekap) as run:
        ok = get("/absensi/rekap/kelompok/3?bulan=2026-10")
        bad = get("/absensi/rekap/kelompok/3?bulan=2026-13")
        akses.return_value = None
        ditolak = get("/absensi/rekap/kelompok/3")
    assert (ok.status_code, bad.status_code, ditolak.status_code) == (200, 400, 404)
    run.assert_called_once_with(3, date(2026, 10, 1))
    assert ok.get_json()["meta"]["nama_batch"] == "B"


def test_progress_materi_peserta_ditolak():
    with patch.object(M, "is_wali_kelas", return_value=True), \
         patch.object(M, "get_materi_progress_peserta", return_value=None):
        assert get("/materi/progress/monitoring/3?id_paketkelas=5").status_code == 404
        assert get("/materi/progress/monitoring/3").status_code == 400
