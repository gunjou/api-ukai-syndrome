import os

from flask import request
from flask_jwt_extended import get_jwt, get_jwt_identity
from flask_restx import Namespace, Resource, fields, reqparse

from .utils.decorator import role_required
from .query.q_jadwal_materi import *

jadwal_materi_ns = Namespace("jadwal-materi", description="Lampiran Materi pada Jadwal")

lampiran_model = jadwal_materi_ns.model("JadwalMateriLampiran", {
    "id_materi": fields.List(fields.Integer, required=True, description="Daftar ID materi yang dilampirkan"),
})

options_parser = reqparse.RequestParser()
options_parser.add_argument("search", type=str, required=False, help="Cari judul materi")
options_parser.add_argument("limit", type=int, default=20, required=False, help="Jumlah data (maks 50)")
options_parser.add_argument("id_modul", type=int, required=False, help="Filter modul (mis. modul Materi Offline)")


# shortcut: id modul "Materi Offline" dari env (default 200); sama dengan konstanta di frontend
MATERI_OFFLINE_MODUL_ID = int(os.getenv("MATERI_OFFLINE_MODUL_ID", "200"))


def _is_mentor():
    return get_jwt().get("role") == "mentor"


def _cek_materi_milik(id_materi_list):
    """Materi harus aktif; mentor hanya boleh materi miliknya sendiri. Return response error atau None."""
    owners = get_materi_owner_map(id_materi_list)
    if owners is None:
        return {"status": "error", "message": "Gagal validasi materi"}, 500
    invalid = [i for i in id_materi_list if i not in owners]
    if invalid:
        return {"status": "error", "message": f"Materi tidak ditemukan: {invalid}"}, 400
    if _is_mentor():
        me = str(get_jwt_identity())
        bukan_milik = [i for i in id_materi_list if str(owners[i]["id_owner"]) != me]
        if bukan_milik:
            return {"status": "error", "message": "Akses ditolak. Materi ini bukan milik Anda."}, 403
    return None


def _cek_akses_jadwal(id_mentor_jadwal):
    """Admin bebas; mentor hanya jadwal miliknya. Return response error atau None."""
    if get_jwt().get("role") == "mentor" and str(id_mentor_jadwal) != str(get_jwt_identity()):
        return {"status": "error", "message": "Akses ditolak. Jadwal ini bukan milik Anda."}, 403
    return None


@jadwal_materi_ns.route("/materi-options")
class JadwalMateriOptionsResource(Resource):
    @jadwal_materi_ns.expect(options_parser)
    @role_required("admin")
    def get(self):
        """Akses: (admin), Dropdown materi aktif untuk dilampirkan ke jadwal"""
        args = options_parser.parse_args()
        limit = min(max(args.get("limit") or 20, 1), 50)
        result = get_materi_options(args.get("search"), limit, args.get("id_modul"))
        if result is None:
            return {"status": "error", "message": "Gagal mengambil data materi"}, 500
        return {"status": "success", "data": result}, 200


