"""
Uji end-to-end video R2 untuk MATERI PRIVATE terhadap DB dan bucket R2 ASLI di .env.
Membuat 1 materi_private 'TEST VIDEO R2' (visibility hold, tidak terlihat peserta),
diuji pakai token MENTOR pemilik mentorship + mentor lain (harus ditolak), lalu dibersihkan.

Jalankan manual: venv/bin/python tests/manual_video_r2_private_e2e.py /path/video_kecil.mp4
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
from api.query.q_kelasprivate import (  # noqa: E402
    create_materi_private, delete_materi_private, get_materi_private_by_id,
)

video_path = sys.argv[1] if len(sys.argv) > 1 else sys.exit("Sertakan path file .mp4")
DRIVE = "https://drive.google.com/file/d/TEST_R2_PRIVATE_E2E/view"
c = app.test_client()


def step(name, ok, detail=""):
    print(f"[{'OK' if ok else 'FAIL'}] {name} {detail}")
    if not ok:
        raise SystemExit(1)


def token(id_user, role):
    with app.app_context():
        return {"Authorization": "Bearer " + create_access_token(identity=str(id_user), additional_claims={"role": role})}


def upload(id_, hdr):
    with open(video_path, "rb") as f:
        return c.post(f"/video/private/{id_}/upload", headers=hdr,
                      data={"file": (f, "test.mp4", "video/mp4")}, content_type="multipart/form-data")


with get_connection().connect() as conn:
    id_mentorship, id_mentor, id_other, id_admin = conn.execute(text("""
        SELECT ms.id_mentorship, ms.id_mentor,
               (SELECT id_user FROM users WHERE role = 'mentor' AND status = 1 AND id_user <> ms.id_mentor LIMIT 1),
               (SELECT id_user FROM users WHERE role = 'admin' AND status = 1 ORDER BY id_user LIMIT 1)
        FROM mentorship ms JOIN users u ON u.id_user = ms.id_mentor AND u.status = 1
        WHERE ms.status = 1 ORDER BY ms.id_mentorship LIMIT 1
    """)).fetchone()

mentor, other, admin = token(id_mentor, "mentor"), token(id_other, "mentor"), token(id_admin, "admin")
id_ = create_materi_private(id_mentorship=id_mentorship, tipe_materi="video", judul="TEST VIDEO R2 (hapus)",
                            url_file=DRIVE, id_owner=id_mentor, visibility="hold")["id_materi_private"]
prefix = f"materi_private/{id_}/"
print(f"materi_private uji id={id_} mentorship={id_mentorship} mentor={id_mentor} mentor_lain={id_other}")

try:
    # 1. mentor lain ditolak
    step("mentor lain ditolak upload", upload(id_, other).status_code == 403)
    step("mentor lain ditolak play-url", c.get(f"/video/private/{id_}/play-url", headers=other).status_code == 403)

    # 2. mentor pemilik upload
    res = upload(id_, mentor)
    body = res.get_json()
    step("mentor pemilik upload", res.status_code == 201, f"{res.status_code} {body.get('message')}")
    key1 = body["data"]["key"]
    step("key berprefix materi_private/", key1.startswith(prefix))
    step("url_file r2://", get_materi_private_by_id(id_)["url_file"] == "r2://" + key1)
    step("object ada di R2", r2.head(key1)["ContentLength"] == Path(video_path).stat().st_size)

    # 3. play-url bisa diputar
    d = c.get(f"/video/private/{id_}/play-url", headers=mentor).get_json()["data"]
    get = requests.get(d["url"], headers={"Range": "bytes=0-1023"}, timeout=30)
    step("play-url presigned GET", d["provider"] == "r2" and get.status_code == 206, f"status={get.status_code}")

    # 4. admin ganti video -> object lama terhapus
    res = upload(id_, admin)
    key2 = res.get_json()["data"]["key"]
    step("admin ganti video", res.status_code == 201 and key2 != key1)
    step("object lama terhapus", r2.list_keys(prefix) == [key2])

    # 5. mentor lain tidak bisa revert; mentor pemilik bisa
    step("mentor lain ditolak revert",
         c.delete(f"/video/private/{id_}", headers=other, json={"drive_url": DRIVE}).status_code == 403)
    res = c.delete(f"/video/private/{id_}", headers=mentor, json={"drive_url": DRIVE})
    step("mentor pemilik revert ke Drive", res.status_code == 200)
    step("url_file kembali Drive", get_materi_private_by_id(id_)["url_file"] == DRIVE)
    step("object R2 terhapus", not r2.list_keys(prefix))

    # 6. upload lagi, soft delete, cleanup
    upload(id_, mentor)
    delete_materi_private(id_)
    res = c.post("/video/cleanup", headers=admin)
    step("cleanup materi private terhapus", res.status_code == 200 and not r2.list_keys(prefix),
         res.get_json().get("message"))
    step("mentor ditolak cleanup", c.post("/video/cleanup", headers=mentor).status_code == 403)
finally:
    delete_materi_private(id_)  # no-op jika sudah terhapus
    for k in r2.list_keys(prefix):
        r2.delete(k)
    print(f"bersih: materi_private {id_} status=0, object R2 tersisa={len(r2.list_keys(prefix))}")
