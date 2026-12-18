from flask import request
from flask_jwt_extended import get_jwt, get_jwt_identity, jwt_required
from flask_restx import Namespace, Resource, fields, reqparse
from sqlalchemy.exc import SQLAlchemyError

from .utils.helper import generate_judul, normalize_bool_to_int
from .utils.decorator import role_required, session_required
from .query.q_materi import *
from .query.q_jadwal import is_wali_kelas

materi_ns = Namespace("materi", description="Manajemen Materi Modul")

materi_model = materi_ns.model("Materi", {
    "id_modul": fields.Integer(required=True, description="ID Modul"),
    "tipe_materi": fields.String(required=True, description="Jenis materi: video/document"),
    "judul": fields.String(required=True, description="Judul materi"),
    "url_file": fields.String(required=True, description="URL atau file path"),
    "visibility": fields.String(required=False, description="Status visibility (default: hold)"),
    "is_downloadable": fields.Integer(required=False, description="Status downloadble (default: 0)"),
})

materi_autogenerate_model = materi_ns.model("MateriAuto", {
    "tanggal": fields.Date(required=True, description="Tanggal materi (format: YYYY-MM-DD)"),
    "id_modul": fields.Integer(required=True, description="ID Modul"),
    "id_owner": fields.Integer(required=True, description="ID Mentor yang memiliki materi ini"),
    "nama_modul": fields.String(required=True, description="Nama Modul"),
    "nickname_mentor": fields.String(required=True, description="Nama Panggilan Mentor"),
    "tipe_materi": fields.String(required=True, description="Jenis materi: video/document"),
    "tipe_video": fields.String(required=False, description="Tipe video: full/part/terjeda"),
    "time": fields.String(required=False, description="Jam untuk tipe_video=terjeda (format HH:MM)"),
    "url_file": fields.String(required=True, description="URL atau file path"),
    "visibility": fields.String(required=False, description="Status visibility (default: hold)"),
    "is_downloadable": fields.Integer(required=False, description="Status downloadable (default: 0)"),
})

visibility_model = materi_ns.model("ModulVisibility", {
    "visibility": fields.String(required=True, description="Nilai visibility (open/hold/close)")
})

downloadable_model = materi_ns.model("ModulDownloadable", {
    "is_downloadable": fields.Integer(required=True, description="Status downloadable (1 / 0)")
})

materi_parser = reqparse.RequestParser()
materi_parser.add_argument('page', type=int, default=1, help='Halaman')
materi_parser.add_argument('limit', type=int, default=20, help='Jumlah data per halaman')
materi_parser.add_argument('search', type=str, required=False, help='Search judul materi')

materi_progress_monitoring_parser = reqparse.RequestParser()
materi_progress_monitoring_parser.add_argument( "id_paketkelas", type=int, required=True, help="ID paket kelas wajib diisi")
materi_progress_monitoring_parser.add_argument( "id_user", type=int, required=False, help="Filter berdasarkan ID peserta")
materi_progress_monitoring_parser.add_argument( "id_modul", type=int, required=False, help="Filter berdasarkan ID modul")
materi_progress_monitoring_parser.add_argument( "page", type=int, default=1, required=False, help="Halaman")
materi_progress_monitoring_parser.add_argument( "limit", type=int, default=20, required=False, help="Jumlah peserta per halaman")