@jadwal_materi_ns.route("/<int:id_jadwal>")
class JadwalMateriResource(Resource):
    @role_required(["admin", "mentor"])
    def get(self, id_jadwal):
        """Akses: (admin/mentor), Daftar materi yang dilampirkan pada jadwal"""
        jadwal = get_jadwal_aktif(id_jadwal)
        if not jadwal:
            return {"status": "error", "message": "Jadwal tidak ditemukan"}, 404
        denied = _cek_akses_jadwal(jadwal["id_mentor"])
        if denied:
            return denied

        result = get_materi_by_jadwal(id_jadwal)
        if result is None:
            return {"status": "error", "message": "Gagal mengambil lampiran materi"}, 500
        return {"status": "success", "total": len(result), "data": result}, 200

    @jadwal_materi_ns.expect(lampiran_model)
    @role_required(["admin", "mentor"])
    def post(self, id_jadwal):
        """Akses: (admin/mentor), Lampirkan satu/banyak materi ke jadwal"""
        payload = request.get_json(silent=True) or {}
        ids = payload.get("id_materi")
        if isinstance(ids, int):
            ids = [ids]
        if not isinstance(ids, list) or not ids or not all(isinstance(i, int) and i > 0 for i in ids):
            return {"status": "error", "message": "id_materi wajib berupa list ID yang valid"}, 400
        ids = list(dict.fromkeys(ids))

        jadwal = get_jadwal_aktif(id_jadwal)
        if not jadwal:
            return {"status": "error", "message": "Jadwal tidak ditemukan"}, 404
        denied = _cek_akses_jadwal(jadwal["id_mentor"])
        if denied:
            return denied

        err = _cek_materi_milik(ids)
        if err:
            return err

        inserted = insert_jadwal_materi(id_jadwal, ids, get_jwt_identity())
        if inserted is None:
            return {"status": "error", "message": "Gagal melampirkan materi"}, 500
        return {
            "status": "success",
            "message": f"{inserted} materi dilampirkan, {len(ids) - inserted} sudah terlampir sebelumnya",
        }, 201


@jadwal_materi_ns.route("/item/<int:id_jadwal_materi>")
class JadwalMateriItemResource(Resource):
    @role_required(["admin", "mentor"])
    def delete(self, id_jadwal_materi):
        """Akses: (admin/mentor), Lepas lampiran materi dari jadwal"""
        item = get_jadwal_materi_by_id(id_jadwal_materi)
        if not item:
            return {"status": "error", "message": "Lampiran tidak ditemukan"}, 404
        denied = _cek_akses_jadwal(item["id_mentor"])
        if denied:
            return denied
        if _is_mentor() and str(item["id_owner"]) != str(get_jwt_identity()):
            return {"status": "error", "message": "Akses ditolak. Materi ini bukan milik Anda."}, 403

        ok = delete_jadwal_materi(id_jadwal_materi, get_jwt_identity())
        if not ok:
            return {"status": "error", "message": "Gagal melepas lampiran"}, 500
        return {"status": "success", "message": "Lampiran materi berhasil dilepas"}, 200


"""#== Group: baris grup di admin berisi banyak id_jadwal ==#"""
group_model = jadwal_materi_ns.model("JadwalMateriGroup", {
    "id_jadwal": fields.List(fields.Integer, required=True, description="Daftar ID jadwal dalam grup"),
    "id_materi": fields.List(fields.Integer, required=True, description="Daftar ID materi"),
})

group_parser = reqparse.RequestParser()
group_parser.add_argument("id_jadwal", type=int, action="append", required=True, help="ID jadwal (boleh berulang)")


def _id_list(value):
    """Normalisasi ke list int positif unik; None kalau tidak valid."""
    if isinstance(value, int):
        value = [value]
    if not isinstance(value, list) or not value or not all(isinstance(i, int) and i > 0 for i in value):
        return None
    return list(dict.fromkeys(value))


def _cek_jadwal_group(id_jadwal_list):
    """Semua jadwal harus aktif; mentor harus pemilik semuanya. Return response error atau None."""
    if len(id_jadwal_list) > 100:
        return {"status": "error", "message": "Maksimal 100 jadwal sekaligus"}, 400
    rows = get_jadwal_aktif_list(id_jadwal_list)
    if rows is None:
        return {"status": "error", "message": "Gagal validasi jadwal"}, 500
    if len(rows) != len(id_jadwal_list):
        return {"status": "error", "message": "Sebagian jadwal tidak ditemukan"}, 404
    for row in rows:
        denied = _cek_akses_jadwal(row["id_mentor"])
        if denied:
            return denied
    return None


