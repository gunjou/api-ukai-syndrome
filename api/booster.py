from flask import request, send_file
from werkzeug.datastructures import FileStorage
from flask_restx import Namespace, Resource, fields, reqparse, inputs
from sqlalchemy.exc import SQLAlchemyError

from .utils.decorator import role_required
from flask_jwt_extended import get_jwt_identity
from .query.q_kelompok import is_valid_batch, BULK_ALLOWED_EXTENSIONS, BULK_MAX_FILE_SIZE
from .query.q_booster import (
    is_nama_booster_exists, count_peserta_booster, has_upcoming_jadwal_booster,
    get_all_booster, get_dropdown_booster, get_booster_by_id,
    insert_booster, update_booster, delete_booster,
    get_peserta_booster, get_peserta_tersedia_booster, assign_peserta_booster,
    get_booster_peserta_by_id, delete_booster_peserta,
    is_nama_booster_kelompok_exists, has_upcoming_jadwal_booster_kelompok,
    get_all_booster_kelompok, get_booster_kelompok_by_id, insert_booster_kelompok,
    update_booster_kelompok, delete_booster_kelompok, get_anggota_booster_kelompok,
    get_peserta_tersedia_booster_kelompok, assign_peserta_booster_kelompok,
    delete_booster_kelompok_peserta,
    get_booster_mentor, get_booster_modul, assign_booster_relasi,
    get_active_booster_relasi_ids, delete_booster_relasi,
    import_bulk_booster, build_template_booster,
    get_booster_by_mentor, is_mentor_of_booster,
    get_booster_tryout, is_valid_tryout, is_tryout_dipakai_kelas
)
from .query.q_jadwal import is_valid_mentor
from .query.q_materi import is_valid_modul


booster_ns = Namespace("booster", description="Manajemen Booster (program tambahan peserta terpilih)")


# ============================================================================ #
#                                #ANCHOR - MODEL                               #
# ============================================================================ #

booster_model = booster_ns.model("Booster", {
    "id_batch": fields.Integer(required=True, description="ID batch booster"),
    "nama_booster": fields.String(required=True, description="Nama booster", example="Booster Farmakologi"),
    "deskripsi": fields.String(required=False, description="Deskripsi booster")
})


assign_peserta_booster_model = booster_ns.model("AssignPesertaBooster", {
    "id_peserta": fields.List(
        fields.Integer,
        required=True,
        description="Daftar ID peserta yang akan dimasukkan ke booster",
        example=[1, 2, 3]
    )
})


# ============================================================================ #
#                                #ANCHOR - PARSER                              #
# ============================================================================ #

booster_parser = booster_ns.parser()
booster_parser.add_argument("page", type=int, required=False, default=1, location="args", help="Halaman")
booster_parser.add_argument("limit", type=int, required=False, default=20, location="args", help="Jumlah data per halaman, maksimum 100")
booster_parser.add_argument("search", type=str, required=False, location="args", help="Search nama booster/batch")
booster_parser.add_argument("id_batch", type=int, required=False, location="args", help="Filter berdasarkan batch")


booster_dropdown_parser = booster_ns.parser()
booster_dropdown_parser.add_argument("id_batch", type=int, required=False, location="args", help="Filter berdasarkan batch")


booster_peserta_tersedia_parser = booster_ns.parser()
booster_peserta_tersedia_parser.add_argument("search", type=str, required=False, location="args", help="Search nama/email/kelas peserta")



# ============================================================================ #
#                          #ANCHOR - HELPER VALIDASI                           #
# ============================================================================ #

def validate_booster_payload(data):
    if not data:
        return None, ({"status": "error", "message": "Request body tidak boleh kosong"}, 400)

    missing_fields = [f for f in ("id_batch", "nama_booster") if data.get(f) in (None, "")]

    if missing_fields:
        return None, ({
            "status": "error",
            "message": f"Field wajib diisi: {', '.join(missing_fields)}"
        }, 400)

    nama_booster = str(data["nama_booster"]).strip()

    if not nama_booster:
        return None, ({"status": "error", "message": "nama_booster tidak boleh kosong"}, 400)

    if len(nama_booster) > 100:
        return None, ({"status": "error", "message": "nama_booster maksimal 100 karakter"}, 400)

    try:
        id_batch = int(data["id_batch"])
    except (TypeError, ValueError):
        return None, ({"status": "error", "message": "id_batch harus berupa angka"}, 400)

    deskripsi = data.get("deskripsi")
    deskripsi = str(deskripsi).strip() or None if deskripsi is not None else None

    return {
        "id_batch": id_batch,
        "nama_booster": nama_booster,
        "deskripsi": deskripsi
    }, None



