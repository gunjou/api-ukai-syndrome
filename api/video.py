import uuid
from datetime import timedelta

from botocore.exceptions import BotoCoreError, ClientError
from flask import current_app, request
from itsdangerous import BadSignature, URLSafeTimedSerializer
from flask_jwt_extended import get_jwt, get_jwt_identity
from flask_restx import Namespace, Resource, fields
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

from .utils.config import R2_QUOTA_BYTES, VIDEO_MAX_BYTES, VIDEO_PART_BYTES, VIDEO_URL_EXPIRES, get_wita
from .utils.decorator import role_required
from .utils import r2
from .query.q_video import (
    JENIS, can_manage_video, can_view_video, get_active_r2_urls, get_r2_usage, get_video_row, update_url_file,
)

video_ns = Namespace("video", description="Manajemen Video Materi (Google Drive / R2)")

upload_parser = video_ns.parser()
upload_parser.add_argument("file", location="files", type=FileStorage, required=True, help="File video .mp4")

library_key_model = video_ns.model("VideoLibraryKey", {
    "key": fields.String(required=True, description="Key object R2, mis. library/ab12-video.mp4"),
})

revert_model = video_ns.model("VideoRevert", {
    "drive_url": fields.String(required=True, description="Link Google Drive pengganti"),
})

FASTSTART_TIP = "ffmpeg -i in.mp4 -c copy -movflags +faststart out.mp4"


def _load(jenis, id_, view=False):
    """Validasi jenis, ambil materi, cek akses. Return (row, None) atau (None, response)."""
    if jenis not in JENIS:
        return None, ({"status": "error", "message": "Jenis harus 'materi' atau 'private'"}, 400)
    row = get_video_row(jenis, id_)
    if not row:
        return None, ({"status": "error", "message": "Materi tidak ditemukan"}, 404)
    can = can_view_video if view else can_manage_video
    if not can(jenis, row, get_jwt_identity(), get_jwt().get("role")):
        return None, ({"status": "error", "message": "Akses ditolak untuk materi ini"}, 403)
    return row, None


def _upload_request_file(key):
    """Validasi file .mp4 dari request, cek kuota, upload ke R2. Return (size, None) atau (None, response)."""
    file = request.files.get("file")
    if not file or not file.filename:
        return None, ({"status": "error", "message": "File video wajib diisi"}, 400)
    if file.mimetype != "video/mp4" or not file.filename.lower().endswith(".mp4"):
        return None, ({"status": "error", "message": "Format video harus .mp4 (video/mp4)"}, 400)

    file.stream.seek(0, 2)
    size = file.stream.tell()
    file.stream.seek(0)
    if size == 0:
        return None, ({"status": "error", "message": "File video kosong"}, 400)
    if size > VIDEO_MAX_BYTES:
        return None, ({"status": "error", "message": f"Ukuran file melebihi batas {VIDEO_MAX_BYTES // 1024**3} GB"}, 413)

    try:
        remaining = R2_QUOTA_BYTES - r2.total_usage_bytes(force=True)
        if size > remaining:
            return None, ({"status": "error", "message": "Kuota penyimpanan R2 tidak cukup",
                           "data": {"size_bytes": size, "remaining_bytes": max(remaining, 0)}}, 507)
        r2.upload_stream(file.stream, key)
    except (BotoCoreError, ClientError) as e:
        print(f"[video upload] R2 error: {e}")
        return None, ({"status": "error", "message": "Upload ke R2 gagal, silakan ulangi"}, 502)
    return size, None


def _owned_key(jenis, id_, url_file):
    """Key R2 hanya jika milik materi ini sendiri; video galeri (library/) bisa dipakai materi lain, jangan dihapus."""
    key = r2.key_from_url(url_file)
    return key if key and key.startswith(f"{JENIS[jenis]['prefix']}/{id_}/") else None


def _faststart_warning(data, key):
    try:
        fast = r2.is_faststart(key)
    except (BotoCoreError, ClientError):
        fast = None
    if fast is False:
        data["warning"] = ("Video belum faststart sehingga bisa lambat mulai diputar. "
                           f"Perbaiki dengan: {FASTSTART_TIP} lalu upload ulang.")
    return data