@jadwal_materi_ns.route("/group")
class JadwalMateriGroupResource(Resource):
    @jadwal_materi_ns.expect(group_parser)
    @role_required(["admin", "mentor"])
    def get(self):
        """Akses: (admin/mentor), Lampiran gabungan untuk beberapa jadwal (?id_jadwal=1&id_jadwal=2)"""
        ids = _id_list(group_parser.parse_args().get("id_jadwal"))
        if not ids:
            return {"status": "error", "message": "id_jadwal wajib diisi"}, 400
        err = _cek_jadwal_group(ids)
        if err:
            return err
        result = get_materi_by_jadwal_group(ids)
        if result is None:
            return {"status": "error", "message": "Gagal mengambil lampiran materi"}, 500
        return {"status": "success", "total": len(result), "total_jadwal": len(ids), "data": result}, 200

    @jadwal_materi_ns.expect(group_model)
    @role_required(["admin", "mentor"])
    def post(self):
        """Akses: (admin/mentor), Lampirkan materi ke semua jadwal dalam grup"""
        payload = request.get_json(silent=True) or {}
        ids_jadwal, ids_materi = _id_list(payload.get("id_jadwal")), _id_list(payload.get("id_materi"))
        if not ids_jadwal or not ids_materi:
            return {"status": "error", "message": "id_jadwal dan id_materi wajib berupa list ID yang valid"}, 400
        err = _cek_jadwal_group(ids_jadwal)
        if err:
            return err

        err = _cek_materi_milik(ids_materi)
        if err:
            return err

        inserted = insert_jadwal_materi_group(ids_jadwal, ids_materi, get_jwt_identity())
        if inserted is None:
            return {"status": "error", "message": "Gagal melampirkan materi"}, 500
        return {"status": "success", "message": f"{len(ids_materi)} materi dilampirkan ke {len(ids_jadwal)} jadwal"}, 201

    @jadwal_materi_ns.expect(group_model)
    @role_required(["admin", "mentor"])
    def delete(self):
        """Akses: (admin/mentor), Lepas materi dari semua jadwal dalam grup (body: id_jadwal list, id_materi list)"""
        payload = request.get_json(silent=True) or {}
        ids_jadwal, ids_materi = _id_list(payload.get("id_jadwal")), _id_list(payload.get("id_materi"))
        if not ids_jadwal or not ids_materi or len(ids_materi) != 1:
            return {"status": "error", "message": "id_jadwal wajib list, id_materi wajib tepat 1 ID"}, 400
        err = _cek_jadwal_group(ids_jadwal)
        if err:
            return err
        if _is_mentor():
            owners = get_materi_owner_map(ids_materi) or {}
            if str((owners.get(ids_materi[0]) or {}).get("id_owner")) != str(get_jwt_identity()):
                return {"status": "error", "message": "Akses ditolak. Materi ini bukan milik Anda."}, 403

        removed = delete_jadwal_materi_group(ids_jadwal, ids_materi[0], get_jwt_identity())
        if removed is None:
            return {"status": "error", "message": "Gagal melepas lampiran"}, 500
        if removed == 0:
            return {"status": "error", "message": "Lampiran tidak ditemukan"}, 404
        return {"status": "success", "message": f"Materi dilepas dari {removed} jadwal"}, 200


"""#== Buat / nonaktifkan materi langsung dari jadwal (dipakai mentor) ==#"""
buat_materi_model = jadwal_materi_ns.model("JadwalMateriBuat", {
    "id_jadwal": fields.List(fields.Integer, required=True, description="Daftar ID jadwal dalam grup"),
    "judul": fields.String(required=True, description="Judul materi"),
    "tipe_materi": fields.String(required=True, description="document / video"),
    "url_file": fields.String(required=True, description="Link file (http/https)"),
    "is_downloadable": fields.Integer(required=False, description="1 / 0 (default 0)"),
})