@materi_ns.route('')
class MateriListResource(Resource):

    @materi_ns.expect(materi_parser)
    @role_required('admin')
    def get(self):
        """Akses: (admin), List materi + pagination + search"""

        try:
            args = materi_parser.parse_args()

            page = args.get("page")
            limit = args.get("limit")
            search = args.get("search")

            result = get_all_materi(page, limit, search)

            if not result or not result["data"]:
                return {"status": "error", "message": "Tidak ada materi ditemukan"}, 404

            return {
                "status": "success",
                "data": result["data"],
                "meta": {
                    "total": result["total"],
                    "page": result["page"],
                    "limit": result["limit"],
                    "total_page": (result["total"] + limit - 1) // limit
                }
            }, 200

        except Exception as e:
            print(str(e))
            return {"status": "error", "message": "Internal server error"}, 500

    # @session_required
    @role_required('admin')
    @materi_ns.expect(materi_model)
    def post(self):
        """Akses: (admin), Tambah materi baru"""
        payload = request.get_json()
        payload["id_owner"] = get_jwt_identity()

        if not is_valid_modul(payload["id_modul"]):
            return {"status": "error", "message": "Modul tidak ditemukan"}, 400

        try:
            created = insert_materi(payload)
            if not created:
                return {"status": "error", "message": "Gagal menambahkan materi"}, 400
            return {"status": f"Materi '{created['judul']}' berhasil ditambahkan", "data": created}, 201
        except SQLAlchemyError as e:
            return {"status": "error", "message": str(e)}, 500


@materi_ns.route('/autogenerate-title')
class MateriGenerateTitleResource(Resource):
    @role_required('admin')
    @materi_ns.expect(materi_autogenerate_model)
    def post(self):
        """Akses: (admin), Tambah materi baru"""
        payload = request.get_json()

        if not is_valid_modul(payload["id_modul"]):
            return {"status": "error", "message": "Modul tidak ditemukan"}, 400

        try:
            judul = generate_judul(payload)
            data_db = {
                "id_modul": payload["id_modul"],
                "id_owner": payload["id_owner"] if "id_owner" in payload else None,
                "tipe_materi": payload["tipe_materi"],
                "judul": judul,
                "url_file": payload["url_file"],
                "visibility": payload.get("visibility", "hold"),
                "is_downloadable": payload.get("is_downloadable", None),
            }

            created = insert_materi(data_db)

            if not created:
                return {"status": "error", "message": "Gagal menambahkan materi"}, 400
            return {"status": "success", "message": f"Materi '{created['judul']}' berhasil ditambahkan", "data": created}, 201
        except SQLAlchemyError as e:
            return {"status": "error", "message": str(e)}, 500
        

@materi_ns.route('/autogenerate-title/<int:id_materi>')
class MateriGenerateTitleResource(Resource):
    @role_required('admin')
    # @materi_ns.expect(materi_model, validate=False)
    def put(self, id_materi):
        """Akses: (admin), Ubah data materi"""
        data = request.get_json()
        old = get_materi_by_id(id_materi)
        if not old:
            return {"status": "error", "message": "Materi tidak ditemukan"}, 404
        
        updated = {
            "id_modul": data.get("id_modul", old["id_modul"]),
            "id_owner": data.get("id_owner", old["id_owner"]),
            "tipe_materi": data.get("tipe_materi", old["tipe_materi"]),
            "judul": data.get("judul", old["judul"]),
            "url_file": data.get("url_file", old["url_file"]),
            "visibility": data.get("visibility", old["visibility"]),
            "is_downloadable": data.get("is_downloadable", old["is_downloadable"]),
        }

        if not is_valid_modul(updated["id_modul"]):
            return {"status": "error", "message": "Modul tidak valid"}, 400

        try:
            result = update_materi(id_materi, updated)
            if not result:
                return {"status": "error", "message": "Gagal update materi"}, 400
            return {"status": f"Materi '{result['judul']}' berhasil diupdate"}, 200
        except SQLAlchemyError as e:
            return {"status": "error", "message": str(e)}, 500
        

