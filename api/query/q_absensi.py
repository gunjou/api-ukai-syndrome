import re
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from ..utils.config import get_connection, get_wib
from ..utils.helper import serialize_value


# ============================================================================ #
#                     #ANCHOR - ROSTER JADWAL (KELAS / KELOMPOK)                #
# ============================================================================ #
# CTE daftar peserta yang seharusnya hadir pada satu jadwal (:id_jadwal):
# - jadwal kelas    -> peserta aktif pada kelas tsb
# - jadwal kelompok -> anggota aktif pada kelompok tsb
# Dipakai bersama oleh query roster, absensi, dan check-in peserta.

ROSTER_JADWAL_CTE = """
    WITH roster AS (
        SELECT pks.id_user AS id_peserta
        FROM jadwal_kelas jr
        INNER JOIN paketkelas pkr
            ON pkr.id_paketkelas = jr.id_paketkelas
           AND pkr.status = 1
        INNER JOIN pesertakelas pks
            ON pks.id_paketkelas = jr.id_paketkelas
           AND pks.status = 1
        WHERE jr.id_jadwal = :id_jadwal
          AND jr.status = 1

        UNION

        SELECT kbp.id_peserta
        FROM jadwal_kelas jr
        INNER JOIN kelompok_belajar kbr
            ON kbr.id_kelompok = jr.id_kelompok
           AND kbr.status = 1
        INNER JOIN kelompok_belajar_peserta kbp
            ON kbp.id_kelompok = jr.id_kelompok
           AND kbp.status = 1
        WHERE jr.id_jadwal = :id_jadwal
          AND jr.status = 1

        UNION

        SELECT bp.id_peserta
        FROM jadwal_kelas jr
        INNER JOIN booster bsr
            ON bsr.id_booster = jr.id_booster
           AND bsr.status = 1
        INNER JOIN booster_peserta bp
            ON bp.id_booster = jr.id_booster
           AND bp.status = 1
        WHERE jr.id_jadwal = :id_jadwal
          AND jr.status = 1
    )
"""


# ============================================================================ #
#                   #ANCHOR - SHARED HELPER (ABSENSI PESERTA)                  #
# ============================================================================ #

def get_user_nickname(id_user):
    engine = get_connection()

    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT
                    id_user,
                    nama,
                    nickname,
                    role,
                    status
                FROM users
                WHERE id_user = :id_user
                  AND status = 1
            """), {
                "id_user": id_user
            }).mappings().fetchone()

            return serialize_value(result) if result else None

    except SQLAlchemyError as e:
        print(f"[get_user_nickname] Error: {e}")
        return None


def update_absensi_peserta(payload):
    engine = get_connection()

    try:
        with engine.begin() as conn:
            result = conn.execute(text("""
                UPDATE absensi_peserta
                SET
                    status_kehadiran = :status_kehadiran,
                    updated_at = :now
                WHERE id_absensi_peserta = :id_absensi_peserta
                  AND status = 1
                RETURNING id_absensi_peserta
            """), {
                **payload,
                "now": get_wib()
            }).scalar()

        # Dibaca setelah commit: koneksi lain masih melihat nilai lama sebelum commit
        if not result:
            return None

        return get_absensi_peserta_by_id(result)

    except SQLAlchemyError as e:
        print(f"[update_absensi_peserta] Error: {e}")
        return None



# ============================================================================ #
#                    #ANCHOR - ABSENSI MENTOR (LIST & DETAIL)                  #
# ============================================================================ #

def get_all_absensi_mentor():
    engine = get_connection()

    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT
                    am.id_absensi_mentor, am.id_jadwal,
                    j.id_paketkelas, pk.nama_kelas,
                    j.id_kelompok, kb.nama_kelompok,
                    am.id_mentor, u.nama AS nama_mentor, u.nickname AS nickname_mentor, j.topik, j.catatan,
                    
                    COALESCE(j.tanggal_reschedule, j.tanggal) AS tanggal,
                    COALESCE(j.waktu_mulai_reschedule, j.waktu_mulai) AS waktu_mulai,
                    COALESCE(j.waktu_selesai_reschedule, j.waktu_selesai) AS waktu_selesai,
                    
                    j.type_pertemuan,
                    am.check_in_at, am.check_in_latitude, am.check_in_longitude, am.check_in_accuracy, am.evidence_checkin_url,
                    am.check_out_at, am.check_out_latitude, am.check_out_longitude, am.check_out_accuracy, am.evidence_checkout_url,
                    am.status, am.created_at, am.updated_at

                FROM absensi_mentor am
                INNER JOIN jadwal_kelas j
                    ON j.id_jadwal = am.id_jadwal
                   AND j.status = 1
                LEFT JOIN paketkelas pk
                    ON pk.id_paketkelas = j.id_paketkelas
                   AND pk.status = 1
                LEFT JOIN kelompok_belajar kb
                    ON kb.id_kelompok = j.id_kelompok
                   AND kb.status = 1
                INNER JOIN users u
                    ON u.id_user = am.id_mentor
                   AND u.status = 1
                WHERE am.status = 1
                  AND (pk.id_paketkelas IS NOT NULL OR kb.id_kelompok IS NOT NULL)
                ORDER BY
                    COALESCE(
                        j.tanggal_reschedule,
                        j.tanggal
                    ) DESC,
                    COALESCE(
                        j.waktu_mulai_reschedule,
                        j.waktu_mulai
                    ) DESC,
                    am.id_absensi_mentor DESC
            """)).mappings().fetchall()

            return [serialize_value(row) for row in result]

    except SQLAlchemyError as e:
        print(f"[get_all_absensi_mentor] Error: {e}")
        return []


def get_absensi_mentor_by_id(id_absensi):
    engine = get_connection()

    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT
                    am.id_absensi_mentor, am.id_jadwal, j.id_paketkelas, pk.nama_kelas, j.id_kelompok, kb.nama_kelompok, am.id_mentor, u.nama AS nama_mentor, u.nickname AS nickname_mentor,
                    j.topik, j.catatan, j.tanggal, j.waktu_mulai, j.waktu_selesai, j.tanggal_reschedule, j.waktu_mulai_reschedule, j.waktu_selesai_reschedule,
                    
                    COALESCE(j.tanggal_reschedule, j.tanggal) AS tanggal_efektif,
                    COALESCE(j.waktu_mulai_reschedule, j.waktu_mulai) AS waktu_mulai_efektif,
                    COALESCE(j.waktu_selesai_reschedule, j.waktu_selesai) AS waktu_selesai_efektif,
                    
                    j.type_pertemuan,
                    am.check_in_at, am.check_in_latitude, am.check_in_longitude, am.check_in_accuracy, am.evidence_checkin_url,
                    am.check_out_at, am.check_out_latitude, am.check_out_longitude, am.check_out_accuracy, am.evidence_checkout_url,
                    am.status, am.created_at, am.updated_at

                FROM absensi_mentor am
                INNER JOIN jadwal_kelas j
                    ON j.id_jadwal = am.id_jadwal
                   AND j.status = 1
                LEFT JOIN paketkelas pk
                    ON pk.id_paketkelas = j.id_paketkelas
                   AND pk.status = 1
                LEFT JOIN kelompok_belajar kb
                    ON kb.id_kelompok = j.id_kelompok
                   AND kb.status = 1
                INNER JOIN users u
                    ON u.id_user = am.id_mentor
                   AND u.status = 1
                WHERE am.id_absensi_mentor = :id_absensi
                  AND am.status = 1
                  AND (pk.id_paketkelas IS NOT NULL OR kb.id_kelompok IS NOT NULL)
            """), {
                "id_absensi": id_absensi
            }).mappings().fetchone()

            return serialize_value(result) if result else None

    except SQLAlchemyError as e:
        print(f"[get_absensi_mentor_by_id] Error: {e}")
        return None


def get_status_absensi_mentor_by_jadwal(id_jadwal, id_mentor):
    engine = get_connection()

    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT
                    j.id_jadwal,
                    j.id_paketkelas,
                    pk.nama_kelas,
                    j.id_kelompok,
                    kb.nama_kelompok,
                    j.id_booster,
                    bs.nama_booster,
                    j.id_mentor,
                    u.nama AS nama_mentor,
                    j.topik, 
                    j.catatan,
                    j.tanggal,
                    j.waktu_mulai,
                    j.waktu_selesai,
                    j.type_pertemuan,
                    am.id_absensi_mentor,
                    am.check_in_at,
                    am.evidence_checkin_url,
                    am.check_out_at,
                    am.evidence_checkout_url,
                    CASE
                        WHEN am.id_absensi_mentor IS NULL
                            THEN 'BELUM_CHECK_IN'
                        WHEN am.check_in_at IS NOT NULL
                            AND am.check_out_at IS NULL
                            THEN 'CHECK_IN'
                        WHEN am.check_in_at IS NOT NULL
                            AND am.check_out_at IS NOT NULL
                            THEN 'SELESAI'
                    END AS status_absensi
                FROM jadwal_kelas j
                LEFT JOIN paketkelas pk
                    ON pk.id_paketkelas = j.id_paketkelas
                    AND pk.status = 1
                LEFT JOIN kelompok_belajar kb
                    ON kb.id_kelompok = j.id_kelompok
                    AND kb.status = 1
                LEFT JOIN booster bs
                    ON bs.id_booster = j.id_booster
                   AND bs.status = 1
                INNER JOIN users u
                    ON u.id_user = j.id_mentor
                    AND u.status = 1
                LEFT JOIN absensi_mentor am
                    ON am.id_jadwal = j.id_jadwal
                    AND am.id_mentor = j.id_mentor
                    AND am.status = 1
                WHERE
                    j.id_jadwal = :id_jadwal
                    AND j.id_mentor = :id_mentor
                    AND j.status = 1
                    AND (pk.id_paketkelas IS NOT NULL OR kb.id_kelompok IS NOT NULL OR bs.id_booster IS NOT NULL)
                LIMIT 1
            """), {
                "id_jadwal": id_jadwal,
                "id_mentor": id_mentor
            }).mappings().fetchone()

            return serialize_value(result) if result else None

    except SQLAlchemyError as e:
        print(f"[get_status_absensi_mentor_by_jadwal] Error: {e}")
        return None


# ============================================================================ #
#                      #ANCHOR - ABSENSI MENTOR (CHECK-IN)                     #
# ============================================================================ #