def _attach_to_materi(jenis, id_, row, key, size):
    """Set url_file materi ke video R2 baru, hapus video lama milik materi ini."""
    updated = update_url_file(jenis, id_, r2.R2_PREFIX + key)
    if not updated:
        r2.delete(key)  # rollback agar tidak ada object yatim
        return {"status": "error", "message": "Gagal menyimpan video ke materi"}, 500
    _log("upload", jenis, id_, key)

    old_key = _owned_key(jenis, id_, row["url_file"])
    if old_key and old_key != key:
        try:
            r2.delete(old_key)
            _log("delete-old", jenis, id_, old_key)
        except (BotoCoreError, ClientError) as e:
            print(f"[video upload] gagal hapus object lama {old_key}: {e}")  # akan tersapu /cleanup

    data = {"provider": "r2", "key": key, "url_file": r2.R2_PREFIX + key, "size_bytes": size,
            "previous_url_file": row["url_file"]}
    return {"status": "success", "message": f"Video materi '{updated['judul']}' berhasil diupload ke R2",
            "data": _faststart_warning(data, key)}, 201


def _log(action, jenis, id_, key):
    print(f"[video] {get_wita():%Y-%m-%d %H:%M:%S} user={get_jwt_identity()} "
          f"role={get_jwt().get('role')} {action} {jenis}/{id_} key={key}")


@video_ns.route("/<string:jenis>/<int:id_>/upload")
class VideoUploadResource(Resource):
    @video_ns.expect(upload_parser)
    @role_required(["admin", "mentor"])
    def post(self, jenis, id_):
        """Akses: (admin/mentor), Upload video .mp4 ke R2 (lewat server) dan jadikan sumber video materi"""
        row, err = _load(jenis, id_)
        if err:
            return err

        key = f"{JENIS[jenis]['prefix']}/{id_}/{uuid.uuid4()}.mp4"
        size, err = _upload_request_file(key)
        if err:
            return err

        return _attach_to_materi(jenis, id_, row, key, size)


@video_ns.route("/<string:jenis>/<int:id_>")
class VideoRevertResource(Resource):
    @video_ns.expect(revert_model)
    @role_required(["admin", "mentor"])
    def delete(self, jenis, id_):
        """Akses: (admin/mentor), Hapus video R2 dan kembalikan sumber ke link Google Drive"""
        row, err = _load(jenis, id_)
        if err:
            return err

        drive_url = ((request.get_json(silent=True) or {}).get("drive_url") or "").strip()
        if r2.detect_provider(drive_url) != "gdrive":
            return {"status": "error", "message": "drive_url wajib berupa link Google Drive"}, 400

        if not r2.key_from_url(row["url_file"]):
            return {"status": "error", "message": "Materi ini tidak memakai video R2"}, 400

        updated = update_url_file(jenis, id_, drive_url)
        if not updated:
            return {"status": "error", "message": "Gagal mengembalikan ke Google Drive"}, 500
        key = _owned_key(jenis, id_, row["url_file"])
        if key:  # video galeri tetap disimpan, hapus lewat menu Manajemen Video
            try:
                r2.delete(key)
            except (BotoCoreError, ClientError) as e:
                print(f"[video delete] gagal hapus {key}: {e}")  # akan tersapu /cleanup
            _log("delete", jenis, id_, key)
        return {"status": "success", "message": f"Video materi '{updated['judul']}' dikembalikan ke Google Drive"}, 200


@video_ns.route("/<string:jenis>/<int:id_>/play-url")
class VideoPlayUrlResource(Resource):
    @role_required(["admin", "mentor", "peserta"])
    def get(self, jenis, id_):
        """Akses: (admin/mentor/peserta), URL putar: presigned GET (R2) atau link Drive apa adanya"""
        row, err = _load(jenis, id_, view=True)
        if err:
            return err

        provider = r2.detect_provider(row["url_file"])
        if provider == "r2":
            expires_at = get_wita() + timedelta(seconds=VIDEO_URL_EXPIRES)
            return {"status": "success", "data": {
                "provider": "r2",
                "url": r2.presigned_get(r2.key_from_url(row["url_file"])),
                "expires_at": expires_at.isoformat(),
            }}, 200
        return {"status": "success", "data": {
            "provider": provider, "url": row["url_file"], "expires_at": None,
        }}, 200