@materi_ns.route('/<int:id_materi>')
class MateriDetailResource(Resource):
    # @session_required
    @role_required('admin')
    def get(self, id_materi):
        """Akses: (admin), Ambil detail materi"""
        try:
            materi = get_materi_by_id(id_materi)
            if not materi:
                return {"status": "error", "message": "Materi tidak ditemukan"}, 404
            return {"data": materi}, 200
        except SQLAlchemyError as e:
            return {"status": "error", "message": str(e)}, 500

    # @session_required
    @role_required('admin')
    @materi_ns.expect(materi_model, validate=False)
    def put(self, id_materi):
        """Akses: (admin), Ubah data materi"""
        data = request.get_json()
        old = get_materi_by_id(id_materi)
        if not old:
            return {"status": "error", "message": "Materi tidak ditemukan"}, 404

        updated = {
            "id_modul": data.get("id_modul", old["id_modul"]),
            "tipe_materi": data.get("tipe_materi", old["tipe_materi"]),
            "judul": data.get("judul", old["judul"]),
            "url_file": data.get("url_file", old["url_file"]),
            "visibility": data.get("visibility", old["visibility"]),
            "is_downloadable": data.get("is_downloadable", old["is_downloadable"]),
        }

        if not is_valid_modul(updated["id_modul"]):
            return {"status": "error", "message": "Modul tidak valid"}, 400

        try:
            result = update_materi(id_materi, updated)
            if not result:
                return {"status": "error", "message": "Gagal update materi"}, 400
            return {"status": f"Materi '{result['judul']}' berhasil diupdate"}, 200
        except SQLAlchemyError as e:
            return {"status": "error", "message": str(e)}, 500

    # @session_required
    @role_required('admin')
    def delete(self, id_materi):
        """Akses: (admin), Nonaktifkan materi"""
        try:
            deleted = delete_materi(id_materi)
            if not deleted:
                return {"status": "error", "message": "Materi tidak ditemukan"}, 404
            return {"status": f"Materi '{deleted['judul']}' berhasil dihapus"}, 200
        except SQLAlchemyError as e:
            return {"status": "error", "message": str(e)}, 500

"""#== Endpoints lanjutan ==#"""
# @materi_ns.route('/peserta')
# class MateriWebPesertaResource(Resource):
#     @session_required
#     @jwt_required()
#     @role_required('peserta')
#     def get(self):
#         """Akses: (peserta) Melihat materi yang tersedia untuk peserta"""
#         id_user = get_jwt_identity()
#         try:
#             result = get_materi_by_peserta(id_user)
#             if not result:
#                 return {"status": "error", "data": [], "message": "Tidak ada materi yang tersedia"}, 200
#             return {"status": "success", "data": result}, 200
#         except SQLAlchemyError as e:
#             return {"status": "error", "message": str(e)}, 500
        
@materi_ns.route('/web/peserta')
class MateriWebPesertaResource(Resource):
    @session_required
    @jwt_required()
    @role_required('peserta')
    def get(self):
        """Akses: (peserta) endpoint web Melihat materi yang tersedia untuk peserta"""
        id_user = get_jwt_identity()
        try:
            result = get_materi_by_peserta_web(id_user)
            if not result:
                return {"status": "error", "data": [], "message": "Tidak ada materi yang tersedia"}, 200
            return {"status": "success", "data": result}, 200
        except SQLAlchemyError as e:
            return {"status": "error", "message": str(e)}, 500
        
        
@materi_ns.route('/mobile/peserta')
class MateriMobilePesertaResource(Resource):
    @session_required
    @jwt_required()
    @role_required('peserta')
    def get(self):
        """Akses: (peserta) endpoint mobile Melihat materi yang tersedia untuk peserta"""
        id_user = get_jwt_identity()
        try:
            result = get_materi_by_peserta_mobile(id_user)
            if not result:
                return {"status": "error", "data": [], "message": "Tidak ada materi yang tersedia"}, 200
            return {"status": "success", "data": result}, 200
        except SQLAlchemyError as e:
            return {"status": "error", "message": str(e)}, 500
        
