from datetime import datetime, timedelta
from math import atan2, ceil, cos, degrees, isfinite, radians, sin
import os

import requests
from flask import request, send_file
from werkzeug.datastructures import FileStorage
from flask_jwt_extended import get_jwt_identity, get_jwt
from flask_restx import Namespace, Resource, fields
from sqlalchemy.exc import SQLAlchemyError

from .utils.watermark import add_watermark
from .utils.helper import calculate_distance_meter
from .utils.decorator import role_required
from .query.q_absensi import *
from .query.q_jadwal import is_wali_kelas
from .export.e_rekap_kelas import build_rekap_kelas_pdf
from .utils.config import CDN_API_KEY, CDN_UPLOAD_URL


absensi_ns = Namespace("absensi", description="Manajemen Absensi")


# Radius dasar dari titik check-in mentor (meter); ditambah akurasi kedua titik
ABSENSI_RADIUS_METER = float(os.getenv("ABSENSI_RADIUS_METER", 100))

# Accuracy (meter) bila perangkat tidak mengirimkannya
ABSENSI_MENTOR_ACCURACY = 100.0

# Akurasi di dalam ruangan sering terlalu optimis (±7 m padahal meleset puluhan meter)
ABSENSI_MIN_ACCURACY = 20.0

# Batas radius (meter), sekaligus batas akurasi GPS yang diterima (di atasnya = lokasi IP/Wi-Fi kasar)
ABSENSI_MENTOR_MAX_RADIUS = 300.0

ABSENSI_MENTOR_MIN_DURASI = timedelta(hours=2)

# Check-in kolektif tersimpan beberapa detik berselang; jangan gagalkan jadwal terakhirnya
ABSENSI_MENTOR_DURASI_GRACE = timedelta(minutes=1)


def validate_mentor_location(latitude, longitude, accuracy):
    if (
        not all(isfinite(value) for value in (latitude, longitude, accuracy))
        or not -90 <= latitude <= 90
        or not -180 <= longitude <= 180
        or accuracy < 0
    ):
        return {"status": "error", "message": "Koordinat lokasi tidak valid"}, 400

    if accuracy > ABSENSI_MENTOR_MAX_RADIUS:
        return {
            "status": "error",
            "message": (
                "Akurasi GPS terlalu rendah. Pindah ke area terbuka, "
                "aktifkan lokasi presisi, lalu ambil lokasi ulang."
            )
        }, 400

    return None


def compass_direction(from_lat, from_lon, to_lat, to_lon):
    directions = (
        "utara", "timur laut", "timur", "tenggara",
        "selatan", "barat daya", "barat", "barat laut",
    )
    from_lat_rad, to_lat_rad = radians(from_lat), radians(to_lat)
    delta_lon = radians(to_lon - from_lon)

    bearing = degrees(atan2(
        sin(delta_lon) * cos(to_lat_rad),
        cos(from_lat_rad) * sin(to_lat_rad)
        - sin(from_lat_rad) * cos(to_lat_rad) * cos(delta_lon)
    ))

    return directions[round(((bearing + 360) % 360) / 45) % 8]


# Pesan sengaja hanya memuat sisa jarak dan arah agar batas radius tidak terbaca.
def outside_checkout_radius_message(latitude, longitude, check_in_latitude, check_in_longitude, distance, radius):
    direction = compass_direction(latitude, longitude, check_in_latitude, check_in_longitude)

    return (
        "Anda berada di luar area check-in. "
        f"Bergeser sekitar {ceil(distance - radius)} meter ke arah {direction} lalu coba lagi."
    )


# Lolos bila lingkaran ketidakpastian kedua titik masih bisa bersinggungan dengan radius dasar.
def get_allowed_radius(*accuracies):
    margin = sum(
        max(ABSENSI_MENTOR_ACCURACY if acc is None else float(acc), ABSENSI_MIN_ACCURACY)
        for acc in accuracies
    )

    return min(ABSENSI_MENTOR_MAX_RADIUS, ABSENSI_RADIUS_METER + margin)


def get_earliest_checkout(absensi):
    earliest = datetime.fromisoformat(absensi["check_in_at"]) + ABSENSI_MENTOR_MIN_DURASI

    if absensi.get("tanggal_efektif") and absensi.get("waktu_selesai_efektif"):
        schedule_end = datetime.fromisoformat(
            f"{absensi['tanggal_efektif']}T{absensi['waktu_selesai_efektif']}"
        )
        earliest = min(earliest, schedule_end)

    return earliest - ABSENSI_MENTOR_DURASI_GRACE


# ============================================================================ #
#                                #ANCHOR - MODEL                               #
# ============================================================================ #

absensi_peserta_update_model = absensi_ns.model(
    "AbsensiPesertaUpdate",
    {
        "status_kehadiran": fields.String(
            required=True,
            description="Status kehadiran peserta",
            enum=["HADIR", "IZIN", "SAKIT", "ALPHA"])
    }
)


admin_checkout_mentor_model = absensi_ns.model(
    "AdminCheckoutMentor",
    {
        "waktu_check_out": fields.String(
            required=True,
            description="Jam check-out format HH:MM (tanggal mengikuti tanggal check-in)",
            example="22:00"
        )
    }
)


mentor_absensi_peserta_model = absensi_ns.model(
    "MentorAbsensiPeserta",
    {
        "id_jadwal": fields.Integer( required=True, description="ID jadwal"),
        "id_peserta": fields.Integer( required=True, description="ID peserta"),
        "status_kehadiran": fields.String(
            required=True,
            description="Status kehadiran peserta",
            enum=["HADIR", "IZIN", "SAKIT", "ALPHA"]
        )
    }
)


mentor_absensi_peserta_update_model = absensi_ns.model(
    "MentorAbsensiPesertaUpdate",
    {
        "status_kehadiran": fields.String(
            required=True,
            description="Status kehadiran peserta",
            enum=["HADIR", "IZIN", "SAKIT", "ALPHA"]
        )
    }
)



# ============================================================================ #
#                                #ANCHOR - PARSER                              #
# ============================================================================ #

mentor_checkin_parser = absensi_ns.parser()
mentor_checkin_parser.add_argument("id_jadwal", type=int, required=True, location="form", help="ID jadwal yang akan dilakukan check-in")
mentor_checkin_parser.add_argument("latitude", type=float, required=False, location="form", help="Latitude lokasi mentor")
mentor_checkin_parser.add_argument("longitude", type=float, required=False, location="form", help="Longitude lokasi mentor")
mentor_checkin_parser.add_argument("accuracy", type=float, required=False, location="form", help="Akurasi GPS dalam meter")
mentor_checkin_parser.add_argument("evidence_url", type=FileStorage, location="files", required=False, help="Foto evidence check-in")

