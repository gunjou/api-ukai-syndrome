"""
Uji end-to-end video R2 terhadap DB dan bucket R2 ASLI di .env.
Membuat 1 materi 'TEST VIDEO R2' (visibility hold), lalu di-soft delete dan object R2-nya dihapus di akhir.
Sengaja TIDAK diawali "test_" agar tidak ikut pytest.

Jalankan manual: venv/bin/python tests/manual_video_r2_e2e.py /path/video_kecil.mp4
"""
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from flask_jwt_extended import create_access_token  # noqa: E402
from sqlalchemy import text  # noqa: E402

from api import api as app  # noqa: E402
from api.utils import r2  # noqa: E402
from api.utils.config import get_connection  # noqa: E402
from api.query.q_materi import insert_materi, delete_materi, get_materi_by_id  # noqa: E402

video_path = sys.argv[1] if len(sys.argv) > 1 else sys.exit("Sertakan path file .mp4")
DRIVE = "https://drive.google.com/file/d/TEST_R2_E2E/view"
c = app.test_client()


def step(name, ok, detail=""):
    print(f"[{'OK' if ok else 'FAIL'}] {name} {detail}")
    if not ok:
        raise SystemExit(1)


def upload(id_materi, hdr):
    with open(video_path, "rb") as f:
        return c.post(f"/video/materi/{id_materi}/upload", headers=hdr,
                      data={"file": (f, "test.mp4", "video/mp4")}, content_type="multipart/form-data")


with get_connection().connect() as conn:
    id_admin, id_modul = conn.execute(text("""
        SELECT (SELECT id_user FROM users WHERE role = 'admin' AND status = 1 ORDER BY id_user LIMIT 1),
               (SELECT id_modul FROM modul WHERE status = 1 ORDER BY id_modul LIMIT 1)
    """)).fetchone()
with app.app_context():
    hdr = {"Authorization": "Bearer " + create_access_token(identity=str(id_admin), additional_claims={"role": "admin"})}

created = insert_materi({"id_modul": id_modul, "id_owner": id_admin, "tipe_materi": "video",
                         "judul": "TEST VIDEO R2 (hapus)", "url_file": DRIVE,
                         "visibility": "hold", "is_downloadable": 0})
id_materi = created["id_materi"]
print(f"materi uji id={id_materi} modul={id_modul}")

try:
    # 1. upload pertama
    res = upload(id_materi, hdr)
    body = res.get_json()
    step("upload", res.status_code == 201, f"{res.status_code} {body.get('message')}")
    key1 = body["data"]["key"]
    print("     warning:", body["data"].get("warning", "-"))
    step("url_file r2://", get_materi_by_id(id_materi)["url_file"] == "r2://" + key1)
    step("object ada di R2", r2.head(key1)["ContentLength"] == Path(video_path).stat().st_size)

    # 2. play-url bisa diputar (range request seperti <video>)
    d = c.get(f"/video/materi/{id_materi}/play-url", headers=hdr).get_json()["data"]
    get = requests.get(d["url"], headers={"Range": "bytes=0-1023"}, timeout=30)
    step("play-url presigned GET", d["provider"] == "r2" and get.status_code == 206,
         f"status={get.status_code} type={get.headers.get('Content-Type')} expires_at={d['expires_at']}")

    # 3. ganti video -> object lama terhapus
    res = upload(id_materi, hdr)
    key2 = res.get_json()["data"]["key"]
    step("ganti video", res.status_code == 201 and key2 != key1)
    step("object lama terhapus", key1 not in r2.list_keys(f"materi/{id_materi}/"))

    # 4. kuota
    q = c.get("/video/quota", headers=hdr).get_json()["data"]
    step("quota", q["used_bytes"] > 0, str(q))

    # 5. kembali ke Drive
    res = c.delete(f"/video/materi/{id_materi}", headers=hdr, json={"drive_url": DRIVE})
    step("revert ke Drive", res.status_code == 200, res.get_json().get("message"))
    step("url_file kembali Drive", get_materi_by_id(id_materi)["url_file"] == DRIVE)
    step("object R2 terhapus", not r2.list_keys(f"materi/{id_materi}/"))

    # 6. upload lagi, soft delete materi, cleanup menyapu object-nya
    upload(id_materi, hdr)
    delete_materi(id_materi)
    res = c.post("/video/cleanup", headers=hdr)
    step("cleanup materi terhapus", res.status_code == 200 and not r2.list_keys(f"materi/{id_materi}/"),
         res.get_json().get("message"))
finally:
    delete_materi(id_materi)  # no-op jika sudah terhapus
    for k in r2.list_keys(f"materi/{id_materi}/"):
        r2.delete(k)
    print(f"bersih: materi {id_materi} status=0, object R2 tersisa={len(r2.list_keys(f'materi/{id_materi}/'))}")