def get_jadwal_absensi_mentor(id_jadwal, id_mentor):
    engine = get_connection()

    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT
                    j.id_jadwal, j.id_paketkelas, j.id_kelompok, j.id_mentor, j.topik, j.catatan,
                    j.tanggal, j.waktu_mulai, j.waktu_selesai,
                    j.tanggal_reschedule, j.waktu_mulai_reschedule, j.waktu_selesai_reschedule,
                    
                    COALESCE(j.tanggal_reschedule, j.tanggal) AS tanggal_efektif,
                    COALESCE(j.waktu_mulai_reschedule, j.waktu_mulai) AS waktu_mulai_efektif,
                    COALESCE(j.waktu_selesai_reschedule, j.waktu_selesai) AS waktu_selesai_efektif,
                    j.type_pertemuan,

                    CASE
                        WHEN am.id_absensi_mentor IS NOT NULL
                        THEN TRUE
                        ELSE FALSE
                    END AS sudah_check_in

                FROM jadwal_kelas j
                LEFT JOIN absensi_mentor am
                    ON am.id_jadwal = j.id_jadwal
                   AND am.status = 1
                WHERE j.id_jadwal = :id_jadwal
                  AND j.id_mentor = :id_mentor
                  AND j.status = 1
            """), {
                "id_jadwal": id_jadwal,
                "id_mentor": id_mentor
            }).mappings().fetchone()

            return serialize_value(result) if result else None

    except SQLAlchemyError as e:
        print(f"[get_jadwal_absensi_mentor] Error: {e}")
        return None


def insert_absensi_mentor_checkin(payload):
    engine = get_connection()

    try:
        with engine.begin() as conn:
            result = conn.execute(text("""
                INSERT INTO absensi_mentor (
                    id_jadwal, id_mentor, check_in_at, check_in_latitude, check_in_longitude, check_in_accuracy, 
                    evidence_checkin_url, status, created_at, updated_at
                )
                VALUES (
                    :id_jadwal, :id_mentor, :now, :latitude, :longitude, :accuracy, :evidence_url, 1, :now, :now
                )
                RETURNING id_absensi_mentor
            """), {
                **payload,
                "now": get_wib()
            }).scalar()

            if not result:
                return None

            result_data = conn.execute(text("""
                SELECT
                    am.id_absensi_mentor, am.id_jadwal, am.id_mentor, am.check_in_at, am.check_in_latitude, am.check_in_longitude, 
                    am.check_in_accuracy, am.evidence_checkin_url, am.check_out_at, am.status, am.created_at, am.updated_at
                FROM absensi_mentor am
                WHERE am.id_absensi_mentor = :id_absensi
            """), {
                "id_absensi": result
            }).mappings().fetchone()

            return serialize_value(result_data)

    except SQLAlchemyError as e:
        print(f"[insert_absensi_mentor_checkin] Error: {e}")
        return None



# ============================================================================ #
#                      #ANCHOR - ABSENSI MENTOR (CHECK-OUT)                    #
# ============================================================================ #

def get_absensi_mentor_for_checkout(id_jadwal, id_mentor):
    engine = get_connection()

    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT
                    am.id_absensi_mentor, am.id_jadwal, am.id_mentor, am.check_in_at,
                    am.check_in_latitude, am.check_in_longitude, am.check_in_accuracy, am.check_out_at,
                    j.type_pertemuan,
                    COALESCE(j.tanggal_reschedule, j.tanggal) AS tanggal_efektif,
                    COALESCE(j.waktu_selesai_reschedule, j.waktu_selesai) AS waktu_selesai_efektif
                FROM absensi_mentor am
                INNER JOIN jadwal_kelas j
                    ON j.id_jadwal = am.id_jadwal
                   AND j.status = 1
                WHERE am.id_jadwal = :id_jadwal
                  AND am.id_mentor = :id_mentor
                  AND am.status = 1
            """), {
                "id_jadwal": id_jadwal,
                "id_mentor": id_mentor
            }).mappings().fetchone()

            return serialize_value(result) if result else None

    except SQLAlchemyError as e:
        print(
            f"[get_absensi_mentor_for_checkout] "
            f"Error: {e}"
        )
        return None


def update_absensi_mentor_checkout(payload):
    engine = get_connection()

    try:
        with engine.begin() as conn:
            result = conn.execute(text("""
                UPDATE absensi_mentor
                SET
                    check_out_at = :now,
                    check_out_latitude = :latitude,
                    check_out_longitude = :longitude,
                    check_out_accuracy = :accuracy,
                    evidence_checkout_url = :evidence_url,
                    updated_at = :now
                WHERE id_absensi_mentor = :id_absensi_mentor
                  AND status = 1
                  AND check_out_at IS NULL
                RETURNING id_absensi_mentor
            """), {
                **payload,
                "now": get_wib()
            }).scalar()

            if not result:
                return None

            result_data = conn.execute(text("""
                SELECT
                    am.id_absensi_mentor, am.id_jadwal, am.id_mentor,
                    am.check_in_at, am.check_in_latitude, am.check_in_longitude, am.check_in_accuracy, am.evidence_checkin_url,
                    am.check_out_at, am.check_out_latitude, am.check_out_longitude, am.check_out_accuracy, am.evidence_checkout_url,
                    am.status, am.created_at, am.updated_at
                FROM absensi_mentor am
                WHERE am.id_absensi_mentor = :id_absensi
            """), {
                "id_absensi": result
            }).mappings().fetchone()

            return serialize_value(result_data)

    except SQLAlchemyError as e:
        print(
            f"[update_absensi_mentor_checkout] "
            f"Error: {e}"
        )
        return None


def get_absensi_mentor_for_admin_checkout(id_absensi):
    """
    Data absensi mentor untuk check-out manual oleh admin.
    Sengaja tidak memakai serialize_value supaya check_in_at tetap datetime
    (dipakai untuk validasi waktu di endpoint).
    """

    engine = get_connection()

    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT
                    am.id_absensi_mentor, am.id_jadwal, am.id_mentor,
                    am.check_in_at, am.check_out_at,
                    COALESCE(j.tanggal_reschedule, j.tanggal) AS tanggal_efektif,
                    COALESCE(j.waktu_mulai_reschedule, j.waktu_mulai) AS waktu_mulai_efektif,
                    COALESCE(j.waktu_selesai_reschedule, j.waktu_selesai) AS waktu_selesai_efektif
                FROM absensi_mentor am
                INNER JOIN jadwal_kelas j
                    ON j.id_jadwal = am.id_jadwal
                   AND j.status = 1
                WHERE am.id_absensi_mentor = :id_absensi
                  AND am.status = 1
            """), {
                "id_absensi": id_absensi
            }).mappings().fetchone()

            return dict(result) if result else None

    except SQLAlchemyError as e:
        print(f"[get_absensi_mentor_for_admin_checkout] Error: {e}")
        return None


def update_absensi_mentor_checkout_by_admin(id_absensi, check_out_at):
    engine = get_connection()

    try:
        with engine.begin() as conn:

            # check_out_at IS NULL -> mencegah menimpa check-out yang
            # sudah dilakukan mentor sendiri (race condition)
            result = conn.execute(text("""
                UPDATE absensi_mentor
                SET
                    check_out_at = :check_out_at,
                    updated_at = :now
                WHERE id_absensi_mentor = :id_absensi
                  AND status = 1
                  AND check_in_at IS NOT NULL
                  AND check_out_at IS NULL
                RETURNING id_absensi_mentor
            """), {
                "id_absensi": id_absensi,
                "check_out_at": check_out_at,
                "now": get_wib()
            }).scalar()

            if not result:
                return None

            return get_absensi_mentor_by_id(result)

    except SQLAlchemyError as e:
        print(f"[update_absensi_mentor_checkout_by_admin] Error: {e}")
        return None


# ============================================================================ #
#                   #ANCHOR - ABSENSI PESERTA (LIST & DETAIL)                  #
# ============================================================================ #

def get_all_absensi_peserta():
    engine = get_connection()

    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT
                    ap.id_absensi_peserta, ap.id_jadwal, j.id_paketkelas, pk.nama_kelas, j.id_kelompok, kb.nama_kelompok,
                    ap.id_peserta, u.nama AS nama_peserta, u.nickname AS nickname_peserta, j.topik, j.catatan,
                    
                    COALESCE(j.tanggal_reschedule, j.tanggal) AS tanggal,
                    COALESCE(j.waktu_mulai_reschedule, j.waktu_mulai) AS waktu_mulai,
                    COALESCE(j.waktu_selesai_reschedule, j.waktu_selesai) AS waktu_selesai,
                    
                    j.type_pertemuan, ap.status_kehadiran, ap.check_in_at, ap.latitude, ap.longitude, ap.location_accuracy,
                    ap.status, ap.created_at, ap.updated_at

                FROM absensi_peserta ap
                INNER JOIN jadwal_kelas j
                    ON j.id_jadwal = ap.id_jadwal
                   AND j.status = 1
                LEFT JOIN paketkelas pk
                    ON pk.id_paketkelas = j.id_paketkelas
                   AND pk.status = 1
                LEFT JOIN kelompok_belajar kb
                    ON kb.id_kelompok = j.id_kelompok
                   AND kb.status = 1
                INNER JOIN users u
                    ON u.id_user = ap.id_peserta
                   AND u.status = 1
                WHERE ap.status = 1
                  AND (pk.id_paketkelas IS NOT NULL OR kb.id_kelompok IS NOT NULL)
                ORDER BY
                    COALESCE(
                        j.tanggal_reschedule,
                        j.tanggal
                    ) DESC,
                    COALESCE(
                        j.waktu_mulai_reschedule,
                        j.waktu_mulai
                    ) DESC,
                    ap.id_absensi_peserta DESC
            """)).mappings().fetchall()

            return [serialize_value(row) for row in result]

    except SQLAlchemyError as e:
        print(f"[get_all_absensi_peserta] Error: {e}")
        return []