mentor_checkout_parser = absensi_ns.parser()
mentor_checkout_parser.add_argument("id_jadwal", type=int, required=True, location="form", help="ID jadwal yang akan dilakukan check-out")
mentor_checkout_parser.add_argument("latitude", type=float, required=False, location="form", help="Latitude lokasi mentor")
mentor_checkout_parser.add_argument("longitude", type=float, required=False, location="form", help="Longitude lokasi mentor")
mentor_checkout_parser.add_argument("accuracy", type=float, required=False, location="form", help="Akurasi GPS dalam meter")
mentor_checkout_parser.add_argument("evidence", type=FileStorage, location="files", required=False, help="Foto evidence check-out")

kelas_peserta_parser = absensi_ns.parser()
kelas_peserta_parser.add_argument("id_paketkelas", type=int, required=True, location="args", help="ID paket kelas")

peserta_checkin_parser = absensi_ns.parser()
peserta_checkin_parser.add_argument("id_jadwal", type=int, required=True, location="form", help="ID jadwal yang akan dilakukan check-in")
peserta_checkin_parser.add_argument("latitude", type=float, required=False, location="form", help="Latitude lokasi peserta")
peserta_checkin_parser.add_argument("longitude", type=float, required=False, location="form", help="Longitude lokasi peserta")
peserta_checkin_parser.add_argument("accuracy", type=float, required=False, location="form", help="Akurasi GPS dalam meter")



# ============================================================================ #
#                            #ANCHOR - ABSENSI MENTOR                          #
# ============================================================================ #