@jadwal_materi_ns.route("/group/materi")
class JadwalMateriBuatResource(Resource):
    @jadwal_materi_ns.expect(buat_materi_model)
    @role_required(["admin", "mentor"])
    def post(self):
        """Akses: (admin/mentor), Buat materi baru di modul Materi Offline + lampirkan ke semua jadwal grup"""
        payload = request.get_json(silent=True) or {}
        ids_jadwal = _id_list(payload.get("id_jadwal"))
        judul = str(payload.get("judul") or "").strip()
        tipe = payload.get("tipe_materi")
        url_file = str(payload.get("url_file") or "").strip()
        is_downloadable = payload.get("is_downloadable", 0)

        if not ids_jadwal:
            return {"status": "error", "message": "id_jadwal wajib berupa list ID yang valid"}, 400
        if not judul or len(judul) > 255:
            return {"status": "error", "message": "Judul wajib diisi (maks 255 karakter)"}, 400
        if tipe not in ("document", "video"):
            return {"status": "error", "message": "tipe_materi harus 'document' atau 'video'"}, 400
        if not url_file.startswith(("http://", "https://")):
            return {"status": "error", "message": "url_file harus berupa link http/https"}, 400
        if is_downloadable not in (0, 1, True, False):
            return {"status": "error", "message": "is_downloadable harus 0 atau 1"}, 400

        err = _cek_jadwal_group(ids_jadwal)
        if err:
            return err

        created = create_materi_and_attach({
            "id_modul": MATERI_OFFLINE_MODUL_ID,
            "tipe_materi": tipe,
            "judul": judul,
            "url_file": url_file,
            "is_downloadable": int(is_downloadable),
        }, ids_jadwal, get_jwt_identity())
        if created is None:
            return {"status": "error", "message": "Gagal membuat materi"}, 500
        return {
            "status": "success",
            "message": f"Materi '{created['judul']}' dibuat dan dilampirkan ke {len(ids_jadwal)} jadwal",
            "data": created,
        }, 201


@jadwal_materi_ns.route("/materi/<int:id_materi>")
class JadwalMateriNonaktifResource(Resource):
    @role_required(["admin", "mentor"])
    def delete(self, id_materi):
        """Akses: (admin/mentor), Nonaktifkan materi modul Materi Offline (mentor: hanya miliknya)"""
        owners = get_materi_owner_map([id_materi])
        if owners is None:
            return {"status": "error", "message": "Gagal validasi materi"}, 500
        info = owners.get(id_materi)
        if not info:
            return {"status": "error", "message": "Materi tidak ditemukan"}, 404
        if info["id_modul"] != MATERI_OFFLINE_MODUL_ID:
            return {"status": "error", "message": "Hanya materi modul Materi Offline yang bisa dihapus dari jadwal"}, 403
        if _is_mentor() and str(info["id_owner"]) != str(get_jwt_identity()):
            return {"status": "error", "message": "Akses ditolak. Materi ini bukan milik Anda."}, 403

        judul = nonaktifkan_materi(id_materi, get_jwt_identity())
        if judul is None:
            return {"status": "error", "message": "Gagal menghapus materi"}, 500
        return {"status": "success", "message": f"Materi '{judul}' berhasil dihapus"}, 200


@jadwal_materi_ns.route("/summary")
class JadwalMateriSummaryResource(Resource):
    @jadwal_materi_ns.expect(group_parser)
    @role_required(["admin", "mentor"])
    def get(self):
        """Akses: (admin/mentor), Jumlah lampiran per jadwal (?id_jadwal=1&id_jadwal=2). Mentor: hanya jadwal miliknya"""
        ids = _id_list(group_parser.parse_args().get("id_jadwal"))
        if not ids:
            return {"status": "error", "message": "id_jadwal wajib diisi"}, 400
        if len(ids) > 500:
            return {"status": "error", "message": "Maksimal 500 jadwal sekaligus"}, 400
        result = get_jumlah_lampiran(ids, get_jwt_identity() if _is_mentor() else None)
        if result is None:
            return {"status": "error", "message": "Gagal mengambil ringkasan lampiran"}, 500
        return {"status": "success", "data": result}, 200