def get_absensi_peserta_by_id(id_absensi):
    engine = get_connection()

    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT
                    ap.id_absensi_peserta, ap.id_jadwal, j.id_paketkelas, pk.nama_kelas, j.id_kelompok, kb.nama_kelompok,
                    j.id_booster, bs.nama_booster, ap.id_peserta, u.nama AS nama_peserta, u.nickname AS nickname_peserta,
                    j.topik, j.catatan, j.tanggal, j.waktu_mulai, j.waktu_selesai,
                    j.tanggal_reschedule, j.waktu_mulai_reschedule, j.waktu_selesai_reschedule,
                    
                    COALESCE(j.tanggal_reschedule, j.tanggal) AS tanggal_efektif,
                    COALESCE(j.waktu_mulai_reschedule, j.waktu_mulai) AS waktu_mulai_efektif,
                    COALESCE(j.waktu_selesai_reschedule, j.waktu_selesai) AS waktu_selesai_efektif,
                    
                    j.type_pertemuan, ap.status_kehadiran, ap.check_in_at, ap.latitude, ap.longitude, ap.location_accuracy,
                    ap.status, ap.created_at, ap.updated_at
                    
                FROM absensi_peserta ap
                INNER JOIN jadwal_kelas j
                    ON j.id_jadwal = ap.id_jadwal
                   AND j.status = 1
                LEFT JOIN paketkelas pk
                    ON pk.id_paketkelas = j.id_paketkelas
                   AND pk.status = 1
                LEFT JOIN kelompok_belajar kb
                    ON kb.id_kelompok = j.id_kelompok
                   AND kb.status = 1
                LEFT JOIN booster bs
                    ON bs.id_booster = j.id_booster
                   AND bs.status = 1
                INNER JOIN users u
                    ON u.id_user = ap.id_peserta
                   AND u.status = 1
                WHERE ap.id_absensi_peserta = :id_absensi
                  AND ap.status = 1
                  AND (pk.id_paketkelas IS NOT NULL OR kb.id_kelompok IS NOT NULL OR bs.id_booster IS NOT NULL)
            """), {
                "id_absensi": id_absensi
            }).mappings().fetchone()

            return serialize_value(result) if result else None

    except SQLAlchemyError as e:
        print(f"[get_absensi_peserta_by_id] Error: {e}")
        return None



# ============================================================================ #
#                 #ANCHOR - ABSENSI PESERTA (BERDASARKAN MENTOR)               #
# ============================================================================ #

def get_all_absensi_peserta_by_mentor(id_mentor):
    engine = get_connection()

    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT
                    ap.id_absensi_peserta, ap.id_jadwal,
                    j.id_paketkelas, pk.nama_kelas,
                    j.id_kelompok, kb.nama_kelompok,
                    ap.id_peserta, u.nama AS nama_peserta, u.nickname AS nickname_peserta, j.topik, j.catatan,
                    COALESCE(j.tanggal_reschedule, j.tanggal) AS tanggal,
                    COALESCE(j.waktu_mulai_reschedule, j.waktu_mulai) AS waktu_mulai,
                    COALESCE(j.waktu_selesai_reschedule, j.waktu_selesai) AS waktu_selesai,
                    j.type_pertemuan,
                    ap.status_kehadiran, ap.check_in_at,
                    ap.latitude, ap.longitude, ap.location_accuracy,
                    ap.status, ap.created_at, ap.updated_at
                FROM absensi_peserta ap
                INNER JOIN jadwal_kelas j
                    ON j.id_jadwal = ap.id_jadwal
                LEFT JOIN paketkelas pk
                    ON pk.id_paketkelas = j.id_paketkelas
                   AND pk.status = 1
                LEFT JOIN kelompok_belajar kb
                    ON kb.id_kelompok = j.id_kelompok
                   AND kb.status = 1
                INNER JOIN users u
                    ON u.id_user = ap.id_peserta
                WHERE ap.status = 1
                  AND j.status = 1
                  AND j.id_mentor = :id_mentor
                  AND (pk.id_paketkelas IS NOT NULL OR kb.id_kelompok IS NOT NULL)
                  AND u.status = 1
                ORDER BY
                    COALESCE(j.tanggal_reschedule, j.tanggal) DESC,
                    COALESCE(j.waktu_mulai_reschedule, j.waktu_mulai) DESC,
                    ap.id_absensi_peserta DESC
            """), {
                "id_mentor": id_mentor
            }).mappings().fetchall()

            return [
                serialize_value(row)
                for row in result
            ]

    except SQLAlchemyError as e:
        print(
            f"[get_all_absensi_peserta_by_mentor] "
            f"Error: {e}"
        )
        return []


def get_absensi_peserta_by_id_mentor(id_absensi, id_mentor):
    engine = get_connection()

    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT
                    ap.id_absensi_peserta, ap.id_jadwal,
                    j.id_paketkelas, pk.nama_kelas,
                    j.id_kelompok, kb.nama_kelompok,
                    j.id_booster, bs.nama_booster, ap.id_peserta, u.nama AS nama_peserta, u.nickname AS nickname_peserta,
                    j.topik, j.catatan, j.tanggal, j.waktu_mulai, j.waktu_selesai,
                    j.tanggal_reschedule, j.waktu_mulai_reschedule, j.waktu_selesai_reschedule,
                    
                    COALESCE(j.tanggal_reschedule, j.tanggal) AS tanggal_efektif,
                    COALESCE(j.waktu_mulai_reschedule, j.waktu_mulai) AS waktu_mulai_efektif,
                    COALESCE(j.waktu_selesai_reschedule, j.waktu_selesai) AS waktu_selesai_efektif,
                    
                    j.type_pertemuan,
                    ap.status_kehadiran, ap.check_in_at,
                    ap.latitude, ap.longitude, ap.location_accuracy,
                    ap.status, ap.created_at, ap.updated_at
                FROM absensi_peserta ap
                INNER JOIN jadwal_kelas j
                    ON j.id_jadwal = ap.id_jadwal
                LEFT JOIN paketkelas pk
                    ON pk.id_paketkelas = j.id_paketkelas
                   AND pk.status = 1
                LEFT JOIN kelompok_belajar kb
                    ON kb.id_kelompok = j.id_kelompok
                   AND kb.status = 1
                LEFT JOIN booster bs
                    ON bs.id_booster = j.id_booster
                   AND bs.status = 1
                INNER JOIN users u
                    ON u.id_user = ap.id_peserta
                WHERE ap.id_absensi_peserta = :id_absensi
                  AND ap.status = 1
                  AND j.id_mentor = :id_mentor
                  AND j.status = 1
                  AND (pk.id_paketkelas IS NOT NULL OR kb.id_kelompok IS NOT NULL OR bs.id_booster IS NOT NULL)
                  AND u.status = 1
            """), {
                "id_absensi": id_absensi,
                "id_mentor": id_mentor
            }).mappings().fetchone()

            return serialize_value(result) if result else None

    except SQLAlchemyError as e:
        print(f"[get_absensi_peserta_by_id_mentor] Error: {e}")
        return None


def update_absensi_peserta_by_mentor(payload):
    engine = get_connection()

    try:
        with engine.begin() as conn:
            result = conn.execute(text("""
                UPDATE absensi_peserta ap
                SET
                    status_kehadiran = :status_kehadiran,
                    updated_at = :now
                FROM jadwal_kelas j
                WHERE ap.id_absensi_peserta = :id_absensi_peserta
                  AND ap.id_jadwal = j.id_jadwal
                  AND ap.status = 1
                  AND j.id_mentor = :id_mentor
                  AND j.status = 1
                RETURNING ap.id_absensi_peserta
            """), {
                **payload,
                "now": get_wib()
            }).scalar()

        # Dibaca setelah commit: koneksi lain masih melihat nilai lama sebelum commit
        if not result:
            return None

        return get_absensi_peserta_by_id_mentor(
            result,
            payload["id_mentor"]
        )

    except SQLAlchemyError as e:
        print(f"[update_absensi_peserta_by_mentor] Error: {e}")
        return None


def delete_absensi_peserta_by_mentor(id_absensi, id_mentor):
    engine = get_connection()

    try:
        with engine.begin() as conn:
            result = conn.execute(text("""
                UPDATE absensi_peserta ap
                SET
                    status = 0,
                    updated_at = :now
                FROM jadwal_kelas j
                WHERE ap.id_absensi_peserta = :id_absensi
                  AND ap.id_jadwal = j.id_jadwal
                  AND ap.status = 1
                  AND j.id_mentor = :id_mentor
                  AND j.status = 1
                RETURNING ap.id_absensi_peserta
            """), {
                "id_absensi": id_absensi,
                "id_mentor": id_mentor,
                "now": get_wib()
            }).scalar()

            return result is not None

    except SQLAlchemyError as e:
        print(f"[delete_absensi_peserta_by_mentor] Error: {e}")
        return False



# ============================================================================ #
#                 #ANCHOR - ABSENSI PESERTA (BERDASARKAN JADWAL)               #
# ============================================================================ #

def get_jadwal_absensi_peserta(id_jadwal):
    engine = get_connection()

    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT
                    j.id_jadwal, j.id_paketkelas, pk.nama_kelas, j.id_kelompok, kb.nama_kelompok,
                    j.id_booster, bs.nama_booster, j.id_mentor, u.nama AS nama_mentor, j.topik, j.catatan,
                    j.tanggal, j.waktu_mulai, j.waktu_selesai,
                    j.tanggal_reschedule, j.waktu_mulai_reschedule, j.waktu_selesai_reschedule,
                    COALESCE(j.tanggal_reschedule, j.tanggal) AS tanggal_efektif,
                    COALESCE(j.waktu_mulai_reschedule, j.waktu_mulai) AS waktu_mulai_efektif,
                    COALESCE(j.waktu_selesai_reschedule, j.waktu_selesai) AS waktu_selesai_efektif,
                    j.type_pertemuan, j.status
                FROM jadwal_kelas j
                LEFT JOIN paketkelas pk
                    ON pk.id_paketkelas = j.id_paketkelas
                   AND pk.status = 1
                LEFT JOIN kelompok_belajar kb
                    ON kb.id_kelompok = j.id_kelompok
                   AND kb.status = 1
                LEFT JOIN booster bs
                    ON bs.id_booster = j.id_booster
                   AND bs.status = 1
                INNER JOIN users u
                    ON u.id_user = j.id_mentor
                WHERE j.id_jadwal = :id_jadwal
                  AND j.status = 1
                  AND (pk.id_paketkelas IS NOT NULL OR kb.id_kelompok IS NOT NULL OR bs.id_booster IS NOT NULL)
                  AND u.status = 1
            """), {
                "id_jadwal": id_jadwal
            }).mappings().fetchone()

            return serialize_value(result) if result else None

    except SQLAlchemyError as e:
        print(f"[get_jadwal_absensi_peserta] Error: {e}")
        return None


