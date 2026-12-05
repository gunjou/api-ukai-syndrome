"""Uji modul video R2 tanpa DB/R2 asli (semua di-mock)."""
import io
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from flask import Flask
from flask_jwt_extended import JWTManager, create_access_token
from flask_restx import Api

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from api import video  # noqa: E402
from api.utils import r2  # noqa: E402

ROW_DRIVE = {"id": 7, "judul": "Farmako", "tipe_materi": "video",
             "url_file": "https://drive.google.com/file/d/abc/view", "id_modul": 3}
ROW_R2 = {**ROW_DRIVE, "url_file": "r2://materi/7/old.mp4"}


@pytest.fixture
def client():
    app = Flask(__name__)
    app.config["JWT_SECRET_KEY"] = "test"
    JWTManager(app)
    Api(app).add_namespace(video.video_ns, path="/video")
    return app.test_client(), app


def auth(app, role="admin"):
    with app.app_context():
        return {"Authorization": "Bearer " + create_access_token(identity="1", additional_claims={"role": role})}


def test_detect_provider():
    assert r2.detect_provider("https://drive.google.com/file/d/x/view") == "gdrive"
    assert r2.detect_provider("https://docs.google.com/uc?id=x") == "gdrive"
    assert r2.detect_provider("r2://materi/1/a.mp4") == "r2"
    assert r2.detect_provider("https://cdn.example.com/a.pdf") is None
    assert r2.detect_provider(None) is None
    assert r2.key_from_url("r2://materi/1/a.mp4") == "materi/1/a.mp4"
    assert r2.key_from_url("https://drive.google.com/x") is None


def test_upload_tolak_non_mp4(client):
    c, app = client
    with patch.object(video, "get_video_row", return_value=ROW_DRIVE):
        res = c.post("/video/materi/7/upload", headers=auth(app),
                     data={"file": (io.BytesIO(b"x"), "a.pdf", "application/pdf")})
    assert res.status_code == 400


def test_upload_mentor_bukan_pengampu(client):
    c, app = client
    with patch.object(video, "get_video_row", return_value=ROW_DRIVE), \
         patch.object(video, "can_manage_video", return_value=False):
        res = c.post("/video/materi/7/upload", headers=auth(app, "mentor"),
                     data={"file": (io.BytesIO(b"x"), "a.mp4", "video/mp4")})
    assert res.status_code == 403


def test_upload_kuota_penuh(client):
    c, app = client
    with patch.object(video, "get_video_row", return_value=ROW_DRIVE), \
         patch.object(r2, "total_usage_bytes", return_value=video.R2_QUOTA_BYTES):
        res = c.post("/video/materi/7/upload", headers=auth(app),
                     data={"file": (io.BytesIO(b"x"), "a.mp4", "video/mp4")})
    assert res.status_code == 507


def test_upload_sukses_ganti_r2_lama(client):
    c, app = client
    with patch.object(video, "get_video_row", return_value=ROW_R2), \
         patch.object(r2, "total_usage_bytes", return_value=0), \
         patch.object(r2, "upload_stream") as up, \
         patch.object(r2, "delete") as dl, \
         patch.object(r2, "is_faststart", return_value=False), \
         patch.object(video, "update_url_file", return_value={"id": 7, "judul": "Farmako"}) as upd:
        res = c.post("/video/materi/7/upload", headers=auth(app),
                     data={"file": (io.BytesIO(b"abc"), "a.mp4", "video/mp4")})
    assert res.status_code == 201
    key = up.call_args.args[1]
    assert key.startswith("materi/7/") and key.endswith(".mp4")
    upd.assert_called_once_with("materi", 7, "r2://" + key)
    dl.assert_called_once_with("materi/7/old.mp4")
    assert "warning" in res.get_json()["data"]


def test_revert_wajib_link_drive(client):
    c, app = client
    with patch.object(video, "get_video_row", return_value=ROW_R2):
        res = c.delete("/video/materi/7", headers=auth(app), json={"drive_url": "https://cdn.x/a.mp4"})
    assert res.status_code == 400