@absensi_ns.route("/mentor")
class AbsensiMentorListResource(Resource):

    @role_required("admin")
    def get(self):
        """Akses: admin, Mengambil seluruh absensi mentor"""

        try:
            result = get_all_absensi_mentor()

            return {
                "status": "success",
                "data": result,
                "meta": {"total": len(result)}
            }, 200

        except SQLAlchemyError as e:
            print(f"[GET /absensi/mentor] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500


@absensi_ns.route("/mentor/<int:id_absensi>")
class AbsensiMentorResource(Resource):

    @role_required("admin")
    def get(self, id_absensi):
        """Akses: admin, Mengambil detail absensi mentor"""

        try:
            result = get_absensi_mentor_by_id(id_absensi)

            if not result:
                return {
                    "status": "error",
                    "message": "Absensi mentor tidak ditemukan"
                }, 404

            return {"status": "success", "data": result}, 200

        except SQLAlchemyError as e:
            print(f"[GET /absensi/mentor/{id_absensi}] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500


@absensi_ns.route("/mentor/<int:id_jadwal>/status")
class AbsensiMentorStatusByJadwalResource(Resource):

    @role_required("mentor")
    def get(self, id_jadwal):
        """Akses: mentor, Mengambil status absensi mentor berdasarkan jadwal"""

        id_mentor = get_jwt_identity()

        try:
            result = get_status_absensi_mentor_by_jadwal(
                id_jadwal,
                id_mentor
            )

            if not result:
                return {
                    "status": "error",
                    "message": (
                        "Jadwal tidak ditemukan atau "
                        "bukan jadwal mentor"
                    )
                }, 404

            return {
                "status": "success",
                "data": result
            }, 200

        except SQLAlchemyError as e:
            print(
                f"[GET /absensi/mentor/{id_jadwal}/status] "
                f"Error: {e}"
            )

            return {
                "status": "error",
                "message": "Internal server error"
            }, 500


@absensi_ns.route("/mentor/check-in")
class AbsensiMentorCheckInResource(Resource):

    @role_required("mentor")
    @absensi_ns.expect(mentor_checkin_parser)
    def post(self):
        """Akses: mentor, Melakukan check-in"""

        id_mentor = get_jwt_identity()
        data = mentor_checkin_parser.parse_args()
        id_jadwal = data.get("id_jadwal")
        
        user = get_user_nickname(id_mentor)

        if not user:
            return {
                "status": "error",
                "message": "Data mentor tidak ditemukan"
            }, 404

        nickname = user["nickname"] or user["nama"]

        if not id_jadwal:
            return {"status": "error", "message": "id_jadwal wajib diisi"}, 400

        try:
            jadwal = get_jadwal_absensi_mentor(id_jadwal, id_mentor)

            if not jadwal:
                return {
                    "status": "error",
                    "message": "Jadwal tidak ditemukan atau bukan jadwal mentor"
                }, 404

            if jadwal["sudah_check_in"]:
                return {"status": "error", "message": "Mentor sudah melakukan check-in"}, 400

            latitude = data.get("latitude")
            longitude = data.get("longitude")
            accuracy = data.get("accuracy")
            image_file = data.get("evidence_url")

            if jadwal["type_pertemuan"] == "OFFLINE":
                if latitude is None or longitude is None:
                    return {
                        "status": "error",
                        "message": (
                            "Latitude dan longitude wajib "
                            "untuk pertemuan offline"
                        )
                    }, 400

                if accuracy is None:
                    accuracy = ABSENSI_MENTOR_ACCURACY

                location_error = validate_mentor_location(latitude, longitude, accuracy)

                if location_error:
                    return location_error

                if not image_file:
                    return {
                        "status": "error",
                        "message": (
                            "Evidence check-in wajib "
                            "untuk pertemuan offline"
                        )
                    }, 400

            evidence_url = None

            if image_file:
                try:
                    now = get_wib()

                    watermarked_file, filename, mimetype = add_watermark(
                        image_file=image_file,
                        watermark_text=f"CHECK-IN ({nickname.upper()})",
                        date_text=now.strftime("%d %B %Y"),
                        time_text=now.strftime("%H:%M:%S WIB"),
                        latitude=latitude,
                        longitude=longitude,
                    )

                except ValueError as e:
                    return {
                        "status": "error",
                        "message": (
                            f"Gagal memproses evidence: {str(e)}"
                        )
                    }, 400

                try:
                    cdn_response = requests.post(
                        f"{CDN_UPLOAD_URL}/absensi",
                        headers={
                            "X-API-KEY": CDN_API_KEY,
                        },
                        files={
                            "file": (
                                filename,
                                watermarked_file,
                                mimetype,
                            )
                        },
                    )

                except requests.RequestException as e:
                    print(
                        "[POST /absensi/mentor/check-in] "
                        f"CDN Error: {e}"
                    )

                    return {
                        "status": "error",
                        "message": "Gagal menghubungi CDN"
                    }, 500

                if not cdn_response.ok:
                    return {
                        "status": "error",
                        "message": (
                            "Gagal mengupload evidence ke CDN"
                        ),
                        "detail": cdn_response.text,
                    }, 400

                try:
                    cdn_data = cdn_response.json()

                except ValueError:
                    return {
                        "status": "error",
                        "message": (
                            "Response CDN tidak valid"
                        ),
                    }, 400

                evidence_url = cdn_data.get("url")

                if not evidence_url:
                    return {
                        "status": "error",
                        "message": (
                            "CDN tidak mengembalikan URL gambar"
                        ),
                    }, 400

            result = insert_absensi_mentor_checkin({
                "id_jadwal": id_jadwal,
                "id_mentor": id_mentor,
                "latitude": latitude,
                "longitude": longitude,
                "accuracy": accuracy,
                "evidence_url": evidence_url,
            })

            if not result:
                return {"status": "error", "message": "Gagal melakukan check-in"}, 400

            return {
                "status": "success",
                "message": "Check-in berhasil",
                "data": result
            }, 201

        except SQLAlchemyError as e:
            print(f"[POST /absensi/mentor/check-in] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500

        except requests.RequestException as e:
            print(f"[POST /absensi/mentor/check-in] CDN Error: {e}")
            return {"status": "error", "message": "Gagal menghubungi CDN"}, 500


@absensi_ns.route("/mentor/check-out")
class AbsensiMentorCheckOutResource(Resource):

    @role_required("mentor")
    @absensi_ns.expect(mentor_checkout_parser)
    def post(self):
        """Akses: mentor, Melakukan check-out"""

        id_mentor = get_jwt_identity()
        data = mentor_checkout_parser.parse_args()
        id_jadwal = data.get("id_jadwal")

        user = get_user_nickname(id_mentor)

        if not user:
            return {
                "status": "error",
                "message": "Data mentor tidak ditemukan"
            }, 404

        nickname = user["nickname"] or user["nama"]
        
        if not id_jadwal:
            return {"status": "error", "message": "id_jadwal wajib diisi"}, 400

        try:
            absensi = get_absensi_mentor_for_checkout(id_jadwal, id_mentor)

            if not absensi:
                return {"status": "error", "message": "Data absensi tidak ditemukan"}, 404

            if not absensi["check_in_at"]:
                return {"status": "error", "message": "Mentor belum melakukan check-in"}, 400

            if absensi["check_out_at"]:
                return {"status": "error", "message": "Mentor sudah melakukan check-out"}, 400

            earliest_checkout = get_earliest_checkout(absensi)

            if get_wib().replace(tzinfo=None) < earliest_checkout:
                return {
                    "status": "error",
                    "message": f"Check-out baru dapat dilakukan pukul {earliest_checkout.strftime('%H:%M')} WIB"
                }, 400

            latitude = data.get("latitude")
            longitude = data.get("longitude")
            accuracy = data.get("accuracy")
            image_file = data.get("evidence")

            if absensi["type_pertemuan"] == "OFFLINE":
                if latitude is None or longitude is None:
                    return {
                        "status": "error",
                        "message": "Latitude dan longitude wajib untuk pertemuan offline"
                    }, 400

                if accuracy is None:
                    accuracy = ABSENSI_MENTOR_ACCURACY

                location_error = validate_mentor_location(latitude, longitude, accuracy)

                if location_error:
                    return location_error

                if not image_file:
                    return {
                        "status": "error",
                        "message": "Evidence check-out wajib untuk pertemuan offline"
                    }, 400

                check_in_latitude = absensi["check_in_latitude"]
                check_in_longitude = absensi["check_in_longitude"]
                check_in_accuracy = absensi["check_in_accuracy"]

                if check_in_latitude is not None and check_in_longitude is not None:
                    distance = calculate_distance_meter(
                        check_in_latitude,
                        check_in_longitude,
                        latitude,
                        longitude
                    )
                    radius = get_allowed_radius(check_in_accuracy, accuracy)

                    if distance > radius:
                        print(
                            "[POST /absensi/mentor/check-out] Di luar radius: "
                            f"id_jadwal={id_jadwal} id_mentor={id_mentor} "
                            f"distance={distance:.2f} radius={radius} "
                            f"check_in_accuracy={check_in_accuracy} accuracy={accuracy}"
                        )

                        return {
                            "status": "error",
                            "message": outside_checkout_radius_message(
                                latitude,
                                longitude,
                                check_in_latitude,
                                check_in_longitude,
                                distance,
                                radius
                            )
                        }, 400

            evidence_url = None

            if image_file:
                try:
                    now = get_wib()

                    watermarked_file, filename, mimetype = add_watermark(
                        image_file=image_file,
                        watermark_text=f"CHECK-OUT ({nickname.upper()})",
                        date_text=now.strftime("%d %B %Y"),
                        time_text=now.strftime("%H:%M:%S WIB"),
                        latitude=latitude,
                        longitude=longitude,
                    )

                except ValueError as e:
                    return {
                        "status": "error",
                        "message": (
                            f"Gagal memproses evidence: {str(e)}"
                        )
                    }, 400

                try:
                    cdn_response = requests.post(
                        f"{CDN_UPLOAD_URL}/absensi",
                        headers={
                            "X-API-KEY": CDN_API_KEY,
                        },
                        files={
                            "file": (
                                filename,
                                watermarked_file,
                                mimetype,
                            )
                        },
                    )

                except requests.RequestException as e:
                    print(
                        "[POST /absensi/mentor/check-in] "
                        f"CDN Error: {e}"
                    )

                    return {
                        "status": "error",
                        "message": "Gagal menghubungi CDN"
                    }, 500

                if not cdn_response.ok:
                    return {
                        "status": "error",
                        "message": (
                            "Gagal mengupload evidence ke CDN"
                        ),
                        "detail": cdn_response.text,
                    }, 400

                try:
                    cdn_data = cdn_response.json()

                except ValueError:
                    return {
                        "status": "error",
                        "message": (
                            "Response CDN tidak valid"
                        ),
                    }, 400

                evidence_url = cdn_data.get("url")

                if not evidence_url:
                    return {
                        "status": "error",
                        "message": (
                            "CDN tidak mengembalikan URL gambar"
                        ),
                    }, 400

            result = update_absensi_mentor_checkout({
                "id_absensi_mentor": absensi["id_absensi_mentor"],
                "latitude": latitude,
                "longitude": longitude,
                "accuracy": accuracy,
                "evidence_url": evidence_url
            })

            if not result:
                return {"status": "error", "message": "Gagal melakukan check-out"}, 400

            return {
                "status": "success",
                "message": "Check-out berhasil",
                "data": result
            }, 200

        except SQLAlchemyError as e:
            print(f"[POST /absensi/mentor/check-out] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500

        except requests.RequestException as e:
            print(f"[POST /absensi/mentor/check-out] CDN Error: {e}")
            return {"status": "error", "message": "Gagal menghubungi CDN"}, 500


@absensi_ns.route("/mentor/<int:id_absensi>/check-out")
class AbsensiMentorAdminCheckOutResource(Resource):

    @role_required("admin")
    @absensi_ns.expect(admin_checkout_mentor_model)
    def patch(self, id_absensi):
        """
        Akses: admin

        Check-out absensi mentor secara manual (mentor lupa check-out).

        - Tanggal check-out mengikuti tanggal check-in
        - Jam check-out harus setelah jam check-in dan tidak boleh melebihi waktu sekarang
        - Hanya untuk absensi yang sudah check-in dan belum check-out
        """

        data = request.get_json()

        if not data:
            return {"status": "error", "message": "Request body tidak boleh kosong"}, 400

        waktu_check_out = str(data.get("waktu_check_out") or "").strip()

        if not waktu_check_out:
            return {"status": "error", "message": "waktu_check_out wajib diisi"}, 400

        jam_check_out = None

        for fmt in ("%H:%M", "%H:%M:%S"):
            try:
                jam_check_out = datetime.strptime(waktu_check_out, fmt).time()
                break
            except ValueError:
                continue

        if jam_check_out is None:
            return {
                "status": "error",
                "message": "Format waktu_check_out harus HH:MM, contoh 22:00"
            }, 400

        try:
            absensi = get_absensi_mentor_for_admin_checkout(id_absensi)

            if not absensi:
                return {"status": "error", "message": "Absensi mentor tidak ditemukan"}, 404

            if not absensi["check_in_at"]:
                return {"status": "error", "message": "Mentor belum melakukan check-in"}, 400

            if absensi["check_out_at"]:
                return {
                    "status": "error",
                    "message": "Mentor sudah melakukan check-out",
                    "data": {
                        "check_out_at": absensi["check_out_at"].strftime("%Y-%m-%d %H:%M:%S")
                    }
                }, 409

            check_in_at = absensi["check_in_at"]
            check_out_at = datetime.combine(check_in_at.date(), jam_check_out)

            if check_out_at <= check_in_at:
                return {
                    "status": "error",
                    "message": "Waktu check-out harus setelah waktu check-in",
                    "data": {
                        "check_in_at": check_in_at.strftime("%Y-%m-%d %H:%M:%S")
                    }
                }, 400

            if check_out_at > get_wib().replace(tzinfo=None):
                return {
                    "status": "error",
                    "message": "Waktu check-out tidak boleh melebihi waktu sekarang"
                }, 400

            result = update_absensi_mentor_checkout_by_admin(id_absensi, check_out_at)

            if not result:
                return {
                    "status": "error",
                    "message": "Gagal melakukan check-out, data absensi mungkin sudah berubah"
                }, 409

            return {
                "status": "success",
                "message": "Check-out mentor berhasil dilakukan oleh admin",
                "data": {
                    **result,
                    "durasi_menit": int((check_out_at - check_in_at).total_seconds() // 60)
                }
            }, 200

        except SQLAlchemyError as e:
            print(f"[PATCH /absensi/mentor/{id_absensi}/check-out] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500


# ============================================================================ #
#                           #ANCHOR - ABSENSI PESERTA                          #
# ============================================================================ #

@absensi_ns.route("/peserta")
class AbsensiPesertaListResource(Resource):

    # @role_required(["admin", "mentor"])
    # def get(self):
    #     """Akses: admin/mentor, Mengambil absensi peserta"""

    #     id_user = get_jwt_identity()

    #     try:
    #         role = get_jwt()["role"]

    #         if role == "admin":
    #             result = get_all_absensi_peserta()
    #         else:
    #             result = get_all_absensi_peserta_by_mentor(id_user)

    #         return {
    #             "status": "success",
    #             "data": result,
    #             "meta": {
    #                 "total": len(result)
    #             }
    #         }, 200

    #     except SQLAlchemyError as e:
    #         print(f"[GET /absensi/peserta] Error: {e}")
    #         return {
    #             "status": "error",
    #             "message": "Internal server error"
    #         }, 500


    @role_required("mentor")
    @absensi_ns.expect(mentor_absensi_peserta_model)
    def post(self):
        """Akses: mentor, Menambahkan absensi peserta secara manual"""

        id_mentor = get_jwt_identity()
        data = request.get_json()

        if not data:
            return {"status": "error", "message": "Request body tidak boleh kosong"}, 400

        required_fields = ["id_jadwal", "id_peserta", "status_kehadiran"]
        missing_fields = [field for field in required_fields if data.get(field) is None]

        if missing_fields:
            return {
                "status": "error",
                "message": f"Field wajib diisi: {', '.join(missing_fields)}"
            }, 400

        status_kehadiran = data["status_kehadiran"].upper()
        allowed_status = ["HADIR", "IZIN", "SAKIT", "ALPHA"]

        if status_kehadiran not in allowed_status:
            return {
                "status": "error",
                "message": "status_kehadiran harus HADIR, IZIN, SAKIT, atau ALPHA"
            }, 400

        try:
            jadwal = get_jadwal_for_manual_attendance(data["id_jadwal"], id_mentor)

            if not jadwal:
                return {
                    "status": "error",
                    "message": "Jadwal tidak ditemukan atau bukan jadwal mentor"
                }, 404

            # Selain jadwal kelas (kelompok / booster) -> cek roster jadwal
            if jadwal.get("id_paketkelas") is None:
                peserta = get_peserta_roster_jadwal(
                    data["id_jadwal"],
                    data["id_peserta"]
                )
                not_found_message = (
                    "Peserta tidak terdaftar pada kelompok tersebut"
                    if jadwal.get("id_kelompok") is not None
                    else "Peserta tidak terdaftar pada jadwal tersebut"
                )
            else:
                peserta = get_peserta_for_manual_attendance(
                    data["id_peserta"],
                    jadwal["id_paketkelas"]
                )
                not_found_message = "Peserta tidak terdaftar pada kelas tersebut"

            if not peserta:
                return {
                    "status": "error",
                    "message": not_found_message
                }, 404

            existing = get_absensi_peserta_by_jadwal_peserta(
                data["id_jadwal"],
                data["id_peserta"]
            )

            if existing:
                return {
                    "status": "error",
                    "message": "Peserta sudah memiliki data absensi pada jadwal tersebut"
                }, 409

            result = insert_absensi_peserta_manual({
                "id_jadwal": data["id_jadwal"],
                "id_peserta": data["id_peserta"],
                "status_kehadiran": status_kehadiran
            })

            if not result:
                return {
                    "status": "error",
                    "message": "Gagal menambahkan absensi peserta"
                }, 400

            return {
                "status": "success",
                "message": "Absensi peserta berhasil ditambahkan",
                "data": result
            }, 201

        except SQLAlchemyError as e:
            print(f"[POST /absensi/peserta] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500


@absensi_ns.route("/peserta/check-in")
class AbsensiPesertaCheckInResource(Resource):

    @role_required("peserta")
    @absensi_ns.expect(peserta_checkin_parser)
    def post(self):
        """
        Akses: peserta

        Check-in mandiri peserta untuk pertemuan OFFLINE.

        Validasi:
        - peserta termasuk roster jadwal (kelas / kelompok)
        - hari ini adalah tanggal jadwal (memperhitungkan reschedule)
        - mentor sudah check-in dan belum check-out
        - akurasi GPS peserta dalam batas
        - jarak peserta ke titik check-in mentor <= radius
        """

        id_peserta = get_jwt_identity()
        data = peserta_checkin_parser.parse_args()
        id_jadwal = data.get("id_jadwal")
        latitude = data.get("latitude")
        longitude = data.get("longitude")
        accuracy = data.get("accuracy")

        if not id_jadwal:
            return {"status": "error", "message": "id_jadwal wajib diisi"}, 400

        if latitude is None or longitude is None:
            return {"status": "error", "message": "Latitude dan longitude wajib diisi"}, 400

        if accuracy is None:
            return {"status": "error", "message": "Accuracy GPS wajib diisi"}, 400

        location_error = validate_mentor_location(latitude, longitude, accuracy)

        if location_error:
            return location_error

        try:
            jadwal = get_jadwal_for_peserta_checkin(id_jadwal, id_peserta)

            if not jadwal:
                return {
                    "status": "error",
                    "message": "Jadwal tidak ditemukan atau Anda tidak terdaftar pada jadwal tersebut"
                }, 404

            if jadwal["type_pertemuan"] != "OFFLINE":
                return {
                    "status": "error",
                    "message": "Check-in mandiri hanya untuk pertemuan offline"
                }, 400

            if not jadwal["is_hari_ini"]:
                return {
                    "status": "error",
                    "message": "Check-in hanya dapat dilakukan pada tanggal jadwal"
                }, 400

            if jadwal["id_absensi_peserta"]:
                return {
                    "status": "error",
                    "message": "Anda sudah memiliki data absensi pada jadwal tersebut"
                }, 409

            if not jadwal["mentor_check_in_at"]:
                return {
                    "status": "error",
                    "message": "Mentor belum melakukan check-in"
                }, 400

            if jadwal["mentor_check_out_at"]:
                return {
                    "status": "error",
                    "message": "Sesi sudah ditutup karena mentor sudah check-out"
                }, 400

            if jadwal["mentor_latitude"] is None or jadwal["mentor_longitude"] is None:
                return {
                    "status": "error",
                    "message": "Lokasi check-in mentor tidak tersedia"
                }, 400

            mentor_latitude = float(jadwal["mentor_latitude"])
            mentor_longitude = float(jadwal["mentor_longitude"])
            distance = calculate_distance_meter(mentor_latitude, mentor_longitude, latitude, longitude)
            radius = get_allowed_radius(jadwal["mentor_accuracy"], accuracy)

            if distance > radius:
                print(
                    "[POST /absensi/peserta/check-in] Di luar radius: "
                    f"id_jadwal={id_jadwal} id_peserta={id_peserta} distance={distance:.2f} "
                    f"radius={radius} mentor_accuracy={jadwal['mentor_accuracy']} accuracy={accuracy}"
                )

                return {
                    "status": "error",
                    "message": outside_checkout_radius_message(
                        latitude, longitude, mentor_latitude, mentor_longitude, distance, radius
                    ),
                    "data": {
                        "distance": round(distance, 2),
                        "radius": radius
                    }
                }, 400

            result = insert_absensi_peserta_checkin({
                "id_jadwal": id_jadwal,
                "id_peserta": id_peserta,
                "latitude": latitude,
                "longitude": longitude,
                "accuracy": accuracy
            })

            if not result:
                return {"status": "error", "message": "Gagal melakukan check-in"}, 400

            return {
                "status": "success",
                "message": "Check-in berhasil",
                "data": {
                    **result,
                    "distance": round(distance, 2)
                }
            }, 201

        except SQLAlchemyError as e:
            print(f"[POST /absensi/peserta/check-in] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500


@absensi_ns.route("/peserta/<int:id_absensi>")
class AbsensiPesertaResource(Resource):

    @role_required(["admin", "mentor"])
    def get(self, id_absensi):
        """Akses: admin/mentor, Mengambil detail absensi peserta"""

        id_user = get_jwt_identity()

        try:
            role = get_jwt()["role"]

            if role == "admin":
                result = get_absensi_peserta_by_id(id_absensi)
            else:
                result = get_absensi_peserta_by_id_mentor(id_absensi, id_user)

            if not result:
                return {
                    "status": "error",
                    "message": "Absensi peserta tidak ditemukan"
                }, 404

            return {"status": "success", "data": result}, 200

        except SQLAlchemyError as e:
            print(f"[GET /absensi/peserta/{id_absensi}] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500


    @role_required(["admin", "mentor"])
    @absensi_ns.expect(mentor_absensi_peserta_update_model)
    def patch(self, id_absensi):
        """Akses: admin/mentor, Mengubah status kehadiran peserta"""

        id_user = get_jwt_identity()
        data = request.get_json()

        if not data:
            return {"status": "error", "message": "Request body tidak boleh kosong"}, 400

        status_kehadiran = data.get("status_kehadiran")

        if not status_kehadiran:
            return {"status": "error", "message": "status_kehadiran wajib diisi"}, 400

        status_kehadiran = status_kehadiran.upper()
        allowed_status = ["HADIR", "IZIN", "SAKIT", "ALPHA"]

        if status_kehadiran not in allowed_status:
            return {
                "status": "error",
                "message": "status_kehadiran harus HADIR, IZIN, SAKIT, atau ALPHA"
            }, 400

        try:
            role = get_jwt()["role"]

            if role == "admin":
                existing = get_absensi_peserta_by_id(id_absensi)
            else:
                existing = get_absensi_peserta_by_id_mentor(id_absensi, id_user)

            if not existing:
                return {
                    "status": "error",
                    "message": "Absensi peserta tidak ditemukan"
                }, 404

            payload = {
                "id_absensi_peserta": id_absensi,
                "status_kehadiran": status_kehadiran
            }

            if role == "admin":
                result = update_absensi_peserta(payload)
            else:
                result = update_absensi_peserta_by_mentor({
                    **payload,
                    "id_mentor": id_user
                })

            if not result:
                return {
                    "status": "error",
                    "message": "Gagal mengubah absensi peserta"
                }, 400

            return {
                "status": "success",
                "message": "Absensi peserta berhasil diubah",
                "data": result
            }, 200

        except SQLAlchemyError as e:
            print(f"[PATCH /absensi/peserta/{id_absensi}] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500


    @role_required("mentor")
    def delete(self, id_absensi):
        """Akses: mentor, Soft delete absensi peserta"""

        id_mentor = get_jwt_identity()

        try:
            existing = get_absensi_peserta_by_id_mentor(id_absensi, id_mentor)

            if not existing:
                return {
                    "status": "error",
                    "message": "Absensi peserta tidak ditemukan"
                }, 404

            result = delete_absensi_peserta_by_mentor(id_absensi, id_mentor)

            if not result:
                return {
                    "status": "error",
                    "message": "Gagal menghapus absensi peserta"
                }, 400

            return {
                "status": "success",
                "message": "Absensi peserta berhasil dihapus"
            }, 200

        except SQLAlchemyError as e:
            print(f"[DELETE /absensi/peserta/{id_absensi}] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500


@absensi_ns.route("/peserta/jadwal/<int:id_jadwal>")
class AbsensiPesertaByJadwalResource(Resource):

    @role_required(["admin", "mentor"])
    def get(self, id_jadwal):
        """Akses: admin/mentor, Mengambil absensi peserta berdasarkan jadwal"""

        id_user = get_jwt_identity()

        try:
            role = get_jwt()["role"]

            if role == "admin":
                jadwal = get_jadwal_absensi_peserta(id_jadwal)
                error_message = "Jadwal tidak ditemukan"
            else:
                jadwal = get_jadwal_absensi_peserta_by_mentor(id_jadwal, id_user)
                error_message = "Jadwal tidak ditemukan atau bukan jadwal mentor"

            if not jadwal:
                return {"status": "error", "message": error_message}, 404

            result = get_absensi_peserta_by_jadwal(id_jadwal)

            return {
                "status": "success",
                "data": result,
                "meta": {
                    "total": len(result),
                    "hadir": sum(row["status_kehadiran"] == "HADIR" for row in result),
                    "izin": sum(row["status_kehadiran"] == "IZIN" for row in result),
                    "sakit": sum(row["status_kehadiran"] == "SAKIT" for row in result),
                    "alpha": sum(row["status_kehadiran"] == "ALPHA" for row in result)
                }
            }, 200

        except SQLAlchemyError as e:
            print(f"[GET /absensi/jadwal/{id_jadwal}] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500




# ============================================================================ #
#                      #ANCHOR - PESERTA BERDASARKAN KELAS                     #
# ============================================================================ #

@absensi_ns.route("/kelas/peserta")
class KelasPesertaResource(Resource):

    @role_required("mentor")
    @absensi_ns.expect(kelas_peserta_parser)
    def get(self):
        """Akses: mentor, Mengambil peserta berdasarkan kelas"""

        id_mentor = get_jwt_identity()

        try:
            id_paketkelas = kelas_peserta_parser.parse_args().get("id_paketkelas")
            result = get_peserta_by_mentor(id_mentor, id_paketkelas)

            return {
                "status": "success",
                "data": result,
                "meta": {"total": len(result)}
            }, 200

        except SQLAlchemyError as e:
            print(f"[GET /kelas/peserta] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500



# ============================================================================ #
#                      #ANCHOR - ABSENSI BERDASARKAN JADWAL                    #
# ============================================================================ #

@absensi_ns.route("/jadwal/<int:id_jadwal>")
class AbsensiJadwalResource(Resource):

    @role_required("admin")
    def get(self, id_jadwal):
        """Akses: admin, Mengambil absensi berdasarkan jadwal"""

        try:
            result = get_absensi_by_jadwal(id_jadwal)

            if not result:
                return {
                    "status": "error",
                    "message": "Jadwal tidak ditemukan"
                }, 404

            return {"status": "success", "data": result}, 200

        except SQLAlchemyError as e:
            print(f"[GET /absensi/jadwal/{id_jadwal}] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500



# ============================================================================ #
#             #ANCHOR - ABSENSI MENTOR GROUP V2 (ADMIN, PER SLOT JADWAL)       #
# ============================================================================ #
# 1 group = mentor + type_pertemuan + tanggal + jam mulai + jam selesai efektif.
# Endpoint terpisah, tidak mempengaruhi /absensi/mentor maupun /absensi/jadwal/<id>.

absensi_group_v2_parser = absensi_ns.parser()
absensi_group_v2_parser.add_argument("tanggal", type=str, required=False, location="args", help="Filter tanggal efektif jadwal (YYYY-MM-DD). Kosong = semua tanggal")
absensi_group_v2_parser.add_argument("type_pertemuan", type=str, required=False, location="args", help="Filter tipe pertemuan: ONLINE / OFFLINE")
absensi_group_v2_parser.add_argument("search", type=str, required=False, location="args", help="Cari nama kelas, kelompok, mentor, atau topik")


@absensi_ns.route("/v2/mentor")
class AbsensiMentorGroupListV2Resource(Resource):

    @role_required("admin")
    @absensi_ns.expect(absensi_group_v2_parser)
    def get(self):
        """Akses: admin, [V2] Daftar absensi mentor yang di-group per mentor + tipe + tanggal + jam"""

        args = absensi_group_v2_parser.parse_args()

        tanggal = args.get("tanggal")
        if tanggal:
            try:
                tanggal = datetime.strptime(tanggal, "%Y-%m-%d").date()
            except ValueError:
                return {"status": "error", "message": "Format tanggal harus YYYY-MM-DD"}, 400
        else:
            tanggal = None

        type_pertemuan = (args.get("type_pertemuan") or "").strip().upper() or None
        if type_pertemuan and type_pertemuan not in ("ONLINE", "OFFLINE"):
            return {"status": "error", "message": "Parameter type_pertemuan harus ONLINE atau OFFLINE"}, 400

        try:
            result = get_group_absensi_mentor_v2(
                tanggal=tanggal,
                type_pertemuan=type_pertemuan,
                search=args.get("search")
            )

            return {
                "status": "success",
                "data": result,
                "meta": {"total": len(result)}
            }, 200

        except SQLAlchemyError as e:
            print(f"[GET /absensi/v2/mentor] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500


@absensi_ns.route("/v2/mentor/<int:id_jadwal>")
class AbsensiMentorGroupDetailV2Resource(Resource):

    @role_required("admin")
    def get(self, id_jadwal):
        """Akses: admin, [V2] Detail 1 group absensi mentor (semua kelas/kelompok di slot yang sama dengan id_jadwal)"""

        try:
            result = get_group_absensi_mentor_v2(id_jadwal=id_jadwal)

            if not result:
                return {"status": "error", "message": "Absensi tidak ditemukan"}, 404

            return {"status": "success", "data": result[0]}, 200

        except SQLAlchemyError as e:
            print(f"[GET /absensi/v2/mentor/{id_jadwal}] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500


@absensi_ns.route("/v2/mentor/<int:id_jadwal>/check-out")
class AbsensiMentorGroupCheckOutV2Resource(Resource):

    @role_required("admin")
    @absensi_ns.expect(admin_checkout_mentor_model)
    def patch(self, id_jadwal):
        """
        Akses: admin, [V2] Check-out manual untuk SEMUA kelas/kelompok dalam 1 group

        - Berlaku untuk absensi di group yang sudah check-in dan belum check-out
        - Tanggal check-out mengikuti tanggal check-in masing-masing
        - Jam check-out harus setelah check-in dan tidak melebihi waktu sekarang
        - Semua berhasil atau tidak sama sekali
        """

        data = request.get_json(silent=True)

        if not data:
            return {"status": "error", "message": "Request body tidak boleh kosong"}, 400

        waktu_check_out = str(data.get("waktu_check_out") or "").strip()

        if not waktu_check_out:
            return {"status": "error", "message": "waktu_check_out wajib diisi"}, 400

        jam_check_out = None
        for fmt in ("%H:%M", "%H:%M:%S"):
            try:
                jam_check_out = datetime.strptime(waktu_check_out, fmt).time()
                break
            except ValueError:
                continue

        if jam_check_out is None:
            return {"status": "error", "message": "Format waktu_check_out harus HH:MM, contoh 22:00"}, 400

        try:
            result, error = checkout_group_absensi_mentor_v2(
                id_jadwal,
                jam_check_out,
                get_wib().replace(tzinfo=None)
            )

            if error:
                code, detail = error
                messages = {
                    "NOT_FOUND": ("Absensi mentor tidak ditemukan", 404),
                    "NOTHING_TO_CHECKOUT": ("Tidak ada absensi yang perlu di-check-out pada group ini", 409),
                    "BEFORE_CHECK_IN": ("Waktu check-out harus setelah waktu check-in", 400),
                    "AFTER_NOW": ("Waktu check-out tidak boleh melebihi waktu sekarang", 400),
                }
                message, status_code = messages[code]
                body = {"status": "error", "message": message}
                if detail:
                    body["data"] = detail
                return body, status_code

            return {
                "status": "success",
                "message": f"Check-out {result['total']} jadwal berhasil dilakukan oleh admin",
                "data": result
            }, 200

        except SQLAlchemyError as e:
            print(f"[PATCH /absensi/v2/mentor/{id_jadwal}/check-out] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500


@absensi_ns.route("/v2/jadwal/<int:id_jadwal>")
class AbsensiJadwalV2Resource(Resource):

    @role_required("admin")
    def get(self, id_jadwal):
        """Akses: admin, [V2] Detail absensi 1 jadwal (mentor + peserta), termasuk kelas private"""

        try:
            result = get_absensi_by_jadwal_v2(id_jadwal)

            if not result:
                return {"status": "error", "message": "Jadwal tidak ditemukan"}, 404

            return {"status": "success", "data": result}, 200

        except SQLAlchemyError as e:
            print(f"[GET /absensi/v2/jadwal/{id_jadwal}] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500



# ============================================================================ #
#               #ANCHOR - REKAP ABSENSI PESERTA PER KELAS (WALI KELAS)         #
# ============================================================================ #

rekap_kelas_parser = absensi_ns.parser()
rekap_kelas_parser.add_argument("bulan", type=str, required=False, location="args", help="Filter bulan (YYYY-MM). Kosong = keseluruhan jadwal")


def parse_bulan_rekap():
    """Return (bulan, error)."""

    bulan = (rekap_kelas_parser.parse_args().get("bulan") or "").strip() or None

    if bulan:
        try:
            bulan = datetime.strptime(bulan, "%Y-%m").date()
        except ValueError:
            return None, ({"status": "error", "message": "Format bulan harus YYYY-MM, contoh 2026-10"}, 400)

    return bulan, None


def resolve_rekap_kelompok_request(id_kelompok):
    """Validasi bulan + akses mentor. Return (bulan, info kelompok, error)."""

    bulan, error = parse_bulan_rekap()

    if error:
        return None, None, error

    kelompok = get_kelompok_rekap(get_jwt_identity(), id_kelompok)

    if not kelompok:
        return None, None, ({
            "status": "error",
            "message": "Kelompok tidak ditemukan atau Anda tidak punya jadwal di kelompok tersebut"
        }, 404)

    return bulan, kelompok, None


def resolve_rekap_kelas_request(id_paketkelas):
    """Validasi bulan + wali kelas. Return (bulan, error)."""

    bulan, error = parse_bulan_rekap()

    if error:
        return None, error

    if not is_wali_kelas(get_jwt_identity(), id_paketkelas):
        return None, ({
            "status": "error",
            "message": "Kelas tidak ditemukan atau Anda bukan wali kelas tersebut"
        }, 404)

    return bulan, None


def rekap_meta(bulan, daftar_bulan):
    return {
        "filter": "BULAN" if bulan else "KESELURUHAN",
        "bulan": bulan.strftime("%Y-%m") if bulan else None,
        "daftar_bulan": daftar_bulan
    }


def rekap_sesi_response(result, bulan, info):
    return {
        "status": "success",
        "data": result["sesi"],
        "meta": {**info, **rekap_meta(bulan, result["daftar_bulan"]), "total_sesi": len(result["sesi"])}
    }, 200


def riwayat_peserta_response(result, bulan, info):
    if not result:
        return {"status": "error", "message": "Peserta tidak ditemukan"}, 404

    return {
        "status": "success",
        "data": {"peserta": result["peserta"], "sesi": result["sesi"]},
        "meta": {**info, **rekap_meta(bulan, result["daftar_bulan"])}
    }, 200


@absensi_ns.route("/rekap/kelas/<int:id_paketkelas>")
class AbsensiRekapKelasResource(Resource):

    @role_required("mentor")
    @absensi_ns.expect(rekap_kelas_parser)
    def get(self, id_paketkelas):
        """Akses: mentor (wali kelas), Rekap kehadiran per peserta di kelas yang diwalikan (online + offline)"""

        bulan, error = resolve_rekap_kelas_request(id_paketkelas)

        if error:
            return error

        try:
            result = get_rekap_absensi_kelas(id_paketkelas, bulan)
            peserta = result["peserta"]

            return {
                "status": "success",
                "data": peserta,
                "meta": {
                    "id_paketkelas": id_paketkelas,
                    **rekap_meta(bulan, result["daftar_bulan"]),
                    **ringkasan_rekap_kelas(peserta)
                }
            }, 200

        except SQLAlchemyError as e:
            print(f"[GET /absensi/rekap/kelas/{id_paketkelas}] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500


@absensi_ns.route("/rekap/kelas/<int:id_paketkelas>/export")
class AbsensiRekapKelasExportResource(Resource):

    @role_required("mentor")
    @absensi_ns.expect(rekap_kelas_parser)
    def get(self, id_paketkelas):
        """Akses: mentor (wali kelas), Download PDF rekap kehadiran per peserta di kelas yang diwalikan"""

        bulan, error = resolve_rekap_kelas_request(id_paketkelas)

        if error:
            return error

        try:
            kelas = get_info_kelas_rekap(id_paketkelas)
            peserta = get_rekap_absensi_kelas(id_paketkelas, bulan)["peserta"]

            buffer, download_name, mimetype = build_rekap_kelas_pdf(
                kelas, bulan, peserta, ringkasan_rekap_kelas(peserta)
            )

            return send_file(buffer, as_attachment=True, download_name=download_name, mimetype=mimetype)

        except SQLAlchemyError as e:
            print(f"[GET /absensi/rekap/kelas/{id_paketkelas}/export] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500

        except Exception as e:
            print(f"[GET /absensi/rekap/kelas/{id_paketkelas}/export] Unexpected Error: {e}")
            return {"status": "error", "message": "Gagal membuat PDF rekap kelas"}, 500


@absensi_ns.route("/rekap/kelompok/<int:id_kelompok>")
class AbsensiRekapKelompokResource(Resource):

    @role_required("mentor")
    @absensi_ns.expect(rekap_kelas_parser)
    def get(self, id_kelompok):
        """Akses: mentor yang punya jadwal aktif di kelompok, Rekap kehadiran per peserta dari semua jadwal kelompok"""

        try:
            bulan, kelompok, error = resolve_rekap_kelompok_request(id_kelompok)

            if error:
                return error

            result = get_rekap_absensi_kelompok(id_kelompok, bulan)
            peserta = result["peserta"]

            return {
                "status": "success",
                "data": peserta,
                "meta": {
                    **kelompok,
                    **rekap_meta(bulan, result["daftar_bulan"]),
                    **ringkasan_rekap_kelas(peserta)
                }
            }, 200

        except SQLAlchemyError as e:
            print(f"[GET /absensi/rekap/kelompok/{id_kelompok}] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500


@absensi_ns.route("/rekap/kelas/<int:id_paketkelas>/sesi")
class AbsensiRekapKelasSesiResource(Resource):

    @role_required("mentor")
    @absensi_ns.expect(rekap_kelas_parser)
    def get(self, id_paketkelas):
        """Akses: mentor (wali kelas), Rekap kehadiran per sesi (jadwal kelas + kelompok yang diikuti pesertanya)"""

        bulan, error = resolve_rekap_kelas_request(id_paketkelas)

        if error:
            return error

        try:
            result = get_rekap_sesi_kelas(id_paketkelas, bulan)
            return rekap_sesi_response(result, bulan, {"id_paketkelas": id_paketkelas})

        except SQLAlchemyError as e:
            print(f"[GET /absensi/rekap/kelas/{id_paketkelas}/sesi] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500


@absensi_ns.route("/rekap/kelas/<int:id_paketkelas>/peserta/<int:id_peserta>")
class AbsensiRiwayatPesertaKelasResource(Resource):

    @role_required("mentor")
    @absensi_ns.expect(rekap_kelas_parser)
    def get(self, id_paketkelas, id_peserta):
        """Akses: mentor (wali kelas), Riwayat kehadiran satu peserta (online + offline)"""

        bulan, error = resolve_rekap_kelas_request(id_paketkelas)

        if error:
            return error

        try:
            result = get_riwayat_peserta_kelas(id_paketkelas, id_peserta, bulan)
            return riwayat_peserta_response(result, bulan, {"id_paketkelas": id_paketkelas})

        except SQLAlchemyError as e:
            print(f"[GET /absensi/rekap/kelas/{id_paketkelas}/peserta] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500


@absensi_ns.route("/rekap/kelompok/<int:id_kelompok>/sesi")
class AbsensiRekapKelompokSesiResource(Resource):

    @role_required("mentor")
    @absensi_ns.expect(rekap_kelas_parser)
    def get(self, id_kelompok):
        """Akses: mentor yang punya jadwal aktif di kelompok, Rekap kehadiran per sesi kelompok"""

        try:
            bulan, kelompok, error = resolve_rekap_kelompok_request(id_kelompok)

            if error:
                return error

            return rekap_sesi_response(get_rekap_sesi_kelompok(id_kelompok, bulan), bulan, kelompok)

        except SQLAlchemyError as e:
            print(f"[GET /absensi/rekap/kelompok/{id_kelompok}/sesi] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500


@absensi_ns.route("/rekap/kelompok/<int:id_kelompok>/peserta/<int:id_peserta>")
class AbsensiRiwayatPesertaKelompokResource(Resource):

    @role_required("mentor")
    @absensi_ns.expect(rekap_kelas_parser)
    def get(self, id_kelompok, id_peserta):
        """Akses: mentor yang punya jadwal aktif di kelompok, Riwayat kehadiran satu peserta di kelompok"""

        try:
            bulan, kelompok, error = resolve_rekap_kelompok_request(id_kelompok)

            if error:
                return error

            result = get_riwayat_peserta_kelompok(id_kelompok, id_peserta, bulan)
            return riwayat_peserta_response(result, bulan, kelompok)

        except SQLAlchemyError as e:
            print(f"[GET /absensi/rekap/kelompok/{id_kelompok}/peserta] Error: {e}")
            return {"status": "error", "message": "Internal server error"}, 500