def get_jadwal_absensi_peserta_by_mentor(id_jadwal, id_mentor):
    engine = get_connection()

    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT
                    j.id_jadwal, j.id_paketkelas, pk.nama_kelas, j.id_kelompok, kb.nama_kelompok,
                    j.id_booster, bs.nama_booster, j.id_mentor, u.nama AS nama_mentor, j.topik, j.catatan,
                    j.tanggal, j.waktu_mulai, j.waktu_selesai,
                    j.tanggal_reschedule, j.waktu_mulai_reschedule, j.waktu_selesai_reschedule,
                    COALESCE(j.tanggal_reschedule, j.tanggal) AS tanggal_efektif,
                    COALESCE(j.waktu_mulai_reschedule, j.waktu_mulai) AS waktu_mulai_efektif,
                    COALESCE(j.waktu_selesai_reschedule, j.waktu_selesai) AS waktu_selesai_efektif,
                    j.type_pertemuan, j.status
                FROM jadwal_kelas j
                LEFT JOIN paketkelas pk
                    ON pk.id_paketkelas = j.id_paketkelas
                   AND pk.status = 1
                LEFT JOIN kelompok_belajar kb
                    ON kb.id_kelompok = j.id_kelompok
                   AND kb.status = 1
                LEFT JOIN booster bs
                    ON bs.id_booster = j.id_booster
                   AND bs.status = 1
                INNER JOIN users u
                    ON u.id_user = j.id_mentor
                WHERE j.id_jadwal = :id_jadwal
                  AND j.id_mentor = :id_mentor
                  AND j.status = 1
                  AND (pk.id_paketkelas IS NOT NULL OR kb.id_kelompok IS NOT NULL OR bs.id_booster IS NOT NULL)
                  AND u.status = 1
            """), {
                "id_jadwal": id_jadwal,
                "id_mentor": id_mentor
            }).mappings().fetchone()

            return serialize_value(result) if result else None

    except SQLAlchemyError as e:
        print(f"[get_jadwal_absensi_peserta_by_mentor] Error: {e}")
        return None


def get_absensi_peserta_by_jadwal(id_jadwal):
    engine = get_connection()

    try:
        with engine.connect() as conn:
            # ==========================================
            # Roster mengikuti target jadwal:
            # kelas -> pesertakelas, kelompok -> anggota kelompok
            # ==========================================

            result = conn.execute(text(f"""
                {ROSTER_JADWAL_CTE}
                SELECT
                    u.id_user AS id_peserta, u.nama, u.nickname,
                    pk.id_paketkelas, pk.nama_kelas,
                    kb.id_kelompok, kb.nama_kelompok,
                    j.id_jadwal,
                    COALESCE(ap.status_kehadiran, 'ALPHA') AS status_kehadiran,
                    ap.id_absensi_peserta, ap.check_in_at,
                    ap.latitude, ap.longitude, ap.location_accuracy,
                    CASE
                        WHEN ap.id_absensi_peserta IS NULL THEN FALSE
                        ELSE TRUE
                    END AS sudah_absen
                FROM roster r
                INNER JOIN jadwal_kelas j
                    ON j.id_jadwal = :id_jadwal
                LEFT JOIN paketkelas pk
                    ON pk.id_paketkelas = j.id_paketkelas
                LEFT JOIN kelompok_belajar kb
                    ON kb.id_kelompok = j.id_kelompok
                INNER JOIN users u
                    ON u.id_user = r.id_peserta
                   AND u.role = 'peserta'
                   AND u.status = 1
                LEFT JOIN absensi_peserta ap
                    ON ap.id_jadwal = j.id_jadwal
                   AND ap.id_peserta = u.id_user
                   AND ap.status = 1
                ORDER BY u.nama ASC
            """), {
                "id_jadwal": id_jadwal
            }).mappings().fetchall()

            return [
                serialize_value(row)
                for row in result
            ]

    except SQLAlchemyError as e:
        print(f"[get_absensi_peserta_by_jadwal] Error: {e}")
        return []


def get_absensi_by_jadwal(id_jadwal):
    engine = get_connection()

    try:
        with engine.connect() as conn:

            jadwal = conn.execute(text("""
                SELECT
                    j.id_jadwal, j.id_paketkelas, pk.nama_kelas, j.id_kelompok, kb.nama_kelompok,
                    j.id_mentor, um.nama AS nama_mentor, um.nickname AS nickname_mentor,
                    j.topik, j.catatan, j.tanggal, j.waktu_mulai, j.waktu_selesai,
                    j.tanggal_reschedule, j.waktu_mulai_reschedule, j.waktu_selesai_reschedule,
                    
                    COALESCE(j.tanggal_reschedule, j.tanggal) AS tanggal_efektif,
                    COALESCE(j.waktu_mulai_reschedule, j.waktu_mulai) AS waktu_mulai_efektif,
                    COALESCE(j.waktu_selesai_reschedule, j.waktu_selesai) AS waktu_selesai_efektif,
                    j.type_pertemuan, j.status
                    
                FROM jadwal_kelas j
                LEFT JOIN paketkelas pk
                    ON pk.id_paketkelas = j.id_paketkelas
                   AND pk.status = 1
                LEFT JOIN kelompok_belajar kb
                    ON kb.id_kelompok = j.id_kelompok
                   AND kb.status = 1
                INNER JOIN users um
                    ON um.id_user = j.id_mentor
                   AND um.status = 1
                WHERE j.id_jadwal = :id_jadwal
                  AND j.status = 1
                  AND (pk.id_paketkelas IS NOT NULL OR kb.id_kelompok IS NOT NULL)
            """), {
                "id_jadwal": id_jadwal
            }).mappings().fetchone()

            if not jadwal:
                return None

            mentor = conn.execute(text("""
                SELECT
                    am.id_absensi_mentor, am.id_mentor, u.nama AS nama_mentor, u.nickname AS nickname_mentor,
                    am.check_in_at, am.check_in_latitude, am.check_in_longitude, am.check_in_accuracy, am.evidence_checkin_url,
                    am.check_out_at, am.check_out_latitude, am.check_out_longitude, am.check_out_accuracy, am.evidence_checkout_url,
                    am.status, am.created_at, am.updated_at
                FROM absensi_mentor am
                INNER JOIN users u
                    ON u.id_user = am.id_mentor
                   AND u.status = 1
                WHERE am.id_jadwal = :id_jadwal
                  AND am.status = 1
            """), {
                "id_jadwal": id_jadwal
            }).mappings().fetchone()

            peserta = conn.execute(text(f"""
                {ROSTER_JADWAL_CTE}
                SELECT
                    u.id_user AS id_peserta, u.nama AS nama_peserta, u.nickname AS nickname_peserta,
                    ap.id_absensi_peserta, ap.status_kehadiran, ap.check_in_at, ap.latitude, ap.longitude, ap.location_accuracy, ap.status
                FROM roster r
                INNER JOIN users u
                    ON u.id_user = r.id_peserta
                   AND u.role = 'peserta'
                   AND u.status = 1
                LEFT JOIN absensi_peserta ap
                    ON ap.id_peserta = r.id_peserta
                   AND ap.id_jadwal = :id_jadwal
                   AND ap.status = 1
                ORDER BY u.nama ASC
            """), {
                "id_jadwal": id_jadwal
            }).mappings().fetchall()

            peserta_data = []

            for row in peserta:
                data = dict(row)

                if data["id_absensi_peserta"] is None:
                    data["status_kehadiran"] = "BELUM ABSEN"

                peserta_data.append(
                    serialize_value(data)
                )

            return {
                "jadwal": serialize_value(jadwal),
                "mentor": serialize_value(mentor),
                "peserta": peserta_data
            }

    except SQLAlchemyError as e:
        print(f"[get_absensi_by_jadwal] Error: {e}")
        return None



# ============================================================================ #
#                       #ANCHOR - ABSENSI PESERTA (MANUAL)                     #
# ============================================================================ #

def get_jadwal_for_manual_attendance(id_jadwal, id_mentor):
    engine = get_connection()

    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT
                    j.id_jadwal, j.id_paketkelas, j.id_kelompok, j.id_mentor, j.topik, j.catatan,
                    j.tanggal, j.waktu_mulai, j.waktu_selesai,
                    j.tanggal_reschedule, j.waktu_mulai_reschedule, j.waktu_selesai_reschedule,
                    j.type_pertemuan
                FROM jadwal_kelas j
                WHERE j.id_jadwal = :id_jadwal
                  AND j.id_mentor = :id_mentor
                  AND j.status = 1
            """), {
                "id_jadwal": id_jadwal,
                "id_mentor": id_mentor
            }).mappings().fetchone()

            return serialize_value(result) if result else None

    except SQLAlchemyError as e:
        print(f"[get_jadwal_for_manual_attendance] Error: {e}")
        return None


def get_peserta_for_manual_attendance(id_peserta, id_paketkelas):
    engine = get_connection()

    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT
                    u.id_user, u.nama, u.nickname
                FROM pesertakelas pks
                INNER JOIN users u
                    ON u.id_user = pks.id_user
                WHERE pks.id_user = :id_peserta
                  AND pks.id_paketkelas = :id_paketkelas
                  AND pks.status = 1
                  AND u.role = 'peserta'
                  AND u.status = 1
            """), {
                "id_peserta": id_peserta,
                "id_paketkelas": id_paketkelas
            }).mappings().fetchone()

            return serialize_value(result) if result else None

    except SQLAlchemyError as e:
        print(f"[get_peserta_for_manual_attendance] Error: {e}")
        return None


def get_absensi_peserta_by_jadwal_peserta(id_jadwal, id_peserta):
    engine = get_connection()

    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT
                    id_absensi_peserta, id_jadwal, id_peserta,
                    status_kehadiran, status
                FROM absensi_peserta
                WHERE id_jadwal = :id_jadwal
                  AND id_peserta = :id_peserta
                  AND status = 1
            """), {
                "id_jadwal": id_jadwal,
                "id_peserta": id_peserta
            }).mappings().fetchone()

            return serialize_value(result) if result else None

    except SQLAlchemyError as e:
        print(f"[get_absensi_peserta_by_jadwal_peserta] Error: {e}")
        return None


def insert_absensi_peserta_manual(payload):
    engine = get_connection()

    try:
        with engine.begin() as conn:
            result = conn.execute(text("""
                INSERT INTO absensi_peserta (
                    id_jadwal, id_peserta, status_kehadiran, status, created_at, updated_at
                )
                VALUES (
                    :id_jadwal, :id_peserta, :status_kehadiran, 1, :now, :now
                )
                RETURNING id_absensi_peserta
            """), {
                **payload,
                "now": get_wib()
            }).scalar()

        # Dibaca setelah commit: koneksi lain belum melihat baris yang belum di-commit
        if not result:
            return None

        return get_absensi_peserta_by_id(result)

    except SQLAlchemyError as e:
        print(f"[insert_absensi_peserta_manual] Error: {e}")
        return None



# ============================================================================ #
#                     #ANCHOR - PESERTA (BERDASARKAN KELAS)                    #
# ============================================================================ #