@materi_ns.route('/mentor')
class MateriMentorResource(Resource):
    # @session_required
    @jwt_required()
    @role_required('mentor')
    def get(self):
        """Akses: (mentor) Melihat materi yang tersedia untuk mentor"""
        id_user = get_jwt_identity()
        try:
            result = get_materi_by_mentor(id_user)
            if not result:
                return {"status": "error", "data": [], "message": "Tidak ada materi yang tersedia"}, 200
            return {"status": "success", "total": len(result), "data": result}, 200
        except SQLAlchemyError as e:
            return {"status": "error", "message": str(e)}, 500
        
    @role_required('mentor')
    def post(self):
        """Akses: (mentor), Tambah materi ke modul yang diampu"""
        payload = request.get_json()
        id_user = get_jwt_identity()
        payload["id_owner"] = id_user

        # 🔎 Validasi: apakah modul ini milik kelas yang diampu mentor?
        if not is_mentor_of_modul(id_user, payload["id_modul"]):
            return {"status": "error", "message": "Akses ditolak. Modul bukan milik kelas yang Anda ampu."}, 403

        # Normalisasi downloadable
        payload["is_downloadable"] = normalize_bool_to_int(payload.get("is_downloadable"))

        try:
            created = insert_materi(payload)
            if not created:
                return {"status": "error", "message": "Gagal menambahkan materi"}, 400
            return {"status": f"Materi '{created['judul']}' berhasil ditambahkan", "data": created}, 201
        except SQLAlchemyError as e:
            return {"status": "error", "message": str(e)}, 500
        

@materi_ns.route('/mentor/<int:id_paketdata>')
class MateriMentorInKelasResource(Resource):
    @jwt_required()
    @role_required('mentor')
    @materi_ns.param('id_modul', 'Filter berdasarkan ID Modul (opsional)')
    def get(self, id_paketdata):
        """Akses: (mentor) Melihat materi berdasarkan kelas dan modul"""
        id_user = get_jwt_identity()
        id_modul = request.args.get("id_modul", type=int)

        try:
            result = get_materi_by_mentor_and_kelas(
                id_user=id_user,
                id_paketkelas=id_paketdata,
                id_modul=id_modul
            )

            if not result:
                return {
                    "status": "error",
                    "data": [],
                    "message": "Tidak ada materi yang tersedia"
                }, 200

            return {
                "status": "success",
                "total": len(result),
                "data": result
            }, 200

        except SQLAlchemyError as e:
            return {"status": "error", "message": str(e)}, 500
        
        
@materi_ns.route('/<int:id_materi>/visibility')
class MateriVisibilityResource(Resource):
    @role_required(['admin', 'mentor'])
    @materi_ns.expect(visibility_model)
    def put(self, id_materi):
        """Akses: (admin/mentor), Ubah visibility materi"""
        data = request.get_json()
        visibility = data.get("visibility")

        # Validasi nilai visibility
        if visibility not in ['open', 'hold', 'close']:
            return {"status": "error", "message": "Visibility tidak valid"}, 400

        # Cek apakah materi tersedia
        existing = get_materi_by_id(id_materi)
        if not existing:
            return {"status": "error", "message": "Materi tidak ditemukan"}, 404

        try:
            result = update_materi_visibility(id_materi, visibility)
            if not result:
                return {"status": "error", "message": "Gagal update visibility"}, 400
            return {
                "status": f"Visibility materi '{result['judul']}' berhasil diubah menjadi {visibility}"
            }, 200
        except SQLAlchemyError as e:
            return {"status": "error", "message": str(e)}, 500


@materi_ns.route('/<int:id_materi>/downloadable')
class MateriDownloadableResource(Resource):
    @jwt_required()
    @role_required(['admin', 'mentor'])
    @materi_ns.expect(downloadable_model)
    def put(self, id_materi):
        """Akses: (admin/mentor), Ubah status materi bisa didownload atau tidak"""

        data = request.get_json()
        is_downloadable = data.get("is_downloadable")

        # Validasi
        if is_downloadable not in [0, 1, "0", "1", True, False]:
            return {"status": "error", "message": "Nilai is_downloadable harus 0 atau 1"}, 400

        # Normalisasi
        is_downloadable = int(is_downloadable)

        # Cek apakah materi tersedia
        existing = get_materi_by_id(id_materi)
        if not existing:
            return {"status": "error", "message": "Materi tidak ditemukan"}, 404

        try:
            result = update_materi_downloadable(id_materi, is_downloadable)
            if not result:
                return {"status": "error", "message": "Gagal update status downloadable"}, 400

            status_text = "bisa di-download" if is_downloadable == 1 else "tidak bisa di-download"

            return {
                "status": "success",
                "message": f"Status downloadable untuk materi '{result['judul']}' berhasil diubah menjadi {status_text}"
            }, 200

        except SQLAlchemyError as e:
            return {"status": "error", "message": str(e)}, 500