def test_play_url_r2_dan_drive(client):
    c, app = client
    with patch.object(video, "get_video_row", return_value=ROW_R2), \
         patch.object(r2, "presigned_get", return_value="https://signed"):
        d = c.get("/video/materi/7/play-url", headers=auth(app)).get_json()["data"]
    assert d["provider"] == "r2" and d["url"] == "https://signed" and d["expires_at"]
    with patch.object(video, "get_video_row", return_value=ROW_DRIVE):
        d = c.get("/video/materi/7/play-url", headers=auth(app)).get_json()["data"]
    assert d == {"provider": "gdrive", "url": ROW_DRIVE["url_file"], "expires_at": None}


def test_jenis_tidak_valid(client):
    c, app = client
    res = c.get("/video/lain/7/play-url", headers=auth(app))
    assert res.status_code == 400


def test_upload_tidak_hapus_video_galeri(client):
    c, app = client
    row = {**ROW_DRIVE, "url_file": "r2://library/ab12-x.mp4"}
    with patch.object(video, "get_video_row", return_value=row), \
         patch.object(r2, "total_usage_bytes", return_value=0), \
         patch.object(r2, "upload_stream"), \
         patch.object(r2, "delete") as dl, \
         patch.object(r2, "is_faststart", return_value=True), \
         patch.object(video, "update_url_file", return_value={"id": 7, "judul": "Farmako"}):
        res = c.post("/video/materi/7/upload", headers=auth(app),
                     data={"file": (io.BytesIO(b"abc"), "a.mp4", "video/mp4")})
    assert res.status_code == 201
    dl.assert_not_called()


def test_library_upload(client):
    c, app = client
    with patch.object(r2, "total_usage_bytes", return_value=0), \
         patch.object(r2, "upload_stream") as up, \
         patch.object(r2, "is_faststart", return_value=True):
        res = c.post("/video/library/upload", headers=auth(app, "mentor"),
                     data={"file": (io.BytesIO(b"abc"), "Kuliah 1.mp4", "video/mp4")})
    assert res.status_code == 201
    key = up.call_args.args[1]
    assert key.startswith("library/") and key.endswith("-Kuliah_1.mp4")
    assert res.get_json()["data"]["url_file"] == "r2://" + key


def test_library_list_dan_hapus(client):
    from datetime import datetime
    c, app = client
    objs = [{"Key": "library/a.mp4", "Size": 10, "LastModified": datetime(2026, 1, 1)}]
    usage = {"r2://library/a.mp4": [{"jenis": "materi", "id": 7, "judul": "Farmako"}]}
    with patch.object(r2, "list_objects", return_value=objs), \
         patch.object(video, "get_r2_usage", return_value=usage):
        assert c.get("/video/library", headers=auth(app, "mentor")).status_code == 403
        d = c.get("/video/library", headers=auth(app)).get_json()["data"]
    assert d[0]["url_file"] == "r2://library/a.mp4" and d[0]["used_by"][0]["judul"] == "Farmako"
    with patch.object(r2, "delete") as dl, patch.object(video, "get_r2_usage", return_value=usage):
        assert c.delete("/video/library", headers=auth(app), json={"key": "../x"}).status_code == 400
        res = c.delete("/video/library", headers=auth(app), json={"key": "library/a.mp4"})
    assert res.status_code == 200
    dl.assert_called_once_with("library/a.mp4")


def test_play_url_peserta(client):
    c, app = client
    with patch.object(video, "get_video_row", return_value=ROW_R2), \
         patch.object(r2, "presigned_get", return_value="https://signed"), \
         patch.object(video, "can_view_video", return_value=True):
        assert c.get("/video/materi/7/play-url", headers=auth(app, "peserta")).status_code == 200
    with patch.object(video, "get_video_row", return_value=ROW_R2), \
         patch.object(video, "can_view_video", return_value=False):
        assert c.get("/video/materi/7/play-url", headers=auth(app, "peserta")).status_code == 403
    with patch.object(video, "get_video_row", return_value=ROW_R2):
        assert c.post("/video/materi/7/upload", headers=auth(app, "peserta")).status_code == 403


def test_can_view_video_peserta():
    from api.query import q_video
    with patch.object(q_video, "can_manage_video", return_value=False), \
         patch.object(q_video, "get_materi_by_peserta_web", return_value=[{"id_materi": 7}]):
        assert q_video.can_view_video("materi", {"id": 7}, "5", "peserta")
        assert not q_video.can_view_video("materi", {"id": 8}, "5", "peserta")
    with patch.object(q_video, "can_manage_video", return_value=False), \
         patch.object(q_video, "get_materi_private_by_user", return_value=[{"id_materi_private": 3}]):
        assert q_video.can_view_video("private", {"id": 3}, "5", "peserta")