def get_peserta_by_mentor(id_mentor, id_paketkelas):
    engine = get_connection()

    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT
                    u.id_user AS id_peserta, u.nama, u.email
                FROM mentorkelas mk
                INNER JOIN paketkelas pk
                    ON pk.id_paketkelas = mk.id_paketkelas
                INNER JOIN pesertakelas pks
                    ON pks.id_paketkelas = pk.id_paketkelas
                INNER JOIN users u
                    ON u.id_user = pks.id_user
                WHERE mk.id_user = :id_mentor
                  AND mk.id_paketkelas = :id_paketkelas
                  AND mk.status = 1
                  AND pk.status = 1
                  AND pks.status = 1
                  AND u.role = 'peserta'
                  AND u.status = 1
                ORDER BY u.nama ASC
            """), {
                "id_mentor": id_mentor,
                "id_paketkelas": id_paketkelas
            }).mappings().fetchall()

            return [
                serialize_value(row)
                for row in result
            ]

    except SQLAlchemyError as e:
        print(f"[get_peserta_by_mentor] Error: {e}")
        return []



# ============================================================================ #
#                  #ANCHOR - PESERTA BERDASARKAN ROSTER JADWAL                 #
# ============================================================================ #

def get_peserta_roster_jadwal(id_jadwal, id_peserta):
    """Cek peserta termasuk roster jadwal (berlaku untuk jadwal kelas maupun kelompok)"""

    engine = get_connection()

    try:
        with engine.connect() as conn:
            result = conn.execute(text(f"""
                {ROSTER_JADWAL_CTE}
                SELECT u.id_user, u.nama, u.nickname
                FROM roster r
                INNER JOIN users u
                    ON u.id_user = r.id_peserta
                   AND u.role = 'peserta'
                   AND u.status = 1
                WHERE r.id_peserta = :id_peserta
            """), {
                "id_jadwal": id_jadwal,
                "id_peserta": id_peserta
            }).mappings().fetchone()

            return serialize_value(result) if result else None

    except SQLAlchemyError as e:
        print(f"[get_peserta_roster_jadwal] Error: {e}")
        return None



# ============================================================================ #
#                       #ANCHOR - ABSENSI PESERTA (CHECK-IN)                   #
# ============================================================================ #

def get_jadwal_for_peserta_checkin(id_jadwal, id_peserta):
    """
    Data yang dibutuhkan untuk check-in mandiri peserta.
    Hanya mengembalikan jadwal jika peserta termasuk roster jadwal tsb.
    """

    engine = get_connection()

    try:
        with engine.connect() as conn:
            result = conn.execute(text(f"""
                {ROSTER_JADWAL_CTE}
                SELECT
                    j.id_jadwal, j.id_paketkelas, j.id_kelompok, j.id_mentor, j.type_pertemuan,

                    COALESCE(j.tanggal_reschedule, j.tanggal) AS tanggal_efektif,
                    COALESCE(j.waktu_mulai_reschedule, j.waktu_mulai) AS waktu_mulai_efektif,
                    COALESCE(j.waktu_selesai_reschedule, j.waktu_selesai) AS waktu_selesai_efektif,

                    (COALESCE(j.tanggal_reschedule, j.tanggal) = :today) AS is_hari_ini,

                    am.id_absensi_mentor,
                    am.check_in_at AS mentor_check_in_at,
                    am.check_out_at AS mentor_check_out_at,
                    am.check_in_latitude AS mentor_latitude,
                    am.check_in_longitude AS mentor_longitude,
                    am.check_in_accuracy AS mentor_accuracy,

                    ap.id_absensi_peserta
                FROM jadwal_kelas j
                LEFT JOIN absensi_mentor am
                    ON am.id_jadwal = j.id_jadwal
                   AND am.status = 1
                LEFT JOIN absensi_peserta ap
                    ON ap.id_jadwal = j.id_jadwal
                   AND ap.id_peserta = :id_peserta
                   AND ap.status = 1
                WHERE j.id_jadwal = :id_jadwal
                  AND j.status = 1
                  AND EXISTS (
                      SELECT 1 FROM roster r WHERE r.id_peserta = :id_peserta
                  )
            """), {
                "id_jadwal": id_jadwal,
                "id_peserta": id_peserta,
                "today": get_wib().date()
            }).mappings().fetchone()

            return serialize_value(result) if result else None

    except SQLAlchemyError as e:
        print(f"[get_jadwal_for_peserta_checkin] Error: {e}")
        return None


def insert_absensi_peserta_checkin(payload):
    engine = get_connection()

    try:
        with engine.begin() as conn:
            result = conn.execute(text("""
                INSERT INTO absensi_peserta (
                    id_jadwal, id_peserta, status_kehadiran, check_in_at,
                    latitude, longitude, location_accuracy, status, created_at, updated_at
                )
                VALUES (
                    :id_jadwal, :id_peserta, 'HADIR', :now,
                    :latitude, :longitude, :accuracy, 1, :now, :now
                )
                RETURNING id_absensi_peserta
            """), {
                **payload,
                "now": get_wib()
            }).scalar()

        # Dibaca setelah commit: koneksi lain belum melihat baris yang belum di-commit
        if not result:
            return None

        return get_absensi_peserta_by_id(result)

    except SQLAlchemyError as e:
        print(f"[insert_absensi_peserta_checkin] Error: {e}")
        return None



# ============================================================================ #
#              #ANCHOR - ABSENSI MENTOR GROUP V2 (PER SLOT JADWAL)             #
# ============================================================================ #
# 1 group = mentor + type_pertemuan + tanggal + jam mulai + jam selesai efektif.
# Tidak mempengaruhi query/endpoint absensi yang lama.

_ABSENSI_GROUP_TGL = "COALESCE(j.tanggal_reschedule, j.tanggal)"
_ABSENSI_GROUP_MULAI = "COALESCE(j.waktu_mulai_reschedule, j.waktu_mulai)"
_ABSENSI_GROUP_SELESAI = "COALESCE(j.waktu_selesai_reschedule, j.waktu_selesai)"


def _build_absensi_groups(rows):
    """Kelompokkan baris absensi mentor per slot. Data jadwal & mentor ada di level
    group; `classes` berisi kelas/kelompok + status check-in/out masing-masing."""
    grouped = {}

    for row in rows:
        item = serialize_value(row)
        key = (
            item["id_mentor"],
            item["type_pertemuan"],
            item["tanggal"],
            item["waktu_mulai"],
            item["waktu_selesai"],
        )

        if key not in grouped:
            grouped[key] = {
                "id_jadwal": item["id_jadwal"],
                "id_mentor": item["id_mentor"],
                "nama_mentor": item["nama_mentor"],
                "nickname_mentor": item["nickname_mentor"],
                "type_pertemuan": item["type_pertemuan"],
                "topik": item["topik"],
                "catatan": item["catatan"],
                "tanggal": item["tanggal"],
                "waktu_mulai": item["waktu_mulai"],
                "waktu_selesai": item["waktu_selesai"],
                "check_in_at": None,
                "check_out_at": None,
                "count": 0,
                "count_check_in": 0,
                "count_check_out": 0,
                "classes": [],
            }

        group = grouped[key]

        if item["id_jadwal"] < group["id_jadwal"]:
            group["id_jadwal"] = item["id_jadwal"]

        group["classes"].append({
            "id_jadwal": item["id_jadwal"],
            "id_absensi_mentor": item["id_absensi_mentor"],
            "id_paketkelas": item["id_paketkelas"],
            "nama_kelas": item["nama_kelas"],
            "id_kelompok": item["id_kelompok"],
            "nama_kelompok": item["nama_kelompok"],
            "id_mentorship": item["id_mentorship"],
            "nama_mentorship": item["nama_mentorship"],
            "id_booster": item["id_booster"],
            "nama_booster": item["nama_booster"],
            "check_in_at": item["check_in_at"],
            "check_out_at": item["check_out_at"],
        })

        group["count"] += 1

        if item["check_in_at"]:
            group["count_check_in"] += 1
            if not group["check_in_at"] or item["check_in_at"] < group["check_in_at"]:
                group["check_in_at"] = item["check_in_at"]

        if item["check_out_at"]:
            group["count_check_out"] += 1
            if not group["check_out_at"] or item["check_out_at"] > group["check_out_at"]:
                group["check_out_at"] = item["check_out_at"]

    groups = list(grouped.values())

    # check_out_at group hanya terisi jika semua kelas sudah check-out
    for group in groups:
        if group["count_check_out"] < group["count"]:
            group["check_out_at"] = None

    return groups


def get_group_absensi_mentor_v2(tanggal=None, type_pertemuan=None, search=None, id_jadwal=None):
    """Daftar absensi mentor yang sudah di-group per slot jadwal.
    id_jadwal diisi -> hanya group yang berisi jadwal tsb (untuk detail)."""
    engine = get_connection()

    try:
        with engine.connect() as conn:
            where_clause = """
                WHERE am.status = 1
                  AND (
                      pk.id_paketkelas IS NOT NULL
                      OR kb.id_kelompok IS NOT NULL
                      OR ms.id_mentorship IS NOT NULL
                      OR bs.id_booster IS NOT NULL
                  )
            """
            params = {}

            if tanggal is not None:
                where_clause += f" AND {_ABSENSI_GROUP_TGL} = :tanggal"
                params["tanggal"] = tanggal

            if type_pertemuan:
                where_clause += " AND j.type_pertemuan = :type_pertemuan"
                params["type_pertemuan"] = type_pertemuan

            if id_jadwal is not None:
                where_clause += f"""
                    AND (am.id_mentor, j.type_pertemuan, {_ABSENSI_GROUP_TGL},
                         {_ABSENSI_GROUP_MULAI}, {_ABSENSI_GROUP_SELESAI}) = (
                        SELECT
                            am2.id_mentor, j2.type_pertemuan,
                            COALESCE(j2.tanggal_reschedule, j2.tanggal),
                            COALESCE(j2.waktu_mulai_reschedule, j2.waktu_mulai),
                            COALESCE(j2.waktu_selesai_reschedule, j2.waktu_selesai)
                        FROM absensi_mentor am2
                        INNER JOIN jadwal_kelas j2
                            ON j2.id_jadwal = am2.id_jadwal
                           AND j2.status = 1
                        WHERE am2.id_jadwal = :id_jadwal
                          AND am2.status = 1
                        LIMIT 1
                    )
                """
                params["id_jadwal"] = id_jadwal

            group_filter = ""
            if search and search.strip():
                # Group tampil jika salah satu kelas/kelompok/mentor/topik cocok;
                # isi group tetap lengkap.
                group_filter = f"""
                    AND (am.id_mentor, j.type_pertemuan, {_ABSENSI_GROUP_TGL},
                         {_ABSENSI_GROUP_MULAI}, {_ABSENSI_GROUP_SELESAI}) IN (
                        SELECT
                            am3.id_mentor, j3.type_pertemuan,
                            COALESCE(j3.tanggal_reschedule, j3.tanggal),
                            COALESCE(j3.waktu_mulai_reschedule, j3.waktu_mulai),
                            COALESCE(j3.waktu_selesai_reschedule, j3.waktu_selesai)
                        FROM absensi_mentor am3
                        INNER JOIN jadwal_kelas j3
                            ON j3.id_jadwal = am3.id_jadwal
                           AND j3.status = 1
                        LEFT JOIN paketkelas pk3 ON pk3.id_paketkelas = j3.id_paketkelas
                        LEFT JOIN kelompok_belajar kb3 ON kb3.id_kelompok = j3.id_kelompok
                        LEFT JOIN mentorship ms3 ON ms3.id_mentorship = j3.id_mentorship
                        LEFT JOIN booster bs3 ON bs3.id_booster = j3.id_booster
                        LEFT JOIN users u3 ON u3.id_user = am3.id_mentor
                        WHERE am3.status = 1
                          AND (
                              pk3.nama_kelas ILIKE :search
                              OR kb3.nama_kelompok ILIKE :search
                              OR ms3.nama_mentorship ILIKE :search
                              OR bs3.nama_booster ILIKE :search
                              OR u3.nama ILIKE :search
                              OR u3.nickname ILIKE :search
                              OR j3.topik ILIKE :search
                          )
                    )
                """
                params["search"] = f"%{search.strip()}%"

            result = conn.execute(text(f"""
                SELECT
                    am.id_absensi_mentor, am.id_jadwal,
                    j.id_paketkelas, pk.nama_kelas,
                    j.id_kelompok, kb.nama_kelompok,
                    j.id_mentorship, ms.nama_mentorship,
                    j.id_booster, bs.nama_booster,
                    am.id_mentor, u.nama AS nama_mentor, u.nickname AS nickname_mentor,
                    j.topik, j.catatan,
                    {_ABSENSI_GROUP_TGL} AS tanggal,
                    {_ABSENSI_GROUP_MULAI} AS waktu_mulai,
                    {_ABSENSI_GROUP_SELESAI} AS waktu_selesai,
                    j.type_pertemuan,
                    am.check_in_at, am.check_out_at
                FROM absensi_mentor am
                INNER JOIN jadwal_kelas j
                    ON j.id_jadwal = am.id_jadwal
                   AND j.status = 1
                LEFT JOIN paketkelas pk
                    ON pk.id_paketkelas = j.id_paketkelas
                   AND pk.status = 1
                LEFT JOIN kelompok_belajar kb
                    ON kb.id_kelompok = j.id_kelompok
                   AND kb.status = 1
                LEFT JOIN mentorship ms
                    ON ms.id_mentorship = j.id_mentorship
                   AND ms.status = 1
                LEFT JOIN booster bs
                    ON bs.id_booster = j.id_booster
                   AND bs.status = 1
                INNER JOIN users u
                    ON u.id_user = am.id_mentor
                   AND u.status = 1
                {where_clause}
                {group_filter}
                ORDER BY
                    {_ABSENSI_GROUP_TGL} DESC,
                    {_ABSENSI_GROUP_MULAI} DESC,
                    {_ABSENSI_GROUP_SELESAI} DESC,
                    am.id_mentor ASC,
                    j.type_pertemuan ASC,
                    COALESCE(pk.nama_kelas, kb.nama_kelompok, ms.nama_mentorship, bs.nama_booster) ASC,
                    am.id_jadwal ASC
            """), params).mappings().fetchall()

            return _build_absensi_groups(result)

    except SQLAlchemyError as e:
        print(f"[get_group_absensi_mentor_v2] Error: {e}")
        raise


def checkout_group_absensi_mentor_v2(id_jadwal, jam_check_out, now):
    """Check-out manual oleh admin untuk SEMUA absensi mentor dalam 1 group
    (slot yang sama dengan `id_jadwal`) yang sudah check-in tapi belum check-out.

    Tanggal check-out mengikuti tanggal check-in masing-masing absensi.
    Semua berhasil atau tidak sama sekali (1 transaksi).

    Return (result, error):
      - result: {"id_absensi_mentor": [...], "total": n}
      - error : (kode, data) -> "NOT_FOUND" | "NOTHING_TO_CHECKOUT"
                | "BEFORE_CHECK_IN" | "AFTER_NOW"
    """
    engine = get_connection()

    try:
        with engine.begin() as conn:
            rows = conn.execute(text(f"""
                WITH ref AS (
                    SELECT
                        am.id_mentor,
                        j.type_pertemuan AS tipe,
                        {_ABSENSI_GROUP_TGL} AS tgl,
                        {_ABSENSI_GROUP_MULAI} AS mulai,
                        {_ABSENSI_GROUP_SELESAI} AS selesai
                    FROM absensi_mentor am
                    INNER JOIN jadwal_kelas j
                        ON j.id_jadwal = am.id_jadwal
                       AND j.status = 1
                    WHERE am.id_jadwal = :id_jadwal
                      AND am.status = 1
                    LIMIT 1
                )
                SELECT am.id_absensi_mentor, am.id_jadwal, am.check_in_at, am.check_out_at
                FROM absensi_mentor am
                INNER JOIN jadwal_kelas j
                    ON j.id_jadwal = am.id_jadwal
                   AND j.status = 1
                INNER JOIN ref g
                    ON am.id_mentor = g.id_mentor
                   AND j.type_pertemuan = g.tipe
                   AND {_ABSENSI_GROUP_TGL} = g.tgl
                   AND {_ABSENSI_GROUP_MULAI} = g.mulai
                   AND {_ABSENSI_GROUP_SELESAI} = g.selesai
                WHERE am.status = 1
                ORDER BY am.id_absensi_mentor ASC
                FOR UPDATE OF am
            """), {"id_jadwal": id_jadwal}).mappings().fetchall()

            if not rows:
                return None, ("NOT_FOUND", None)

            pending = [
                row for row in rows
                if row["check_in_at"] is not None and row["check_out_at"] is None
            ]

            if not pending:
                return None, ("NOTHING_TO_CHECKOUT", None)

            updates = []
            for row in pending:
                check_out_at = datetime.combine(row["check_in_at"].date(), jam_check_out)

                if check_out_at <= row["check_in_at"]:
                    return None, ("BEFORE_CHECK_IN", {
                        "id_jadwal": row["id_jadwal"],
                        "check_in_at": row["check_in_at"].strftime("%Y-%m-%d %H:%M:%S"),
                    })

                if check_out_at > now:
                    return None, ("AFTER_NOW", None)

                updates.append({
                    "id_absensi": row["id_absensi_mentor"],
                    "check_out_at": check_out_at,
                    "now": now,
                })

            for payload in updates:
                conn.execute(text("""
                    UPDATE absensi_mentor
                    SET
                        check_out_at = :check_out_at,
                        updated_at = :now
                    WHERE id_absensi_mentor = :id_absensi
                      AND status = 1
                      AND check_in_at IS NOT NULL
                      AND check_out_at IS NULL
                """), payload)

            return {
                "id_absensi_mentor": [p["id_absensi"] for p in updates],
                "total": len(updates),
            }, None

    except SQLAlchemyError as e:
        print(f"[checkout_group_absensi_mentor_v2] Error: {e}")
        raise



# ============================================================================ #
#        #ANCHOR - DETAIL ABSENSI PER JADWAL V2 (termasuk kelas private)        #
# ============================================================================ #
# Salinan get_absensi_by_jadwal + dukungan kelas private. Query lama tidak diubah.

ROSTER_JADWAL_V2_CTE = ROSTER_JADWAL_CTE.rstrip().rstrip(")") + """

        UNION

        SELECT ms.id_peserta
        FROM jadwal_kelas jr
        INNER JOIN mentorship ms
            ON ms.id_mentorship = jr.id_mentorship
           AND ms.status = 1
        WHERE jr.id_jadwal = :id_jadwal
          AND jr.status = 1
    )