@video_ns.route("/quota")
class VideoQuotaResource(Resource):
    @role_required("admin")
    def get(self):
        """Akses: (admin), Pemakaian dan sisa kuota bucket R2 (cache 5 menit)"""
        try:
            used = r2.total_usage_bytes()
        except (BotoCoreError, ClientError) as e:
            print(f"[video quota] R2 error: {e}")
            return {"status": "error", "message": "Gagal membaca pemakaian R2"}, 502
        return {"status": "success", "data": {
            "used_bytes": used,
            "quota_bytes": R2_QUOTA_BYTES,
            "remaining_bytes": max(R2_QUOTA_BYTES - used, 0),
        }}, 200


@video_ns.route("/cleanup")
class VideoCleanupResource(Resource):
    @role_required("admin")
    def post(self):
        """Akses: (admin), Hapus object R2 yang tidak dipakai materi aktif (materi terhapus / sisa upload)"""
        deleted = []
        try:
            for jenis, t in JENIS.items():
                active = get_active_r2_urls(jenis)
                # shortcut: upload yang sedang berjalan di detik yang sama bisa ikut tersapu; jalankan saat tidak ada upload
                for key in r2.list_keys(f"{t['prefix']}/"):
                    if r2.R2_PREFIX + key not in active:
                        r2.delete(key)
                        deleted.append(key)
        except Exception as e:
            print(f"[video cleanup] Error: {e}")
            return {"status": "error", "message": "Cleanup gagal sebagian", "data": {"deleted": deleted}}, 500
        for key in deleted:
            _log("cleanup", "-", 0, key)
        return {"status": "success", "message": f"{len(deleted)} object dihapus", "data": {"deleted": deleted}}, 200


LIBRARY_PREFIX = "library/"


def _key_arg(key):
    key = (key or "").strip()
    if not key or ".." in key or key.startswith("/"):
        return None
    return key


@video_ns.route("/library")
class VideoLibraryResource(Resource):
    @role_required("admin")
    def get(self):
        """Akses: (admin), Daftar semua video di bucket R2 beserta materi yang memakainya"""
        try:
            objs = r2.list_objects()
            usage = get_r2_usage()
        except (BotoCoreError, ClientError) as e:
            print(f"[video library] R2 error: {e}")
            return {"status": "error", "message": "Gagal membaca daftar video R2"}, 502
        data = [{
            "key": o["Key"],
            "url_file": r2.R2_PREFIX + o["Key"],
            "size_bytes": o["Size"],
            "last_modified": o["LastModified"].isoformat(),
            "used_by": usage.get(r2.R2_PREFIX + o["Key"], []),
        } for o in sorted(objs, key=lambda o: o["LastModified"], reverse=True)]
        return {"status": "success", "data": data}, 200

    @video_ns.expect(library_key_model)
    @role_required("admin")
    def delete(self):
        """Akses: (admin), Hapus object video dari R2 (materi pemakainya tidak bisa memutar video lagi)"""
        key = _key_arg((request.get_json(silent=True) or {}).get("key"))
        if not key:
            return {"status": "error", "message": "key wajib diisi"}, 400
        used_by = get_r2_usage().get(r2.R2_PREFIX + key, [])
        try:
            r2.delete(key)
        except (BotoCoreError, ClientError) as e:
            print(f"[video library delete] R2 error: {e}")
            return {"status": "error", "message": "Gagal menghapus video dari R2"}, 502
        _log("library-delete", "-", 0, key)
        return {"status": "success", "message": "Video dihapus dari R2", "data": {"key": key, "used_by": used_by}}, 200


@video_ns.route("/library/upload")
class VideoLibraryUploadResource(Resource):
    @video_ns.expect(upload_parser)
    @role_required(["admin", "mentor"])
    def post(self):
        """Akses: (admin/mentor), Upload video .mp4 ke galeri R2, hasil url_file r2:// untuk diisi ke materi"""
        name = secure_filename((request.files.get("file") or FileStorage()).filename or "") or "video.mp4"
        key = f"{LIBRARY_PREFIX}{uuid.uuid4().hex[:8]}-{name}"
        size, err = _upload_request_file(key)
        if err:
            return err
        _log("library-upload", "-", 0, key)
        data = {"provider": "r2", "key": key, "url_file": r2.R2_PREFIX + key, "size_bytes": size}
        return {"status": "success", "message": "Video berhasil diupload ke R2", "data": _faststart_warning(data, key)}, 201