@materi_ns.route("/progress/monitoring")
class MateriProgressMonitoringResource(Resource):

    @materi_ns.expect(materi_progress_monitoring_parser)
    @role_required(['admin', 'mentor'])
    def get(self):
        """Akses: admin, mentor (wali kelas). Monitoring progress materi peserta berdasarkan paket kelas."""
        try:
            args = materi_progress_monitoring_parser.parse_args()
            id_paketkelas = args.get("id_paketkelas")
            id_user = args.get("id_user")
            id_modul = args.get("id_modul")
            page = args.get("page")
            limit = args.get("limit")

            if page < 1:
                return {"status": "error", "message": "Page harus lebih besar dari 0"}, 400
            if limit < 1:
                return {"status": "error", "message": "Limit harus lebih besar dari 0"}, 400
            if limit > 100:
                limit = 100

            if id_paketkelas <= 0:
                return {"status": "error", "message": "ID paket kelas tidak valid"}, 400
            if id_user is not None and id_user <= 0:
                return {"status": "error", "message": "ID user tidak valid"}, 400
            if id_modul is not None and id_modul <= 0:
                return {"status": "error", "message": "ID modul tidak valid"}, 400

            if get_jwt().get("role") == "mentor" and not is_wali_kelas(get_jwt_identity(), id_paketkelas):
                return {"status": "error", "message": "Anda bukan wali kelas tersebut"}, 403

            result = get_materi_progress_monitoring(
                id_paketkelas=id_paketkelas,
                id_user=id_user,
                id_modul=id_modul,
                page=page,
                limit=limit
            )

            if result is None:
                return {"status": "error", "message": "Gagal mengambil monitoring progress materi"}, 500

            total = result["total"]
            total_page = (total + limit - 1) // limit if total > 0 else 0

            return {
                "status": "success",
                "data": result["data"],
                "meta": {
                    "total": total,
                    "page": result["page"],
                    "limit": result["limit"],
                    "total_page": total_page
                }
            }, 200

        except SQLAlchemyError as e:
            print(f"[MateriProgressMonitoringResource] Database error: {e}")
            return {"status": "error", "message": "Database error"}, 500

        except Exception as e:
            print(f"[MateriProgressMonitoringResource] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500


@materi_ns.route("/progress/monitoring/<int:id_user>")
class MateriProgressPesertaResource(Resource):

    @materi_ns.doc(params={"id_paketkelas": "ID paket kelas (wajib)"})
    @role_required(['admin', 'mentor'])
    def get(self, id_user):
        """Akses: admin, mentor (wali kelas). Materi yang sudah & belum dibuka satu peserta, per modul."""
        id_paketkelas = request.args.get("id_paketkelas", type=int)

        if not id_paketkelas or id_paketkelas <= 0:
            return {"status": "error", "message": "ID paket kelas tidak valid"}, 400

        if get_jwt().get("role") == "mentor" and not is_wali_kelas(get_jwt_identity(), id_paketkelas):
            return {"status": "error", "message": "Anda bukan wali kelas tersebut"}, 403

        try:
            result = get_materi_progress_peserta(id_paketkelas, id_user)
        except SQLAlchemyError:
            return {"status": "error", "message": "Gagal mengambil progress materi peserta"}, 500

        if result is None:
            return {"status": "error", "message": "Peserta tidak terdaftar pada paket kelas ini"}, 404

        return {"status": "success", "data": result}, 200