"""


def get_absensi_by_jadwal_v2(id_jadwal):
    engine = get_connection()

    try:
        with engine.connect() as conn:

            jadwal = conn.execute(text("""
                SELECT
                    j.id_jadwal, j.id_paketkelas, pk.nama_kelas, j.id_kelompok, kb.nama_kelompok,
                    j.id_mentorship, ms.nama_mentorship,
                    j.id_booster, bs.nama_booster,
                    CASE
                        WHEN j.id_booster IS NOT NULL THEN 'BOOSTER'
                        WHEN j.id_mentorship IS NOT NULL THEN 'PRIVATE'
                        WHEN j.id_kelompok IS NOT NULL THEN 'KELOMPOK'
                        ELSE 'KELAS'
                    END AS target_type,
                    j.id_mentor, um.nama AS nama_mentor, um.nickname AS nickname_mentor,
                    j.topik, j.catatan, j.tanggal, j.waktu_mulai, j.waktu_selesai,
                    j.tanggal_reschedule, j.waktu_mulai_reschedule, j.waktu_selesai_reschedule,
                    COALESCE(j.tanggal_reschedule, j.tanggal) AS tanggal_efektif,
                    COALESCE(j.waktu_mulai_reschedule, j.waktu_mulai) AS waktu_mulai_efektif,
                    COALESCE(j.waktu_selesai_reschedule, j.waktu_selesai) AS waktu_selesai_efektif,
                    j.type_pertemuan, j.status
                FROM jadwal_kelas j
                LEFT JOIN paketkelas pk
                    ON pk.id_paketkelas = j.id_paketkelas
                   AND pk.status = 1
                LEFT JOIN kelompok_belajar kb
                    ON kb.id_kelompok = j.id_kelompok
                   AND kb.status = 1
                LEFT JOIN mentorship ms
                    ON ms.id_mentorship = j.id_mentorship
                   AND ms.status = 1
                LEFT JOIN booster bs
                    ON bs.id_booster = j.id_booster
                   AND bs.status = 1
                INNER JOIN users um
                    ON um.id_user = j.id_mentor
                   AND um.status = 1
                WHERE j.id_jadwal = :id_jadwal
                  AND j.status = 1
                  AND (
                      pk.id_paketkelas IS NOT NULL
                      OR kb.id_kelompok IS NOT NULL
                      OR ms.id_mentorship IS NOT NULL
                      OR bs.id_booster IS NOT NULL
                  )
            """), {"id_jadwal": id_jadwal}).mappings().fetchone()

            if not jadwal:
                return None

            mentor = conn.execute(text("""
                SELECT
                    am.id_absensi_mentor, am.id_mentor, u.nama AS nama_mentor, u.nickname AS nickname_mentor,
                    am.check_in_at, am.check_in_latitude, am.check_in_longitude, am.check_in_accuracy, am.evidence_checkin_url,
                    am.check_out_at, am.check_out_latitude, am.check_out_longitude, am.check_out_accuracy, am.evidence_checkout_url,
                    am.status, am.created_at, am.updated_at
                FROM absensi_mentor am
                INNER JOIN users u
                    ON u.id_user = am.id_mentor
                   AND u.status = 1
                WHERE am.id_jadwal = :id_jadwal
                  AND am.status = 1
            """), {"id_jadwal": id_jadwal}).mappings().fetchone()

            peserta = conn.execute(text(f"""
                {ROSTER_JADWAL_V2_CTE}
                SELECT
                    u.id_user AS id_peserta, u.nama AS nama_peserta, u.nickname AS nickname_peserta,
                    ap.id_absensi_peserta, ap.status_kehadiran, ap.check_in_at, ap.latitude, ap.longitude, ap.location_accuracy, ap.status
                FROM roster r
                INNER JOIN users u
                    ON u.id_user = r.id_peserta
                   AND u.role = 'peserta'
                   AND u.status = 1
                LEFT JOIN absensi_peserta ap
                    ON ap.id_peserta = r.id_peserta
                   AND ap.id_jadwal = :id_jadwal
                   AND ap.status = 1
                ORDER BY u.nama ASC
            """), {"id_jadwal": id_jadwal}).mappings().fetchall()

            peserta_data = []
            for row in peserta:
                data = dict(row)
                if data["id_absensi_peserta"] is None:
                    data["status_kehadiran"] = "BELUM ABSEN"
                peserta_data.append(serialize_value(data))

            return {
                "jadwal": serialize_value(jadwal),
                "mentor": serialize_value(mentor),
                "peserta": peserta_data
            }

    except SQLAlchemyError as e:
        print(f"[get_absensi_by_jadwal_v2] Error: {e}")
        raise


# ============================================================================ #
#                 #ANCHOR - REKAP ABSENSI PESERTA PER KELAS (WALI KELAS)       #
# ============================================================================ #
# Jadwal yang dihitung per peserta:
# - jadwal kelas      -> semua peserta aktif kelas tsb
# - jadwal kelompok   -> anggota aktif kelompok (kelompok se-batch dengan kelas), sejak tanggal bergabung
# - jadwal kelompok yang sudah punya catatan absen tetap dihitung, walau peserta sudah pindah kelompok
# Status tanpa catatan absen: lihat REKAP_KEHADIRAN_CTE.

REKAP_JADWAL_KOLOM = """
    j.id_jadwal, j.id_paketkelas, j.id_kelompok, j.id_mentor, j.type_pertemuan, j.topik,
    COALESCE(j.tanggal_reschedule, j.tanggal) AS tanggal_efektif,
    COALESCE(j.waktu_mulai_reschedule, j.waktu_mulai) AS waktu_mulai_efektif,
    COALESCE(j.waktu_selesai_reschedule, j.waktu_selesai) AS waktu_selesai_efektif,
    COALESCE(j.tanggal_reschedule, j.tanggal)
        + COALESCE(j.waktu_mulai_reschedule, j.waktu_mulai) AS mulai_efektif