@video_ns.route("/library/play-url")
class VideoLibraryPlayUrlResource(Resource):
    @video_ns.doc(params={"key": "Key object R2"})
    @role_required("admin")
    def get(self):
        """Akses: (admin), Presigned URL untuk preview video di menu Manajemen Video"""
        key = _key_arg(request.args.get("key"))
        if not key:
            return {"status": "error", "message": "key wajib diisi"}, 400
        expires_at = get_wita() + timedelta(seconds=VIDEO_URL_EXPIRES)
        return {"status": "success", "data": {
            "provider": "r2", "url": r2.presigned_get(key), "expires_at": expires_at.isoformat(),
        }}, 200



# ===================== Upload per potongan (multipart) ===================== #
# Lewat Cloudflare proxy tiap request dibatasi 100 MB / 100 detik, jadi browser mengirim
# video per potongan VIDEO_PART_BYTES; R2 sendiri yang menggabungkannya jadi satu file.

MP_TOKEN_MAX_AGE = 24 * 3600

mp_start_model = video_ns.model("VideoMultipartStart", {
    "filename": fields.String(required=True, example="kuliah-1.mp4"),
    "size": fields.Integer(required=True, description="Ukuran file (byte)"),
    "jenis": fields.String(description="'materi' / 'private'; kosongkan untuk galeri (library)"),
    "id": fields.Integer(description="ID materi jika jenis diisi"),
})
mp_token_model = video_ns.model("VideoMultipartToken", {
    "upload_token": fields.String(required=True),
})
mp_part_parser = video_ns.parser()
mp_part_parser.add_argument("upload_token", location="form", required=True)
mp_part_parser.add_argument("part_number", location="form", type=int, required=True)
mp_part_parser.add_argument("file", location="files", type=FileStorage, required=True)


def _mp_serializer():
    return URLSafeTimedSerializer(current_app.config["JWT_SECRET_KEY"], salt="video-multipart")


def _mp_token():
    """Baca token upload dari form/json; token mengikat key, upload_id, ukuran, target, dan user."""
    raw = request.form.get("upload_token") or (request.get_json(silent=True) or {}).get("upload_token")
    try:
        t = _mp_serializer().loads(raw or "", max_age=MP_TOKEN_MAX_AGE)
    except BadSignature:
        return None, ({"status": "error", "message": "Token upload tidak valid atau kedaluwarsa"}, 400)
    if t["uid"] != str(get_jwt_identity()):
        return None, ({"status": "error", "message": "Token upload bukan milik Anda"}, 403)
    return t, None