# ============================================================================ #
#                     #ANCHOR - MANAJEMEN BOOSTER BY ADMIN                     #
# ============================================================================ #

@booster_ns.route("")
class BoosterListResource(Resource):

    @role_required("admin")
    @booster_ns.expect(booster_parser)
    def get(self):
        """Akses: admin, List booster + pagination + search + filter batch"""

        try:
            args = booster_parser.parse_args()
            page = args.get("page") or 1
            limit = args.get("limit") or 20

            if page < 1:
                return {"status": "error", "message": "Parameter page harus lebih besar dari 0"}, 400

            if not 1 <= limit <= 100:
                return {"status": "error", "message": "Parameter limit harus berada antara 1 dan 100"}, 400

            result = get_all_booster(
                id_batch=args.get("id_batch"),
                search=args.get("search"),
                page=page,
                limit=limit
            )

            return {
                "status": "success",
                "data": result["data"],
                "meta": {
                    "total": result["total"],
                    "page": result["page"],
                    "limit": result["limit"],
                    "total_page": result["total_page"]
                }
            }, 200

        except SQLAlchemyError as e:
            print(f"[GET /booster] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500


    @role_required("admin")
    @booster_ns.expect(booster_model)
    def post(self):
        """Akses: admin, Membuat booster baru"""

        payload, error = validate_booster_payload(request.get_json(silent=True))

        if error:
            return error

        try:
            if not is_valid_batch(payload["id_batch"]):
                return {"status": "error", "message": "Batch tidak ditemukan"}, 404

            if is_nama_booster_exists(payload["id_batch"], payload["nama_booster"]):
                return {"status": "error", "message": "Nama booster sudah digunakan pada batch tersebut"}, 409

            result = insert_booster(payload)

            if not result:
                return {"status": "error", "message": "Gagal membuat booster"}, 400

            return {"status": "success", "message": "Booster berhasil dibuat", "data": result}, 201

        except SQLAlchemyError as e:
            print(f"[POST /booster] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500



@booster_ns.route("/all")
class BoosterDropdownResource(Resource):

    @role_required("admin")
    @booster_ns.expect(booster_dropdown_parser)
    def get(self):
        """Akses: admin, Dropdown booster (id + nama saja)"""

        try:
            id_batch = booster_dropdown_parser.parse_args().get("id_batch")
            result = get_dropdown_booster(id_batch)

            return {"status": "success", "data": result, "meta": {"total": len(result)}}, 200

        except SQLAlchemyError as e:
            print(f"[GET /booster/all] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500



@booster_ns.route("/<int:id_booster>")
class BoosterResource(Resource):

    @role_required("admin")
    def get(self, id_booster):
        """Akses: admin, Detail booster beserta pesertanya"""

        try:
            booster = get_booster_by_id(id_booster)

            if not booster:
                return {"status": "error", "message": "Booster tidak ditemukan"}, 404

            peserta = get_peserta_booster(id_booster)

            return {
                "status": "success",
                "data": {**booster, "jumlah_peserta": len(peserta), "peserta": peserta}
            }, 200

        except SQLAlchemyError as e:
            print(f"[GET /booster/{id_booster}] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500


    @role_required("admin")
    @booster_ns.expect(booster_model)
    def put(self, id_booster):
        """Akses: admin, Mengubah data booster"""

        payload, error = validate_booster_payload(request.get_json(silent=True))

        if error:
            return error

        try:
            existing = get_booster_by_id(id_booster)

            if not existing:
                return {"status": "error", "message": "Booster tidak ditemukan"}, 404

            if not is_valid_batch(payload["id_batch"]):
                return {"status": "error", "message": "Batch tidak ditemukan"}, 404

            if payload["id_batch"] != existing["id_batch"] and count_peserta_booster(id_booster) > 0:
                return {
                    "status": "error",
                    "message": "Batch tidak dapat diubah karena booster masih memiliki peserta"
                }, 400

            if is_nama_booster_exists(payload["id_batch"], payload["nama_booster"], exclude_id_booster=id_booster):
                return {"status": "error", "message": "Nama booster sudah digunakan pada batch tersebut"}, 409

            result = update_booster({"id_booster": id_booster, **payload})

            if not result:
                return {"status": "error", "message": "Gagal mengubah booster"}, 400

            return {"status": "success", "message": "Booster berhasil diubah", "data": result}, 200

        except SQLAlchemyError as e:
            print(f"[PUT /booster/{id_booster}] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500


    @role_required("admin")
    def delete(self, id_booster):
        """Akses: admin, Soft delete booster beserta peserta, kelompok, mentor, dan modulnya"""

        try:
            if not get_booster_by_id(id_booster):
                return {"status": "error", "message": "Booster tidak ditemukan"}, 404

            if has_upcoming_jadwal_booster(id_booster):
                return {
                    "status": "error",
                    "message": "Booster tidak dapat dihapus karena masih memiliki jadwal aktif yang akan datang"
                }, 400

            if not delete_booster(id_booster):
                return {"status": "error", "message": "Gagal menghapus booster"}, 400

            return {"status": "success", "message": "Booster berhasil dihapus"}, 200

        except SQLAlchemyError as e:
            print(f"[DELETE /booster/{id_booster}] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500



# ============================================================================ #
#                       #ANCHOR - PESERTA BOOSTER BY ADMIN                     #
# ============================================================================ #

@booster_ns.route("/<int:id_booster>/peserta-tersedia")
class BoosterPesertaTersediaResource(Resource):

    @role_required("admin")
    @booster_ns.expect(booster_peserta_tersedia_parser)
    def get(self, id_booster):
        """Akses: admin, Peserta kelas pada batch booster yang bukan peserta booster ini (beserta booster saat ini, jika ada)"""

        try:
            booster = get_booster_by_id(id_booster)

            if not booster:
                return {"status": "error", "message": "Booster tidak ditemukan"}, 404

            search = booster_peserta_tersedia_parser.parse_args().get("search")
            result = get_peserta_tersedia_booster(booster["id_batch"], id_booster, search)

            return {"status": "success", "data": result, "meta": {"total": len(result)}}, 200

        except SQLAlchemyError as e:
            print(f"[GET /booster/{id_booster}/peserta-tersedia] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500



@booster_ns.route("/<int:id_booster>/peserta")
class BoosterPesertaResource(Resource):

    @role_required("admin")
    @booster_ns.expect(assign_peserta_booster_model)
    def post(self, id_booster):
        """Akses: admin, Assign/pindahkan peserta ke booster. Peserta di booster lain pada batch yang sama akan dipindahkan (kelompok booster lamanya ikut dilepas). Body: { "id_peserta": [1,2,3] }"""

        data = request.get_json(silent=True)

        if not data:
            return {"status": "error", "message": "Request body tidak boleh kosong"}, 400

        list_id_peserta = data.get("id_peserta")

        if not isinstance(list_id_peserta, list) or not list_id_peserta:
            return {"status": "error", "message": "id_peserta wajib berupa list dan tidak boleh kosong"}, 400

        try:
            list_id_peserta = list(dict.fromkeys(int(i) for i in list_id_peserta))
        except (TypeError, ValueError):
            return {"status": "error", "message": "Seluruh id_peserta harus berupa angka"}, 400

        try:
            booster = get_booster_by_id(id_booster)

            if not booster:
                return {"status": "error", "message": "Booster tidak ditemukan"}, 404

            result = assign_peserta_booster(id_booster, booster["id_batch"], list_id_peserta)

            if not result:
                return {"status": "error", "message": "Gagal menambahkan peserta ke booster"}, 400

            if result.get("status") == "INVALID":
                return {
                    "status": "error",
                    "message": "Sebagian peserta tidak dapat dimasukkan ke booster",
                    "data": {"errors": result.get("errors", [])}
                }, 422

            return {
                "status": "success",
                "message": "Peserta berhasil ditambahkan ke booster",
                "data": {
                    "id_booster": id_booster,
                    "inserted_rows": result.get("inserted_rows", 0),
                    "moved_rows": result.get("moved_rows", 0),
                    "reactivated_rows": result.get("reactivated_rows", 0)
                }
            }, 201

        except SQLAlchemyError as e:
            print(f"[POST /booster/{id_booster}/peserta] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500



@booster_ns.route("/peserta/<int:id_booster_peserta>")
class BoosterPesertaDetailResource(Resource):

    @role_required("admin")
    def delete(self, id_booster_peserta):
        """Akses: admin, Mengeluarkan peserta dari booster (soft delete, termasuk kelompok booster-nya)"""

        try:
            if not get_booster_peserta_by_id(id_booster_peserta):
                return {"status": "error", "message": "Data peserta booster tidak ditemukan"}, 404

            if not delete_booster_peserta(id_booster_peserta):
                return {"status": "error", "message": "Gagal mengeluarkan peserta dari booster"}, 400

            return {"status": "success", "message": "Peserta berhasil dikeluarkan dari booster"}, 200

        except SQLAlchemyError as e:
            print(f"[DELETE /booster/peserta/{id_booster_peserta}] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500



# ============================================================================ #
#                     #ANCHOR - HELPER LIST ID (KELOMPOK/MENTOR/MODUL)         #
# ============================================================================ #

booster_kelompok_model = booster_ns.model("BoosterKelompok", {
    "nama_kelompok": fields.String(required=True, description="Nama kelompok booster", example="Kelompok Booster 1")
})

booster_mentor_model = booster_ns.model("BoosterMentor", {
    "id_mentor": fields.List(fields.Integer, required=True, example=[10, 11])
})

booster_modul_model = booster_ns.model("BoosterModul", {
    "id_modul": fields.List(fields.Integer, required=True, example=[5, 6])
})


def parse_id_list(data, key):
    """Ambil list id unik dari body. Return (list, None) atau (None, error response)."""
    values = (data or {}).get(key)

    if not isinstance(values, list) or not values:
        return None, ({"status": "error", "message": f"{key} wajib berupa list dan tidak boleh kosong"}, 400)

    try:
        return list(dict.fromkeys(int(i) for i in values)), None
    except (TypeError, ValueError):
        return None, ({"status": "error", "message": f"Seluruh {key} harus berupa angka"}, 400)


def parse_nama_kelompok(data):
    nama = str((data or {}).get("nama_kelompok") or "").strip()

    if not nama:
        return None, ({"status": "error", "message": "nama_kelompok wajib diisi"}, 400)

    if len(nama) > 100:
        return None, ({"status": "error", "message": "nama_kelompok maksimal 100 karakter"}, 400)

    return nama, None



# ============================================================================ #
#                     #ANCHOR - KELOMPOK BOOSTER BY ADMIN                      #
# ============================================================================ #

@booster_ns.route("/<int:id_booster>/kelompok")
class BoosterKelompokListResource(Resource):

    @role_required("admin")
    def get(self, id_booster):
        """Akses: admin, List kelompok pada booster"""

        try:
            if not get_booster_by_id(id_booster):
                return {"status": "error", "message": "Booster tidak ditemukan"}, 404

            result = get_all_booster_kelompok(id_booster)

            return {"status": "success", "data": result, "meta": {"total": len(result)}}, 200

        except SQLAlchemyError as e:
            print(f"[GET /booster/{id_booster}/kelompok] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500


    @role_required("admin")
    @booster_ns.expect(booster_kelompok_model)
    def post(self, id_booster):
        """Akses: admin, Membuat kelompok pada booster"""

        nama, error = parse_nama_kelompok(request.get_json(silent=True))

        if error:
            return error

        try:
            if not get_booster_by_id(id_booster):
                return {"status": "error", "message": "Booster tidak ditemukan"}, 404

            if is_nama_booster_kelompok_exists(id_booster, nama):
                return {"status": "error", "message": "Nama kelompok sudah digunakan pada booster ini"}, 409

            result = insert_booster_kelompok(id_booster, nama)

            if not result:
                return {"status": "error", "message": "Gagal membuat kelompok booster"}, 400

            return {"status": "success", "message": "Kelompok booster berhasil dibuat", "data": result}, 201

        except SQLAlchemyError as e:
            print(f"[POST /booster/{id_booster}/kelompok] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500



@booster_ns.route("/kelompok/<int:id_booster_kelompok>")
class BoosterKelompokResource(Resource):

    @role_required("admin")
    def get(self, id_booster_kelompok):
        """Akses: admin, Detail kelompok booster beserta anggotanya"""

        try:
            kelompok = get_booster_kelompok_by_id(id_booster_kelompok)

            if not kelompok:
                return {"status": "error", "message": "Kelompok booster tidak ditemukan"}, 404

            anggota = get_anggota_booster_kelompok(id_booster_kelompok)

            return {
                "status": "success",
                "data": {**kelompok, "jumlah_anggota": len(anggota), "anggota": anggota}
            }, 200

        except SQLAlchemyError as e:
            print(f"[GET /booster/kelompok/{id_booster_kelompok}] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500


    @role_required("admin")
    @booster_ns.expect(booster_kelompok_model)
    def put(self, id_booster_kelompok):
        """Akses: admin, Mengubah nama kelompok booster"""

        nama, error = parse_nama_kelompok(request.get_json(silent=True))

        if error:
            return error

        try:
            kelompok = get_booster_kelompok_by_id(id_booster_kelompok)

            if not kelompok:
                return {"status": "error", "message": "Kelompok booster tidak ditemukan"}, 404

            if is_nama_booster_kelompok_exists(kelompok["id_booster"], nama, exclude_id=id_booster_kelompok):
                return {"status": "error", "message": "Nama kelompok sudah digunakan pada booster ini"}, 409

            result = update_booster_kelompok(id_booster_kelompok, nama)

            if not result:
                return {"status": "error", "message": "Gagal mengubah kelompok booster"}, 400

            return {"status": "success", "message": "Kelompok booster berhasil diubah", "data": result}, 200

        except SQLAlchemyError as e:
            print(f"[PUT /booster/kelompok/{id_booster_kelompok}] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500


    @role_required("admin")
    def delete(self, id_booster_kelompok):
        """Akses: admin, Soft delete kelompok booster beserta anggotanya"""

        try:
            if not get_booster_kelompok_by_id(id_booster_kelompok):
                return {"status": "error", "message": "Kelompok booster tidak ditemukan"}, 404

            if has_upcoming_jadwal_booster_kelompok(id_booster_kelompok):
                return {
                    "status": "error",
                    "message": "Kelompok booster tidak dapat dihapus karena masih memiliki jadwal aktif yang akan datang"
                }, 400

            if not delete_booster_kelompok(id_booster_kelompok):
                return {"status": "error", "message": "Gagal menghapus kelompok booster"}, 400

            return {"status": "success", "message": "Kelompok booster berhasil dihapus"}, 200

        except SQLAlchemyError as e:
            print(f"[DELETE /booster/kelompok/{id_booster_kelompok}] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500



@booster_ns.route("/kelompok/<int:id_booster_kelompok>/peserta-tersedia")
class BoosterKelompokPesertaTersediaResource(Resource):

    @role_required("admin")
    @booster_ns.expect(booster_peserta_tersedia_parser)
    def get(self, id_booster_kelompok):
        """Akses: admin, Peserta booster yang bukan anggota kelompok ini (beserta kelompok booster saat ini, jika ada)"""

        try:
            kelompok = get_booster_kelompok_by_id(id_booster_kelompok)

            if not kelompok:
                return {"status": "error", "message": "Kelompok booster tidak ditemukan"}, 404

            search = booster_peserta_tersedia_parser.parse_args().get("search")
            result = get_peserta_tersedia_booster_kelompok(kelompok["id_booster"], id_booster_kelompok, search)

            return {"status": "success", "data": result, "meta": {"total": len(result)}}, 200

        except SQLAlchemyError as e:
            print(f"[GET /booster/kelompok/{id_booster_kelompok}/peserta-tersedia] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500



@booster_ns.route("/kelompok/<int:id_booster_kelompok>/peserta")
class BoosterKelompokPesertaResource(Resource):

    @role_required("admin")
    @booster_ns.expect(assign_peserta_booster_model)
    def post(self, id_booster_kelompok):
        """Akses: admin, Assign/pindahkan peserta booster ke kelompok ini. Peserta di kelompok lain pada booster yang sama akan dipindahkan. Body: { "id_peserta": [1,2,3] }"""

        list_id_peserta, error = parse_id_list(request.get_json(silent=True), "id_peserta")

        if error:
            return error

        try:
            kelompok = get_booster_kelompok_by_id(id_booster_kelompok)

            if not kelompok:
                return {"status": "error", "message": "Kelompok booster tidak ditemukan"}, 404

            result = assign_peserta_booster_kelompok(id_booster_kelompok, kelompok["id_booster"], list_id_peserta)

            if not result:
                return {"status": "error", "message": "Gagal menambahkan peserta ke kelompok booster"}, 400

            if result.get("status") == "INVALID":
                return {
                    "status": "error",
                    "message": "Sebagian peserta tidak dapat dimasukkan ke kelompok booster",
                    "data": {"errors": result.get("errors", [])}
                }, 422

            return {
                "status": "success",
                "message": "Peserta berhasil ditambahkan ke kelompok booster",
                "data": {
                    "id_booster_kelompok": id_booster_kelompok,
                    "inserted_rows": result.get("inserted_rows", 0),
                    "moved_rows": result.get("moved_rows", 0),
                    "reactivated_rows": result.get("reactivated_rows", 0)
                }
            }, 201

        except SQLAlchemyError as e:
            print(f"[POST /booster/kelompok/{id_booster_kelompok}/peserta] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500



@booster_ns.route("/kelompok/peserta/<int:id_booster_kelompok_peserta>")
class BoosterKelompokPesertaDetailResource(Resource):

    @role_required("admin")
    def delete(self, id_booster_kelompok_peserta):
        """Akses: admin, Mengeluarkan peserta dari kelompok booster (soft delete)"""

        try:
            if not delete_booster_kelompok_peserta(id_booster_kelompok_peserta):
                return {"status": "error", "message": "Data anggota kelompok booster tidak ditemukan"}, 404

            return {"status": "success", "message": "Peserta berhasil dikeluarkan dari kelompok booster"}, 200

        except SQLAlchemyError as e:
            print(f"[DELETE /booster/kelompok/peserta/{id_booster_kelompok_peserta}] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500



# ============================================================================ #
#                     #ANCHOR - MENTOR & MODUL BOOSTER BY ADMIN                #
# ============================================================================ #

BOOSTER_RELASI_API = {
    "mentor": {"key": "id_mentor", "label": "Mentor", "get": get_booster_mentor, "valid": is_valid_mentor},
    "modul": {"key": "id_modul", "label": "Modul", "get": get_booster_modul, "valid": is_valid_modul},
    # conflict: tryout booster harus khusus (tidak sedang dipakai kelas reguler)
    "tryout": {"key": "id_tryout", "label": "Tryout", "get": get_booster_tryout, "valid": is_valid_tryout,
               "conflict": (is_tryout_dipakai_kelas, "Tryout sudah dipakai kelas reguler, gunakan tryout khusus booster")},
}


def list_relasi(jenis, id_booster):
    try:
        if not get_booster_by_id(id_booster):
            return {"status": "error", "message": "Booster tidak ditemukan"}, 404

        result = BOOSTER_RELASI_API[jenis]["get"](id_booster)

        return {"status": "success", "data": result, "meta": {"total": len(result)}}, 200

    except SQLAlchemyError as e:
        print(f"[GET /booster/{id_booster}/{jenis}] Error: {e}")
        return {"status": "error", "message": "Internal server error"}, 500


def assign_relasi(jenis, id_booster):
    cfg = BOOSTER_RELASI_API[jenis]
    list_id, error = parse_id_list(request.get_json(silent=True), cfg["key"])

    if error:
        return error

    try:
        if not get_booster_by_id(id_booster):
            return {"status": "error", "message": "Booster tidak ditemukan"}, 404

        aktif = get_active_booster_relasi_ids(jenis, id_booster, list_id)
        errors = []
        conflict = False

        for i in list_id:
            if not cfg["valid"](i):
                errors.append({cfg["key"]: i, "message": f"{cfg['label']} tidak ditemukan atau tidak aktif"})
            elif i in aktif:
                errors.append({cfg["key"]: i, "message": f"{cfg['label']} sudah terdaftar di booster ini"})
            elif "conflict" in cfg and cfg["conflict"][0](i):
                errors.append({cfg["key"]: i, "message": cfg["conflict"][1]})
                conflict = True

        if errors:
            return {
                "status": "error",
                "message": f"Sebagian {cfg['label'].lower()} tidak dapat ditambahkan",
                "data": {"errors": errors}
            }, (409 if conflict else 422)

        result = assign_booster_relasi(jenis, id_booster, list_id)

        if not result:
            return {"status": "error", "message": f"Gagal menambahkan {cfg['label'].lower()} ke booster"}, 400

        return {
            "status": "success",
            "message": f"{cfg['label']} berhasil ditambahkan ke booster",
            "data": {"id_booster": id_booster, "inserted_rows": result[0], "reactivated_rows": result[1]}
        }, 201

    except SQLAlchemyError as e:
        print(f"[POST /booster/{id_booster}/{jenis}] Error: {e}")
        return {"status": "error", "message": "Internal server error"}, 500


def delete_relasi(jenis, id_relasi):
    try:
        if not delete_booster_relasi(jenis, id_relasi):
            return {"status": "error", "message": f"Data {jenis} booster tidak ditemukan"}, 404

        return {"status": "success", "message": f"{BOOSTER_RELASI_API[jenis]['label']} berhasil dikeluarkan dari booster"}, 200

    except SQLAlchemyError as e:
        print(f"[DELETE /booster/{jenis}/{id_relasi}] Error: {e}")
        return {"status": "error", "message": "Internal server error"}, 500



@booster_ns.route("/<int:id_booster>/mentor")
class BoosterMentorResource(Resource):

    @role_required("admin")
    def get(self, id_booster):
        """Akses: admin, List mentor booster"""
        return list_relasi("mentor", id_booster)

    @role_required("admin")
    @booster_ns.expect(booster_mentor_model)
    def post(self, id_booster):
        """Akses: admin, Tambah mentor ke booster. Body: { "id_mentor": [10, 11] }"""
        return assign_relasi("mentor", id_booster)



# Data peserta untuk mentor tanpa email & no_hp (kontak hanya untuk admin)
_PESERTA_FIELD_MENTOR = ("id_peserta", "nama", "nickname", "nama_kelas")


def _peserta_untuk_mentor(rows):
    return [{k: row.get(k) for k in _PESERTA_FIELD_MENTOR if k in row} for row in rows]


@booster_ns.route("/mentor/me")
class BoosterMentorSayaResource(Resource):

    @role_required("mentor")
    def get(self):
        """Akses: mentor, Daftar booster yang diampu mentor yang login"""

        try:
            data = get_booster_by_mentor(int(get_jwt_identity()))
            return {"status": "success", "data": data}, 200

        except SQLAlchemyError as e:
            print(f"[GET /booster/mentor/me] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500


@booster_ns.route("/mentor/me/<int:id_booster>")
class BoosterMentorSayaDetailResource(Resource):

    @role_required("mentor")
    def get(self, id_booster):
        """Akses: mentor, Detail booster yang diampu: peserta, kelompok beserta anggota, dan modul"""

        try:
            # 404 juga untuk booster milik mentor lain, agar keberadaannya tidak terbuka
            if not is_mentor_of_booster(int(get_jwt_identity()), id_booster):
                return {"status": "error", "message": "Booster tidak ditemukan"}, 404

            booster = get_booster_by_id(id_booster)
            if not booster:
                return {"status": "error", "message": "Booster tidak ditemukan"}, 404

            peserta = _peserta_untuk_mentor(get_peserta_booster(id_booster))
            kelompok = [
                {**k, "anggota": _peserta_untuk_mentor(get_anggota_booster_kelompok(k["id_booster_kelompok"]))}
                for k in get_all_booster_kelompok(id_booster)
            ]
            modul = [
                {k: m[k] for k in ("id_booster_modul", "id_modul", "judul", "deskripsi", "visibility")}
                for m in get_booster_modul(id_booster)
            ]

            return {
                "status": "success",
                "data": {
                    **booster,
                    "jumlah_peserta": len(peserta),
                    "peserta": peserta,
                    "kelompok": kelompok,
                    "modul": modul,
                }
            }, 200

        except SQLAlchemyError as e:
            print(f"[GET /booster/mentor/me/{id_booster}] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500


@booster_ns.route("/mentor/<int:id_booster_mentor>")
class BoosterMentorDetailResource(Resource):

    @role_required("admin")
    def delete(self, id_booster_mentor):
        """Akses: admin, Mengeluarkan mentor dari booster (soft delete)"""
        return delete_relasi("mentor", id_booster_mentor)



@booster_ns.route("/<int:id_booster>/modul")
class BoosterModulResource(Resource):

    @role_required("admin")
    def get(self, id_booster):
        """Akses: admin, List modul booster"""
        return list_relasi("modul", id_booster)

    @role_required("admin")
    @booster_ns.expect(booster_modul_model)
    def post(self, id_booster):
        """Akses: admin, Tambah modul ke booster. Body: { "id_modul": [5, 6] }"""
        return assign_relasi("modul", id_booster)



@booster_ns.route("/<int:id_booster>/tryout")
class BoosterTryoutResource(Resource):

    @role_required("admin")
    def get(self, id_booster):
        """Akses: admin, List tryout booster"""
        return list_relasi("tryout", id_booster)

    @role_required("admin")
    def post(self, id_booster):
        """Akses: admin, Tambah tryout ke booster. Body: { "id_tryout": [5, 6] }. Tryout harus khusus booster."""
        return assign_relasi("tryout", id_booster)


@booster_ns.route("/tryout/<int:id_booster_tryout>")
class BoosterTryoutDetailResource(Resource):

    @role_required("admin")
    def delete(self, id_booster_tryout):
        """Akses: admin, Melepas tryout dari booster (soft delete)"""
        return delete_relasi("tryout", id_booster_tryout)


@booster_ns.route("/modul/<int:id_booster_modul>")
class BoosterModulDetailResource(Resource):

    @role_required("admin")
    def delete(self, id_booster_modul):
        """Akses: admin, Mengeluarkan modul dari booster (soft delete)"""
        return delete_relasi("modul", id_booster_modul)



# ============================================================================ #
#                      #ANCHOR - BULK IMPORT PESERTA BOOSTER                   #
# ============================================================================ #

bulk_import_booster_parser = reqparse.RequestParser()
bulk_import_booster_parser.add_argument("file", type=FileStorage, location="files", required=True, help="File peserta booster (CSV/XLSX)")
bulk_import_booster_parser.add_argument("id_batch", type=int, location="form", required=True, help="ID batch booster")
bulk_import_booster_parser.add_argument("dry_run", type=inputs.boolean, location="form", required=False, default=False, help="true = hanya validasi & preview")

bulk_template_booster_parser = booster_ns.parser()
bulk_template_booster_parser.add_argument("id_batch", type=int, required=False, location="args", help="Jika diisi, template berisi daftar booster & kelompok pada batch tsb")
bulk_template_booster_parser.add_argument("format", type=str, required=False, default="xlsx", choices=("xlsx", "csv"), location="args", help="xlsx (default) atau csv")


@booster_ns.route("/bulk/import")
class BoosterBulkImportResource(Resource):

    @role_required("admin")
    @booster_ns.expect(bulk_import_booster_parser)
    def post(self):
        """
        Akses: admin

        Import peserta booster (dan kelompok booster, opsional) via CSV/XLSX.

        - Kolom: nama_booster (wajib), nama_kelompok (opsional), email (wajib)
        - Jika ada satu baris error -> tidak ada data yang disimpan
        - dry_run=true -> hanya validasi & preview
        """

        args = bulk_import_booster_parser.parse_args()
        file = args.get("file")
        id_batch = args.get("id_batch")
        dry_run = args.get("dry_run") or False

        if not file or not file.filename or "." not in file.filename:
            return {"status": "error", "message": "File wajib diupload"}, 400

        if "." + file.filename.lower().rsplit(".", 1)[1] not in BULK_ALLOWED_EXTENSIONS:
            return {"status": "error", "message": "File harus berformat CSV atau XLSX"}, 400

        file.stream.seek(0, 2)
        file_size = file.stream.tell()
        file.stream.seek(0)

        if file_size == 0:
            return {"status": "error", "message": "File tidak boleh kosong"}, 400

        if file_size > BULK_MAX_FILE_SIZE:
            return {"status": "error", "message": f"Ukuran file maksimal {BULK_MAX_FILE_SIZE // (1024 * 1024)} MB"}, 400

        try:
            if not is_valid_batch(id_batch):
                return {"status": "error", "message": "Batch tidak ditemukan"}, 404

            result = import_bulk_booster(file=file.stream, filename=file.filename, id_batch=id_batch, dry_run=dry_run)

            if not result:
                return {"status": "error", "message": "Gagal melakukan import peserta booster"}, 400

            if result["status"] == "FILE_INVALID":
                return {"status": "error", "message": result.get("message")}, 400

            if result["status"] == "INVALID":
                return {
                    "status": "error",
                    "message": "File memiliki data yang tidak valid",
                    "data": {k: result.get(k) for k in ("total_rows", "valid_rows", "invalid_rows", "errors")}
                }, 422

            if result["status"] == "VALID":
                return {
                    "status": "success",
                    "message": "File valid dan siap di-import",
                    "data": {
                        "dry_run": True,
                        **{k: result.get(k) for k in ("total_rows", "will_insert_rows", "skipped_rows", "per_booster", "preview", "skipped")}
                    }
                }, 200

            return {
                "status": "success",
                "message": "Import peserta booster berhasil",
                "data": {
                    "dry_run": False,
                    **{k: result.get(k) for k in (
                        "total_rows", "inserted_rows", "inserted_booster_rows", "inserted_kelompok_rows",
                        "skipped_rows", "per_booster", "skipped"
                    )}
                }
            }, 201

        except SQLAlchemyError as e:
            print(f"[POST /booster/bulk/import] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500

        except Exception as e:
            print(f"[POST /booster/bulk/import] Unexpected Error: {e}")
            return {"status": "error", "message": "Gagal memproses file"}, 500



@booster_ns.route("/bulk/template")
class BoosterBulkTemplateResource(Resource):

    @role_required("admin")
    @booster_ns.expect(bulk_template_booster_parser)
    def get(self):
        """Akses: admin, Download template import peserta booster (xlsx default / csv)"""

        args = bulk_template_booster_parser.parse_args()
        id_batch = args.get("id_batch")

        try:
            if id_batch is not None and not is_valid_batch(id_batch):
                return {"status": "error", "message": "Batch tidak ditemukan"}, 404

            buffer, download_name, mimetype = build_template_booster(id_batch, args.get("format") or "xlsx")

            return send_file(buffer, as_attachment=True, download_name=download_name, mimetype=mimetype)

        except SQLAlchemyError as e:
            print(f"[GET /booster/bulk/template] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500

        except Exception as e:
            print(f"[GET /booster/bulk/template] Unexpected Error: {e}")
            return {"status": "error", "message": "Gagal membuat template"}, 500