"""

# shortcut: created_at = tanggal gabung pertama. Peserta yang keluar lalu kembali ke kelompok yang
# sama juga dihitung selama ia keluar; perlu tabel riwayat keanggotaan bila itu harus tepat.
REKAP_TARGET_KELOMPOK = """
                    SELECT p.id_user, j.id_jadwal
                    FROM peserta p
                    INNER JOIN kelompok_belajar_peserta kbp
                        ON kbp.id_peserta = p.id_user
                       AND kbp.status = 1
                    INNER JOIN jadwal j
                        ON j.id_kelompok = kbp.id_kelompok
                       AND j.tanggal_efektif >= CAST(kbp.created_at AS DATE)

                    UNION

                    SELECT p.id_user, j.id_jadwal
                    FROM peserta p
                    INNER JOIN absensi_peserta ap
                        ON ap.id_peserta = p.id_user
                       AND ap.status = 1
                    INNER JOIN jadwal j
                        ON j.id_jadwal = ap.id_jadwal
                       AND j.id_kelompok IS NOT NULL
"""

# target = pasangan (peserta, jadwal aktif) yang wajib dihadiri
REKAP_KELAS_CTE = f"""
                WITH jadwal AS (
                    SELECT {REKAP_JADWAL_KOLOM}
                    FROM jadwal_kelas j
                    LEFT JOIN kelompok_belajar kb
                        ON kb.id_kelompok = j.id_kelompok
                       AND kb.status = 1
                    WHERE j.status = 1
                      AND (
                          j.id_paketkelas = :id_target
                          OR kb.id_batch = (
                              SELECT id_batch FROM paketkelas WHERE id_paketkelas = :id_target
                          )
                      )
                ),
                peserta AS (
                    SELECT u.id_user, u.nama, u.nickname, u.no_hp, u.email, kel.id_kelompok, kel.nama_kelompok
                    FROM pesertakelas pks
                    INNER JOIN users u
                        ON u.id_user = pks.id_user
                       AND u.role = 'peserta'
                       AND u.status = 1
                    INNER JOIN paketkelas pk
                        ON pk.id_paketkelas = pks.id_paketkelas
                    LEFT JOIN LATERAL (
                        SELECT kb.id_kelompok, kb.nama_kelompok
                        FROM kelompok_belajar_peserta kbp
                        INNER JOIN kelompok_belajar kb
                            ON kb.id_kelompok = kbp.id_kelompok
                           AND kb.status = 1
                           AND kb.id_batch = pk.id_batch
                        WHERE kbp.id_peserta = u.id_user
                          AND kbp.status = 1
                        ORDER BY kbp.id_kelompok_peserta DESC
                        LIMIT 1
                    ) kel ON TRUE
                    WHERE pks.id_paketkelas = :id_target
                      AND pks.status = 1
                      AND (CAST(:id_peserta AS INTEGER) IS NULL OR u.id_user = CAST(:id_peserta AS INTEGER))
                ),
                target AS (
                    SELECT p.id_user, j.id_jadwal
                    FROM peserta p
                    INNER JOIN jadwal j
                        ON j.id_paketkelas = :id_target

                    UNION
                    {REKAP_TARGET_KELOMPOK}
                )
"""

REKAP_KELOMPOK_CTE = f"""
                WITH jadwal AS (
                    SELECT {REKAP_JADWAL_KOLOM}
                    FROM jadwal_kelas j
                    WHERE j.id_kelompok = :id_target
                      AND j.status = 1
                ),
                peserta AS (
                    SELECT DISTINCT
                        u.id_user, u.nama, u.nickname, u.no_hp, u.email, kb.id_kelompok, kb.nama_kelompok
                    FROM kelompok_belajar_peserta kbp
                    INNER JOIN kelompok_belajar kb
                        ON kb.id_kelompok = kbp.id_kelompok
                    INNER JOIN users u
                        ON u.id_user = kbp.id_peserta
                       AND u.role = 'peserta'
                       AND u.status = 1
                    WHERE kbp.id_kelompok = :id_target
                      AND kbp.status = 1
                      AND (CAST(:id_peserta AS INTEGER) IS NULL OR u.id_user = CAST(:id_peserta AS INTEGER))
                ),
                target AS (
                    {REKAP_TARGET_KELOMPOK}
                )
"""

# Status per (peserta, jadwal). Tanpa catatan absen:
# - belum dimulai                    -> BELUM
# - sudah dimulai, mentor check-in   -> ALPHA
# - sudah dimulai, mentor tidak      -> BELUM_DICATAT (tidak masuk persentase)
# Absensi susulan dihitung sesuai status_kehadiran-nya tanpa menunggu verifikasi (keputusan 2026-12-18).
REKAP_KEHADIRAN_CTE = """,
                kehadiran AS (
                    SELECT
                        t.id_user, j.*, ap.jenis_absensi,
                        (j.mulai_efektif <= :now) AS sudah_dimulai,
                        (am.id_jadwal IS NOT NULL) AS mentor_check_in,
                        CASE
                            WHEN ap.id_absensi_peserta IS NOT NULL THEN ap.status_kehadiran
                            WHEN j.mulai_efektif > :now THEN 'BELUM'
                            WHEN am.id_jadwal IS NOT NULL THEN 'ALPHA'
                            ELSE 'BELUM_DICATAT'
                        END AS status_kehadiran
                    FROM target t
                    INNER JOIN jadwal j
                        ON j.id_jadwal = t.id_jadwal
                    LEFT JOIN absensi_peserta ap
                        ON ap.id_jadwal = t.id_jadwal
                       AND ap.id_peserta = t.id_user
                       AND ap.status = 1
                    LEFT JOIN absensi_mentor am
                        ON am.id_jadwal = t.id_jadwal
                       AND am.status = 1
                       AND am.check_in_at IS NOT NULL
                    WHERE (
                          CAST(:bulan AS DATE) IS NULL
                          OR DATE_TRUNC('month', j.tanggal_efektif) = CAST(:bulan AS DATE)
                      )
                )
"""

# Semua bulan dalam periode batch (untuk dropdown filter bulan di FE)
REKAP_BULAN_SQL = """
                SELECT TO_CHAR(bln, 'YYYY-MM') AS bulan
                FROM {tabel} x
                INNER JOIN batch b
                    ON b.id_batch = x.id_batch
                CROSS JOIN LATERAL generate_series(
                    DATE_TRUNC('month', b.tanggal_mulai),
                    DATE_TRUNC('month', b.tanggal_selesai),
                    INTERVAL '1 month'
                ) AS bln
                WHERE x.{kolom} = :id_target
                ORDER BY bln