def _mp_start(c, app, size, role="admin", **target):
    with patch.object(r2, "total_usage_bytes", return_value=0), \
         patch.object(r2, "mp_start", return_value="UP1"):
        return c.post("/video/multipart/start", headers=auth(app, role),
                      json={"filename": "Kuliah 1.mp4", "size": size, **target})


def test_multipart_start_validasi(client):
    c, app = client
    assert _mp_start(c, app, 10).status_code == 201
    assert c.post("/video/multipart/start", headers=auth(app), json={"filename": "a.pdf", "size": 1}).status_code == 400
    assert _mp_start(c, app, video.VIDEO_MAX_BYTES + 1).status_code == 413
    assert _mp_start(c, app, 10, "peserta").status_code == 403
    with patch.object(r2, "total_usage_bytes", return_value=video.R2_QUOTA_BYTES):
        r = c.post("/video/multipart/start", headers=auth(app), json={"filename": "a.mp4", "size": 10})
    assert r.status_code == 507


def test_multipart_alur_library(client):
    c, app = client
    P = video.VIDEO_PART_BYTES
    size = P + 5
    d = _mp_start(c, app, size).get_json()["data"]
    assert d["total_parts"] == 2 and d["key"].startswith("library/") and d["key"].endswith("-Kuliah_1.mp4")
    tok = d["upload_token"]
    with patch.object(r2, "mp_part") as part:
        # ukuran potongan salah ditolak
        r = c.post("/video/multipart/part", headers=auth(app),
                   data={"upload_token": tok, "part_number": "2", "file": (io.BytesIO(b"xx"), "blob")})
        assert r.status_code == 400
        r = c.post("/video/multipart/part", headers=auth(app),
                   data={"upload_token": tok, "part_number": "2", "file": (io.BytesIO(b"x" * 5), "blob")})
        assert r.status_code == 200
        assert part.call_args.args[:3] == (d["key"], "UP1", 2)
        # token milik user lain ditolak
        with app.app_context():
            other = {"Authorization": "Bearer " + create_access_token(identity="99", additional_claims={"role": "admin"})}
        r = c.post("/video/multipart/part", headers=other,
                   data={"upload_token": tok, "part_number": "2", "file": (io.BytesIO(b"x" * 5), "blob")})
        assert r.status_code == 403
    with patch.object(r2, "mp_complete"), patch.object(r2, "head", return_value={"ContentLength": size}), \
         patch.object(r2, "is_faststart", return_value=True):
        r = c.post("/video/multipart/complete", headers=auth(app), json={"upload_token": tok})
    assert r.status_code == 201 and r.get_json()["data"]["url_file"] == "r2://" + d["key"]
    with patch.object(r2, "mp_complete"), patch.object(r2, "head", return_value={"ContentLength": 1}), \
         patch.object(r2, "delete") as dl:
        r = c.post("/video/multipart/complete", headers=auth(app), json={"upload_token": tok})
    assert r.status_code == 400
    dl.assert_called_once_with(d["key"])
    assert c.post("/video/multipart/complete", headers=auth(app), json={"upload_token": "palsu"}).status_code == 400


def test_multipart_ke_materi(client):
    c, app = client
    with patch.object(video, "get_video_row", return_value=ROW_R2):
        d = _mp_start(c, app, 10, jenis="materi", id=7).get_json()["data"]
        assert d["key"].startswith("materi/7/")
        with patch.object(r2, "mp_complete"), patch.object(r2, "head", return_value={"ContentLength": 10}), \
             patch.object(r2, "delete") as dl, patch.object(r2, "is_faststart", return_value=True), \
             patch.object(video, "update_url_file", return_value={"id": 7, "judul": "Farmako"}) as upd:
            r = c.post("/video/multipart/complete", headers=auth(app), json={"upload_token": d["upload_token"]})
    assert r.status_code == 201
    upd.assert_called_once_with("materi", 7, "r2://" + d["key"])
    dl.assert_called_once_with("materi/7/old.mp4")
    with patch.object(r2, "mp_abort") as ab:
        assert c.post("/video/multipart/abort", headers=auth(app), json={"upload_token": d["upload_token"]}).status_code == 200
    ab.assert_called_once_with(d["key"], "UP1")