@video_ns.route("/multipart/start")
class VideoMultipartStartResource(Resource):
    @video_ns.expect(mp_start_model)
    @role_required(["admin", "mentor"])
    def post(self):
        """Akses: (admin/mentor), Mulai upload video per potongan ke R2 (galeri atau langsung ke materi)"""
        body = request.get_json(silent=True) or {}
        filename = (body.get("filename") or "").strip()
        size = body.get("size")
        jenis, id_ = body.get("jenis"), body.get("id")

        if not filename.lower().endswith(".mp4"):
            return {"status": "error", "message": "Format video harus .mp4 (video/mp4)"}, 400
        if not isinstance(size, int) or size <= 0:
            return {"status": "error", "message": "Ukuran file tidak valid"}, 400
        if size > VIDEO_MAX_BYTES:
            return {"status": "error", "message": f"Ukuran file melebihi batas {VIDEO_MAX_BYTES // 1024**3} GB"}, 413

        if jenis:
            if not isinstance(id_, int):
                return {"status": "error", "message": "id materi wajib diisi"}, 400
            _, err = _load(jenis, id_)
            if err:
                return err
            key = f"{JENIS[jenis]['prefix']}/{id_}/{uuid.uuid4()}.mp4"
        else:
            jenis, id_ = None, None
            key = f"{LIBRARY_PREFIX}{uuid.uuid4().hex[:8]}-{secure_filename(filename) or 'video.mp4'}"

        try:
            remaining = R2_QUOTA_BYTES - r2.total_usage_bytes(force=True)
            if size > remaining:
                return {"status": "error", "message": "Kuota penyimpanan R2 tidak cukup",
                        "data": {"size_bytes": size, "remaining_bytes": max(remaining, 0)}}, 507
            upload_id = r2.mp_start(key)
        except (BotoCoreError, ClientError) as e:
            print(f"[video multipart start] R2 error: {e}")
            return {"status": "error", "message": "Gagal memulai upload ke R2, silakan ulangi"}, 502

        token = _mp_serializer().dumps({"k": key, "u": upload_id, "s": size, "j": jenis, "i": id_,
                                        "uid": str(get_jwt_identity())})
        _log("multipart-start", jenis or "-", id_ or 0, key)
        return {"status": "success", "data": {
            "upload_token": token, "key": key, "part_size": VIDEO_PART_BYTES,
            "total_parts": -(-size // VIDEO_PART_BYTES),
        }}, 201


@video_ns.route("/multipart/part")
class VideoMultipartPartResource(Resource):
    @video_ns.expect(mp_part_parser)
    @role_required(["admin", "mentor"])
    def post(self):
        """Akses: (admin/mentor), Kirim satu potongan video (boleh diulang jika gagal)"""
        t, err = _mp_token()
        if err:
            return err
        total = -(-t["s"] // VIDEO_PART_BYTES)
        n = request.form.get("part_number", type=int)
        if not n or n < 1 or n > total:
            return {"status": "error", "message": f"part_number harus 1..{total}"}, 400
        chunk = request.files.get("file")
        if not chunk:
            return {"status": "error", "message": "Potongan file wajib diisi"}, 400
        body = chunk.read()
        expected = VIDEO_PART_BYTES if n < total else t["s"] - VIDEO_PART_BYTES * (total - 1)
        if len(body) != expected:
            return {"status": "error", "message": f"Ukuran potongan {n} harus {expected} byte"}, 400
        try:
            r2.mp_part(t["k"], t["u"], n, body)
        except (BotoCoreError, ClientError) as e:
            print(f"[video multipart part] R2 error: {e}")
            return {"status": "error", "message": f"Gagal mengirim potongan {n}, silakan ulangi"}, 502
        return {"status": "success", "data": {"part_number": n}}, 200


@video_ns.route("/multipart/complete")
class VideoMultipartCompleteResource(Resource):
    @video_ns.expect(mp_token_model)
    @role_required(["admin", "mentor"])
    def post(self):
        """Akses: (admin/mentor), Gabungkan semua potongan jadi satu video (dan pasang ke materi bila ada)"""
        t, err = _mp_token()
        if err:
            return err
        key = t["k"]
        try:
            r2.mp_complete(key, t["u"])
            size = r2.head(key)["ContentLength"]
        except (BotoCoreError, ClientError, ValueError) as e:
            print(f"[video multipart complete] Error: {e}")
            return {"status": "error", "message": "Gagal menggabungkan video, silakan upload ulang"}, 502
        if size != t["s"]:
            r2.delete(key)
            return {"status": "error", "message": "Ukuran video di R2 tidak sesuai, silakan upload ulang"}, 400

        if t["j"]:
            row, err = _load(t["j"], t["i"])
            if err:
                r2.delete(key)
                return err
            return _attach_to_materi(t["j"], t["i"], row, key, size)

        _log("library-upload", "-", 0, key)
        data = {"provider": "r2", "key": key, "url_file": r2.R2_PREFIX + key, "size_bytes": size}
        return {"status": "success", "message": "Video berhasil diupload ke R2", "data": _faststart_warning(data, key)}, 201


@video_ns.route("/multipart/abort")
class VideoMultipartAbortResource(Resource):
    @video_ns.expect(mp_token_model)
    @role_required(["admin", "mentor"])
    def post(self):
        """Akses: (admin/mentor), Batalkan upload dan buang potongan yang sudah terkirim"""
        t, err = _mp_token()
        if err:
            return err
        try:
            r2.mp_abort(t["k"], t["u"])
        except (BotoCoreError, ClientError) as e:
            print(f"[video multipart abort] R2 error: {e}")  # upload menggantung tidak dihitung sebagai object
        return {"status": "success", "message": "Upload dibatalkan"}, 200