"""

REKAP_KELAS = (REKAP_KELAS_CTE, REKAP_BULAN_SQL.format(tabel="paketkelas", kolom="id_paketkelas"))
REKAP_KELOMPOK = (REKAP_KELOMPOK_CTE, REKAP_BULAN_SQL.format(tabel="kelompok_belajar", kolom="id_kelompok"))


def _query_rekap(sumber, select_sql, id_target, bulan=None, id_peserta=None):
    """sumber: REKAP_KELAS / REKAP_KELOMPOK. Return (daftar_bulan, rows)."""
    cte, bulan_sql = sumber
    engine = get_connection()

    try:
        with engine.connect() as conn:
            daftar_bulan = conn.execute(text(bulan_sql), {"id_target": id_target}).scalars().all()
            rows = conn.execute(text(cte + REKAP_KEHADIRAN_CTE + select_sql), {
                "id_target": id_target,
                "id_peserta": id_peserta,
                "bulan": bulan,
                "now": get_wib()
            }).mappings().fetchall()

            return daftar_bulan, rows

    except SQLAlchemyError as e:
        print(f"[_query_rekap] Error: {e}")
        raise


def _get_rekap_absensi(sumber, id_target, bulan):
    daftar_bulan, rows = _query_rekap(sumber, """
                SELECT
                    p.id_user AS id_peserta, p.nama, p.nickname, p.no_hp, p.email, p.id_kelompok, p.nama_kelompok,
                    k.type_pertemuan, k.status_kehadiran,
                    COUNT(k.id_user) AS jumlah
                FROM peserta p
                LEFT JOIN kehadiran k
                    ON k.id_user = p.id_user
                GROUP BY p.id_user, p.nama, p.nickname, p.no_hp, p.email, p.id_kelompok, p.nama_kelompok,
                    k.type_pertemuan, k.status_kehadiran
    """, id_target, bulan)

    return {"daftar_bulan": daftar_bulan, "peserta": build_rekap_peserta(rows)}


def get_rekap_absensi_kelas(id_paketkelas, bulan=None):
    return _get_rekap_absensi(REKAP_KELAS, id_paketkelas, bulan)


def get_rekap_absensi_kelompok(id_kelompok, bulan=None):
    """Aturan hitungan sama dengan get_rekap_absensi_kelas, untuk semua jadwal kelompok (semua mentor)."""
    return _get_rekap_absensi(REKAP_KELOMPOK, id_kelompok, bulan)


def _get_rekap_sesi(sumber, id_target, bulan):
    """Satu baris per jadwal; jumlahnya hanya peserta kelas / kelompok yang diminta."""
    daftar_bulan, rows = _query_rekap(sumber, """
                SELECT
                    k.id_jadwal, k.tanggal_efektif, k.waktu_mulai_efektif, k.waktu_selesai_efektif,
                    k.type_pertemuan, k.topik, k.id_mentor, um.nama AS nama_mentor,
                    k.id_paketkelas, pk.nama_kelas, k.id_kelompok, kb.nama_kelompok,
                    k.sudah_dimulai, k.mentor_check_in,
                    COUNT(*) AS total_peserta,
                    COUNT(*) FILTER (WHERE k.status_kehadiran = 'HADIR') AS hadir,
                    COUNT(*) FILTER (WHERE k.status_kehadiran = 'IZIN') AS izin,
                    COUNT(*) FILTER (WHERE k.status_kehadiran = 'SAKIT') AS sakit,
                    COUNT(*) FILTER (WHERE k.status_kehadiran = 'ALPHA') AS alpha,
                    COUNT(*) FILTER (WHERE k.status_kehadiran = 'BELUM_DICATAT') AS belum_dicatat
                FROM kehadiran k
                LEFT JOIN users um
                    ON um.id_user = k.id_mentor
                LEFT JOIN paketkelas pk
                    ON pk.id_paketkelas = k.id_paketkelas
                LEFT JOIN kelompok_belajar kb
                    ON kb.id_kelompok = k.id_kelompok
                GROUP BY k.id_jadwal, k.tanggal_efektif, k.waktu_mulai_efektif, k.waktu_selesai_efektif,
                    k.type_pertemuan, k.topik, k.id_mentor, um.nama, k.id_paketkelas, pk.nama_kelas,
                    k.id_kelompok, kb.nama_kelompok, k.sudah_dimulai, k.mentor_check_in
                ORDER BY k.tanggal_efektif, k.waktu_mulai_efektif, k.id_jadwal
    """, id_target, bulan)

    return {"daftar_bulan": daftar_bulan, "sesi": [serialize_value(row) for row in rows]}


def get_rekap_sesi_kelas(id_paketkelas, bulan=None):
    return _get_rekap_sesi(REKAP_KELAS, id_paketkelas, bulan)


def get_rekap_sesi_kelompok(id_kelompok, bulan=None):
    return _get_rekap_sesi(REKAP_KELOMPOK, id_kelompok, bulan)


SESI_PESERTA_KOLOM = (
    "id_jadwal", "tanggal_efektif", "waktu_mulai_efektif", "waktu_selesai_efektif", "type_pertemuan", "topik",
    "id_mentor", "nama_mentor", "id_paketkelas", "nama_kelas", "id_kelompok", "nama_kelompok",
    "mentor_check_in", "status_kehadiran", "jenis_absensi"
)


def _get_riwayat_peserta(sumber, id_target, id_peserta, bulan):
    """Semua jadwal satu peserta + rekapnya; None bila bukan peserta aktif di kelas / kelompok itu."""
    daftar_bulan, rows = _query_rekap(sumber, """
                SELECT
                    p.id_user AS id_peserta, p.nama, p.nickname, p.no_hp, p.email,
                    p.id_kelompok AS id_kelompok_peserta, p.nama_kelompok AS nama_kelompok_peserta,
                    k.id_jadwal, k.tanggal_efektif, k.waktu_mulai_efektif, k.waktu_selesai_efektif,
                    k.type_pertemuan, k.topik, k.id_mentor, um.nama AS nama_mentor,
                    k.id_paketkelas, pk.nama_kelas, k.id_kelompok, kb.nama_kelompok,
                    k.mentor_check_in, k.status_kehadiran, k.jenis_absensi
                FROM peserta p
                LEFT JOIN kehadiran k
                    ON k.id_user = p.id_user
                LEFT JOIN users um
                    ON um.id_user = k.id_mentor
                LEFT JOIN paketkelas pk
                    ON pk.id_paketkelas = k.id_paketkelas
                LEFT JOIN kelompok_belajar kb
                    ON kb.id_kelompok = k.id_kelompok
                ORDER BY k.tanggal_efektif, k.waktu_mulai_efektif, k.id_jadwal
    """, id_target, bulan, id_peserta)

    if not rows:
        return None

    rekap = build_rekap_peserta([{
        **row,
        "id_kelompok": row["id_kelompok_peserta"],
        "nama_kelompok": row["nama_kelompok_peserta"],
        "jumlah": 1
    } for row in rows])[0]

    return {
        "daftar_bulan": daftar_bulan,
        "peserta": rekap,
        # Peserta tanpa jadwal tetap punya satu baris dengan id_jadwal kosong
        "sesi": [
            serialize_value({key: row[key] for key in SESI_PESERTA_KOLOM})
            for row in rows if row["id_jadwal"] is not None
        ]
    }


def get_riwayat_peserta_kelas(id_paketkelas, id_peserta, bulan=None):
    return _get_riwayat_peserta(REKAP_KELAS, id_paketkelas, id_peserta, bulan)


def get_riwayat_peserta_kelompok(id_kelompok, id_peserta, bulan=None):
    return _get_riwayat_peserta(REKAP_KELOMPOK, id_kelompok, id_peserta, bulan)


def get_info_kelas_rekap(id_paketkelas):
    """Info kelas, wali kelas, dan periode batch untuk header export rekap"""
    engine = get_connection()

    try:
        with engine.connect() as conn:
            row = conn.execute(text("""
                SELECT
                    pk.id_paketkelas, pk.nama_kelas,
                    u.nama AS nama_wali_kelas,
                    b.nama_batch, b.tanggal_mulai, b.tanggal_selesai
                FROM paketkelas pk
                INNER JOIN batch b
                    ON b.id_batch = pk.id_batch
                LEFT JOIN users u
                    ON u.id_user = pk.id_user
                WHERE pk.id_paketkelas = :id_paketkelas
            """), {"id_paketkelas": id_paketkelas}).mappings().fetchone()

            return dict(row) if row else None

    except SQLAlchemyError as e:
        print(f"[get_info_kelas_rekap] Error: {e}")
        raise


def ringkasan_rekap_kelas(peserta):
    total_hadir = sum(row["hadir"] for row in peserta)

    return {
        "total_peserta": len(peserta),
        "persentase_hadir_kelas": persen(total_hadir, sum(row["terlaksana"] for row in peserta)),
        "persentase_keseluruhan_kelas": persen(total_hadir, sum(row["total_pertemuan"] for row in peserta))
    }


def persen(bagian, total):
    return round(bagian * 100 / total, 2) if total else 0


def hitung_rekap(counter):
    """
    total_pertemuan = semua jadwal periode, terlaksana = yang sudah dimulai dan ada catatannya.
    belum_dicatat = sudah dimulai, tetapi mentor tidak check-in dan peserta tidak punya catatan.
    persentase_hadir dari terlaksana, persentase_keseluruhan dari total_pertemuan.
    """
    counter = dict(counter)
    belum = counter.pop("belum")
    belum_dicatat = counter.pop("belum_dicatat")
    terlaksana = sum(counter.values())
    total = terlaksana + belum_dicatat + belum

    return {
        "total_pertemuan": total,
        "terlaksana": terlaksana,
        "belum_terlaksana": belum,
        "belum_dicatat": belum_dicatat,
        **counter,
        "persentase_hadir": persen(counter["hadir"], terlaksana),
        "persentase_keseluruhan": persen(counter["hadir"], total)
    }


def format_nama(nama):
    """'MUH  IKHSAN' -> 'Muh Ikhsan', "qori'atul" -> "Qori'atul", 'a.saskia' -> 'A.Saskia'"""
    if not nama:
        return nama

    # Huruf awal kata = tidak didahului huruf/angka/apostrof (beda dari str.title())
    return re.sub(r"(?<![\w'])[a-z]", lambda m: m.group(0).upper(), " ".join(nama.split()).lower())


def format_no_hp(no_hp):
    """
    Rapikan ke format 08xx: '8123' / '628123' / '+62 812-3' -> '08123'.
    Nomor rusak (mis. '0895324+11' sisa format Excel) dikembalikan apa adanya.
    """
    if not no_hp:
        return no_hp

    bersih = re.sub(r"[\s\-\u2010-\u2015().\u200e\u202a-\u202e]", "", no_hp)

    if not re.fullmatch(r"\+?\d+", bersih):
        return no_hp.strip()

    angka = bersih.lstrip("+")

    if angka.startswith("62"):
        return "0" + angka[2:]

    if angka.startswith("8"):
        return "0" + angka

    return angka


STATUS_REKAP = ("hadir", "izin", "sakit", "alpha", "belum_dicatat", "belum")


def build_rekap_peserta(rows):
    """Baris (peserta, tipe, status, jumlah) -> rekap per peserta, dipecah ONLINE / OFFLINE."""
    peserta = {}

    for row in rows:
        item = peserta.setdefault(row["id_peserta"], {
            "id_peserta": row["id_peserta"],
            "nama": format_nama(row["nama"]),
            "nickname": row["nickname"],
            "no_hp": format_no_hp(row["no_hp"]),
            "email": row["email"],
            "id_kelompok": row["id_kelompok"],
            "nama_kelompok": row["nama_kelompok"],
            "ONLINE": dict.fromkeys(STATUS_REKAP, 0),
            "OFFLINE": dict.fromkeys(STATUS_REKAP, 0),
        })

        # Peserta tanpa jadwal sama sekali tetap muncul dengan angka 0
        if row["type_pertemuan"] in ("ONLINE", "OFFLINE"):
            item[row["type_pertemuan"]][row["status_kehadiran"].lower()] += row["jumlah"]

    result = []
    for item in peserta.values():
        online, offline = item.pop("ONLINE"), item.pop("OFFLINE")
        semua = {key: online[key] + offline[key] for key in online}
        result.append({
            **item,
            **hitung_rekap(semua),
            "online": hitung_rekap(online),
            "offline": hitung_rekap(offline)
        })

    # Urutkan ulang setelah nama dirapikan (ORDER BY di SQL peka huruf besar/kecil)
    return sorted(result, key=lambda item: ((item["nama"] or "").casefold(), item["id_peserta"]))


# ============================================================================ #
#                 #ANCHOR - REKAP ABSENSI PESERTA PER KELOMPOK                 #
# ============================================================================ #

def get_kelompok_rekap(id_mentor, id_kelompok):
    """Info kelompok bila mentor punya jadwal aktif di sana; selain itu None"""
    engine = get_connection()

    try:
        with engine.connect() as conn:
            row = conn.execute(text("""
                SELECT kb.id_kelompok, kb.nama_kelompok, b.nama_batch
                FROM kelompok_belajar kb
                LEFT JOIN batch b
                    ON b.id_batch = kb.id_batch
                WHERE kb.id_kelompok = :id_kelompok
                  AND kb.status = 1
                  AND EXISTS (
                      SELECT 1
                      FROM jadwal_kelas j
                      WHERE j.id_kelompok = kb.id_kelompok
                        AND j.id_mentor = :id_mentor
                        AND j.status = 1
                  )
            """), {"id_kelompok": id_kelompok, "id_mentor": id_mentor}).mappings().fetchone()

            return dict(row) if row else None

    except SQLAlchemyError as e:
        print(f"[get_kelompok_rekap] Error: {e}")
        raise
