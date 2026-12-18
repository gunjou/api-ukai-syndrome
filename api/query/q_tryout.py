from datetime import datetime, timedelta
import uuid
import json
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from ..utils.helper import enrich_datetime_fields, normalize_access_datetime, serialize_datetime_uuid, serialize_row, serialize_value, split_datetime_fields
from ..utils.config import get_connection, get_wita
from .q_absensi import format_no_hp


"""#=== query helper ===#"""
def is_valid_batch(id_batch: int):
    engine = get_connection()
    with engine.connect() as conn:
        result = conn.execute(text("SELECT 1 FROM batch WHERE id_batch = :id"), {"id": id_batch}).mappings().fetchone()
        return result is not None

def is_valid_paketkelas(id_paketkelas: int):
    engine = get_connection()
    with engine.connect() as conn:
        result = conn.execute(text("SELECT 1 FROM paketkelas WHERE id_paketkelas = :id"), {"id": id_paketkelas}).mappings().fetchone()
        return result is not None


# ============================================================
# TUNGGAKAN HELPER
# ============================================================

def is_valid_user_in_paketkelas(id_user: int, id_paketkelas: int):
    """
    Cek apakah peserta terdaftar pada paket kelas tertentu.
    """

    engine = get_connection()

    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT 1
                FROM pesertakelas ps
                JOIN paketkelas pk
                    ON pk.id_paketkelas = ps.id_paketkelas
                WHERE
                    ps.id_user = :id_user
                    AND ps.id_paketkelas = :id_paketkelas
                    AND ps.status = 1
                    AND pk.status = 1
                LIMIT 1
            """), {
                "id_user": id_user,
                "id_paketkelas": id_paketkelas
            }).first()

            return result is not None

    except SQLAlchemyError as e:
        print(f"[ERROR is_valid_user_in_paketkelas] {e}")
        return False


"""#=== basic CRUD ===#"""
def get_tryout_list_by_user(id_user: int, role: str):
    engine = get_connection()
    try:
        with engine.connect() as conn:
            if role == 'peserta':
                result = conn.execute(text("""
                    SELECT t.*, tp.id_paketkelas, pk.nama_kelas
                    FROM tryout t
                    JOIN to_paketkelas tp ON tp.id_tryout = t.id_tryout
                    JOIN paketkelas pk ON pk.id_paketkelas = tp.id_paketkelas
                    JOIN pesertakelas pu ON tp.id_paketkelas = pu.id_paketkelas
                    WHERE pu.id_user = :id_user AND t.status = 1 AND pk.status = 1 AND pu.status = 1
                    ORDER BY t.created_at DESC
                """), {"id_user": id_user}).mappings().fetchall()
            elif role == 'mentor':
                result = conn.execute(text("""
                    SELECT t.*, tp.id_paketkelas, pk.nama_kelas
                    FROM tryout t
                    JOIN to_paketkelas tp ON tp.id_tryout = t.id_tryout
                    JOIN paketkelas pk ON pk.id_paketkelas = tp.id_paketkelas
                    JOIN mentorkelas pm ON tp.id_paketkelas = pm.id_paketkelas
                    WHERE pm.id_user = :id_user AND t.status = 1 AND pk.status = 1 AND tp.status = 1
                    ORDER BY t.created_at DESC
                """), {"id_user": id_user}).mappings().fetchall()

                # Tryout dari semua booster aktif: semua mentor bisa mengajar di booster (query kelas di atas tidak diubah)
                booster_rows = conn.execute(text("""
                    SELECT t.*, NULL AS id_paketkelas, NULL AS nama_kelas, bs.id_booster, bs.nama_booster
                    FROM tryout t
                    JOIN booster_tryout bt ON bt.id_tryout = t.id_tryout AND bt.status = 1
                    JOIN booster bs ON bs.id_booster = bt.id_booster AND bs.status = 1
                    WHERE t.status = 1
                """), {"id_user": id_user}).mappings().fetchall()

                if booster_rows:
                    # sort stabil: urutan baris kelas yang lama tetap terjaga
                    result = sorted(list(result) + list(booster_rows), key=lambda r: r["created_at"], reverse=True)
            else:
                return []
            
            processed = []
            for row in result:
                row_dict = dict(row)  # RowMapping → dict
                # ⬅️ PECAH DATETIME SEBELUM SERIALIZE
                enrich_datetime_fields(row_dict, "access_start_at")
                enrich_datetime_fields(row_dict, "access_end_at")
                processed.append(serialize_row(row_dict))
            return processed
    except SQLAlchemyError as e:
        print(f"[ERROR get_tryout_list_by_user] {e}")
        return []
    
def get_tryout_by_id(id_tryout: int):
    engine = get_connection()
    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT * FROM tryout
                WHERE id_tryout = :id_tryout AND status = 1
            """), {"id_tryout": id_tryout}).mappings().fetchone()
            
            return result  # Kembalikan data tryout jika ditemukan, atau None jika tidak
    except SQLAlchemyError as e:
        print(f"[ERROR get_tryout_by_id] {e}")
        return None


def get_tryout_dropdown_admin():
    engine = get_connection()

    try:
        with engine.connect() as conn:

            result = conn.execute(text("""
                SELECT
                    id_tryout,
                    judul
                FROM tryout
                WHERE status = 1
                ORDER BY judul ASC
            """)).mappings().all()

            return {"data": [dict(row) for row in result]}

    except SQLAlchemyError as e:
        print(f"[ERROR get_tryout_dropdown_admin] {e}")
        return None


def get_tryout_list_admin(page=1, limit=20, search=None):
    engine = get_connection()
    offset = (page - 1) * limit

    try:
        with engine.connect() as conn:

            base_query = """
                FROM tryout t
                WHERE t.status = 1
            """

            params = {}

            # 🔍 SEARCH
            if search:
                base_query += " AND t.judul ILIKE :search"
                params["search"] = f"%{search}%"

            # 🔹 DATA QUERY
            data_query = text(f"""
                SELECT 
                    t.*,

                    (
                        SELECT COUNT(*)
                        FROM to_paketkelas tp
                        WHERE tp.id_tryout = t.id_tryout
                          AND tp.status = 1
                    ) AS total_kelas,
                    
                    (
                        SELECT COUNT(*)
                        FROM soaltryout s
                        WHERE s.id_tryout = t.id_tryout
                        AND s.status = 1
                        AND s.jawaban_benar IS NULL
                    ) AS unanswered_count

                {base_query}
                ORDER BY t.created_at DESC
                LIMIT :limit OFFSET :offset
            """)

            params.update({
                "limit": limit,
                "offset": offset
            })

            result = conn.execute(data_query, params).mappings().fetchall()

            processed = []
            for row in result:
                row_dict = dict(row)

                enrich_datetime_fields(row_dict, "access_start_at")
                enrich_datetime_fields(row_dict, "access_end_at")

                row_dict["total_kelas"] = int(row_dict["total_kelas"])
                row_dict["unanswered_count"] = int(row_dict["unanswered_count"])
                row_dict["has_unanswered"] = row_dict["unanswered_count"] > 0

                processed.append(serialize_row(row_dict))

            # 🔹 COUNT QUERY
            count_query = text(f"""
                SELECT COUNT(t.id_tryout)
                {base_query}
            """)

            total = conn.execute(count_query, params).scalar()

            return {
                "data": processed,
                "total": total,
                "page": page,
                "limit": limit
            }

    except SQLAlchemyError as e:
        print(f"[ERROR get_tryout_list_admin] {e}")
        return None
    
def get_paketkelas_by_tryout(id_tryout):
    engine = get_connection()

    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT 
                    pk.id_paketkelas,
                    pk.nama_kelas,
                    b.id_batch,
                    b.nama_batch
                FROM to_paketkelas tp
                JOIN paketkelas pk 
                    ON pk.id_paketkelas = tp.id_paketkelas 
                   AND pk.status = 1
                JOIN batch b 
                    ON b.id_batch = pk.id_batch 
                   AND b.status = 1
                WHERE tp.id_tryout = :id_tryout
                  AND tp.status = 1
            """), {"id_tryout": id_tryout}).mappings().fetchall()

            return [dict(row) for row in result]

    except SQLAlchemyError as e:
        print(f"[ERROR get_paketkelas_by_tryout] {e}")
        return []

def insert_new_tryout(payload):
    engine = get_connection()
    try:
        start_at = normalize_access_datetime(
            payload.get("access_start_date"),
            payload.get("access_start_time"),
            is_end=False
        )

        end_at = normalize_access_datetime(
            payload.get("access_end_date"),
            payload.get("access_end_time"),
            is_end=True
        )

        # Validasi logis
        if start_at and end_at and start_at >= end_at:
            raise ValueError("Waktu mulai tidak boleh melebihi atau sama dengan waktu akhir")

        with engine.begin() as conn:
            q = text("""
                INSERT INTO tryout (
                    judul, jumlah_soal, durasi, max_attempt, status, visibility, access_start_at, 
                    access_end_at, created_at, updated_at
                )
                VALUES ( 
                :judul, :jumlah_soal, :durasi, :max_attempt, 1, 'hold', :access_start_at, :access_end_at, :now, :now
                )
                RETURNING id_tryout
            """)

            result = conn.execute(q, {
                "judul": payload["judul"],
                "jumlah_soal": payload["jumlah_soal"],
                "durasi": payload["durasi"],
                "max_attempt": payload["max_attempt"],
                "access_start_at": start_at,
                "access_end_at": end_at,
                "now": get_wita()  # tetap WIB
            })

            return result.scalar()

    except ValueError as ve:
        print(f"[VALIDATION insert_new_tryout] {ve}")
        return None
    except SQLAlchemyError as e:
        print(f"[ERROR insert_new_tryout] {e}")
        return None

# def assign_tryout_to_classes(id_tryout: int, id_batch: int = None, id_paketkelas_list: list = None):
#     engine = get_connection()
#     try:
#         with engine.begin() as conn:
#             kelas_list = []

#             if id_batch:
#                 result = conn.execute(text("""
#                     SELECT id_paketkelas FROM paketkelas
#                     WHERE id_batch = :id_batch AND status = 1
#                 """), {"id_batch": id_batch}).mappings().fetchall()
#                 kelas_list.extend([row["id_paketkelas"] for row in result])

#             if id_paketkelas_list:
#                 kelas_list.extend(id_paketkelas_list)

#             # Hilangkan duplikat
#             kelas_list = list(set(kelas_list))

#             if not kelas_list:
#                 return False

#             for id_paketkelas in kelas_list:
#                 conn.execute(text("""
#                     INSERT INTO to_paketkelas (id_tryout, id_paketkelas, status, created_at, updated_at)
#                     VALUES (:id_tryout, :id_paketkelas, 1, :now, :now)
#                     ON CONFLICT (id_tryout, id_paketkelas) DO NOTHING
#                 """), {
#                     "id_tryout": id_tryout,
#                     "id_paketkelas": id_paketkelas,
#                     "now": get_wita()
#                 })

#         return True
#     except SQLAlchemyError as e:
#         print(f"[ERROR assign_tryout_to_classes] {e}")
#         return False

def assign_tryout_to_classes(id_tryout: int, id_batch: int = None, id_paketkelas_list: list = None):
    
    engine = get_connection()

    try:
        with engine.begin() as conn:
            now = get_wita()

            # ==================================================
            # 1. Tentukan kelas yang akan AKTIF
            # ==================================================

            if id_paketkelas_list is not None:
                # Payload id_paketkelas diberikan.
                #
                # Bisa:
                # [235] -> hanya 235 yang aktif
                # []    -> tidak ada yang aktif
                kelas_list = list(set(id_paketkelas_list))

            elif id_batch:
                # id_paketkelas TIDAK diberikan.
                # Artinya assign ke semua kelas aktif dalam batch.
                result = conn.execute(text("""
                    SELECT id_paketkelas
                    FROM paketkelas
                    WHERE id_batch = :id_batch
                      AND status = 1
                """), {
                    "id_batch": id_batch
                }).mappings().fetchall()

                kelas_list = [
                    row["id_paketkelas"]
                    for row in result
                ]

            else:
                kelas_list = []

            # ==================================================
            # 2. NONAKTIFKAN SEMUA ASSIGNMENT LAMA
            # ==================================================

            conn.execute(text("""
                UPDATE to_paketkelas
                SET
                    status = 0,
                    updated_at = :now
                WHERE id_tryout = :id_tryout
                  AND status = 1
            """), {
                "id_tryout": id_tryout,
                "now": now
            })

            # ==================================================
            # 3. AKTIFKAN ASSIGNMENT BARU
            # ==================================================

            for id_paketkelas in kelas_list:

                conn.execute(text("""
                    INSERT INTO to_paketkelas (
                        id_tryout, id_paketkelas, status, created_at, updated_at
                    )
                    VALUES (
                        :id_tryout, :id_paketkelas, 1, :now, :now
                    )
                    ON CONFLICT (id_tryout, id_paketkelas)
                    DO UPDATE SET
                        status = 1,
                        updated_at = :now
                """), {
                    "id_tryout": id_tryout,
                    "id_paketkelas": id_paketkelas,
                    "now": now
                })

            return True

    except SQLAlchemyError as e:
        print(f"[ERROR assign_tryout_to_classes] {e}")
        return False
    
def update_tryout(id_tryout, payload):
    engine = get_connection()
    try:
        with engine.begin() as conn:
            # 1️⃣ Ambil data lama
            old = conn.execute(
                text("""
                    SELECT access_start_at, access_end_at
                    FROM tryout
                    WHERE id_tryout = :id_tryout AND status = 1
                """),
                {"id_tryout": id_tryout}
            ).mappings().fetchone()

            if not old:
                return {"success": False, "message": "Tryout tidak ditemukan"}

            fields = []
            params = {
                "id_tryout": id_tryout,
                "updated_at": get_wita()
            }

            # 2️⃣ Field standar
            for key in ["judul", "jumlah_soal", "durasi", "max_attempt", "visibility"]:
                if payload.get(key) is not None:
                    fields.append(f"{key} = :{key}")
                    params[key] = payload[key]

            # 3️⃣ Ambil tanggal lama
            old_start_date = old["access_start_at"].date() if old["access_start_at"] else None
            old_end_date = old["access_end_at"].date() if old["access_end_at"] else None

            # 4️⃣ START TIME
            if payload.get("access_start_date") or payload.get("access_start_time"):
                start_date = payload.get("access_start_date")
                start_time = payload.get("access_start_time")

                if not start_date and old_start_date:
                    start_date = old_start_date.strftime("%Y-%m-%d")

                start_at = normalize_access_datetime(start_date, start_time, is_end=False)
                fields.append("access_start_at = :access_start_at")
                params["access_start_at"] = start_at

            # 5️⃣ END TIME
            if payload.get("access_end_date") or payload.get("access_end_time"):
                end_date = payload.get("access_end_date")
                end_time = payload.get("access_end_time")

                if not end_date and old_end_date:
                    end_date = old_end_date.strftime("%Y-%m-%d")

                end_at = normalize_access_datetime(end_date, end_time, is_end=True)
                fields.append("access_end_at = :access_end_at")
                params["access_end_at"] = end_at

            # 6️⃣ Validasi logis
            new_start = params.get("access_start_at", old["access_start_at"])
            new_end = params.get("access_end_at", old["access_end_at"])

            if new_start and new_end and new_start >= new_end:
                return {
                    "success": False,
                    "message": "Waktu mulai akses tidak boleh melebihi atau sama dengan waktu akhir"
                }

            if not fields:
                return {"success": False, "message": "Tidak ada data yang diubah"}

            # 7️⃣ Update
            q_update = text(f"""
                UPDATE tryout
                SET {', '.join(fields)}, updated_at = :updated_at
                WHERE id_tryout = :id_tryout
            """)
            conn.execute(q_update, params)

            return {"success": True, "message": "Data tryout berhasil diperbarui"}

    except SQLAlchemyError as e:
        print(f"[ERROR update_tryout] {e}")
        return {"success": False, "message": "Terjadi kesalahan pada database"}
    
def soft_delete_tryout(id_tryout: int):
    engine = get_connection()
    try:
        with engine.begin() as conn:
            # Update status menjadi 0 (soft delete)
            result = conn.execute(text("""
                UPDATE tryout
                SET status = 0, updated_at = :now
                WHERE id_tryout = :id_tryout AND status = 1
            """), {"id_tryout": id_tryout, "now": get_wita()})
            
            # Jika ada baris yang terupdate, berarti berhasil
            if result.rowcount > 0:
                return True
            else:
                return False
    except SQLAlchemyError as e:
        print(f"[ERROR soft_delete_tryout] {e}")
        return False

def update_tryout_visibility(id_tryout: int, visibility: str):
    engine = get_connection()
    try:
        with engine.begin() as conn:
            # Cek apakah tryout ada
            q_check = text("SELECT id_tryout FROM tryout WHERE id_tryout = :id_tryout AND status = 1")
            exists = conn.execute(q_check, {"id_tryout": id_tryout}).fetchone()
            if not exists:
                return {"success": False, "message": "Tryout tidak ditemukan atau sudah dihapus"}

            # Update visibility
            q_update = text("""
                UPDATE tryout
                SET visibility = :visibility,
                    updated_at = :now
                WHERE id_tryout = :id_tryout
            """)
            conn.execute(q_update, {
                "id_tryout": id_tryout,
                "visibility": visibility,
                "now": get_wita()
            })

            return {"success": True, "message": f"Visibility tryout berhasil diubah menjadi '{visibility}'"}

    except SQLAlchemyError as e:
        print(f"[ERROR update_tryout_visibility] {e}")
        return {"success": False, "message": "Terjadi kesalahan pada database"}

"""#=== Mulai pengerjaan tryout ===#"""
def start_tryout_attempt(id_tryout: int, id_user: int):
    engine = get_connection()
    try:
        with engine.begin() as conn:

            # 1. Ambil info tryout
            tryout = conn.execute(text("""
                SELECT id_tryout, jumlah_soal, durasi, max_attempt
                FROM tryout
                WHERE id_tryout = :id_tryout AND status = 1
            """), {"id_tryout": id_tryout}).mappings().first()

            if not tryout:
                return None, "Tryout tidak ditemukan atau tidak aktif", 400

            # 2. Cek attempt terakhir (status aktif atau submitted)
            last_attempt = conn.execute(text("""
                SELECT *
                FROM hasiltryout
                WHERE id_tryout = :id_tryout AND id_user = :id_user AND status = 1
                ORDER BY id_hasiltryout DESC
                LIMIT 1
            """), {
                "id_tryout": id_tryout,
                "id_user": id_user
            }).mappings().first()

            # --- CASE A: Ada attempt ongoing ---
            if last_attempt and last_attempt["status_pengerjaan"] == "ongoing":

                now = get_wita()
                # Case A1: Sudah lewat end_time → forced submitted → buat baru
                end_time = last_attempt.get("end_time")
                # Jika end_time tidak ada / None → anggap belum diset, treat sebagai ongoing
                if end_time is None:
                    return serialize_datetime_uuid(last_attempt), "Melanjutkan attempt yang masih aktif.", 200
                # Jika waktu sekarang > end_time → expired
                if now > end_time:
                    # update menjadi submitted
                    submit_tryout_attempt(last_attempt["attempt_token"], id_user)
                    # conn.execute(text("""
                    #     UPDATE hasiltryout
                    #     SET status_pengerjaan = 'submitted', updated_at = NOW()
                    #     WHERE id_hasiltryout = :id_hasiltryout
                    # """), {"id_hasiltryout": last_attempt["id_hasiltryout"]})

                    # buat attempt baru
                    new_attempt, _ = _create_new_attempt(conn, tryout, id_tryout, id_user)
                    return new_attempt, "Attempt sebelumnya sudah lewat waktu. Membuat attempt baru.", 201

                # Case A2: Masih ongoing dan masih ada waktu → lanjutkan
                return serialize_datetime_uuid(last_attempt), "Melanjutkan attempt yang masih aktif.", 200

            # --- CASE B: Ada attempt namun status_pengerjaan=submitted → buat baru ---
            if last_attempt and last_attempt["status_pengerjaan"] == "submitted":
                new_attempt, _ = _create_new_attempt(conn, tryout, id_tryout, id_user)
                return new_attempt, "Attempt sebelumnya sudah disubmit. Membuat attempt baru.", 201

            # --- CASE C: Tidak ada attempt sama sekali → attempt baru ---
            new_attempt, _ = _create_new_attempt(conn, tryout, id_tryout, id_user)
            return new_attempt, "Memulai attempt pertama atau tidak ada attempt aktif.", 201

    except SQLAlchemyError as e:
        print(f"[ERROR start_tryout_attempt] {e}")
        return None, "Gagal memulai attempt", 500


# =================================================================
# Helper untuk membuat attempt baru
# =================================================================
def _create_new_attempt(conn, tryout, id_tryout, id_user):
    # Hitung attempt keberapa
    attempt_ke = conn.execute(text("""
        SELECT COUNT(*) + 1 AS next_attempt
        FROM hasiltryout
        WHERE id_tryout = :id_tryout AND id_user = :id_user AND status = 1
    """), {"id_tryout": id_tryout, "id_user": id_user}).scalar()

    if attempt_ke > tryout["max_attempt"]:
        return None, "Melebihi jumlah attempt yang diperbolehkan"

    # generate template jawaban_user
    jawaban_user = {
        f"soal_{i+1}": {"jawaban": None, "ragu": 0, "timestamp": None}
        for i in range(tryout["jumlah_soal"])
    }

    start_time = get_wita()
    end_time = start_time + timedelta(minutes=tryout["durasi"])
    attempt_token = str(uuid.uuid4())

    result = conn.execute(text("""
        INSERT INTO hasiltryout (
            id_tryout, id_user, attempt_token, attempt_ke,
            start_time, end_time, tanggal_pengerjaan, jawaban_user,
            status_pengerjaan, status, created_at, updated_at
        ) VALUES (
            :id_tryout, :id_user, :attempt_token, :attempt_ke,
            :start_time, :end_time, :now, :jawaban_user,
            'ongoing', 1, :now, :now
        )
        RETURNING id_hasiltryout, attempt_token, attempt_ke, start_time, end_time, jawaban_user
    """), {
        "id_tryout": id_tryout,
        "id_user": id_user,
        "attempt_token": attempt_token,
        "attempt_ke": attempt_ke,
        "start_time": start_time,
        "end_time": end_time,
        "jawaban_user": json.dumps(jawaban_user),
        "now": get_wita(),
    }).mappings().first()

    return serialize_datetime_uuid(result), None


    
def get_tryout_questions(id_tryout: int, id_user: int):
    engine = get_connection()
    try:
        with engine.begin() as conn:
            # 1. Validasi apakah tryout aktif
            tryout = conn.execute(text("""
                SELECT id_tryout, jumlah_soal
                FROM tryout
                WHERE id_tryout = :id_tryout AND status = 1
            """), {"id_tryout": id_tryout}).mappings().first()

            if not tryout:
                return None, "Tryout tidak ditemukan atau tidak aktif"

            # 2. Ambil daftar soal aktif berdasarkan nomor_urut
            questions = conn.execute(text("""
                SELECT id_soaltryout, nomor_urut, pertanyaan, 
                       pilihan_a, pilihan_b, pilihan_c, pilihan_d, pilihan_e
                FROM soaltryout
                WHERE id_tryout = :id_tryout AND status = 1
                ORDER BY nomor_urut ASC
                LIMIT :jumlah
            """), {
                "id_tryout": id_tryout,
                "jumlah": tryout["jumlah_soal"]
            }).mappings().all()

            if not questions:
                return None, "Soal tidak tersedia"

            # 3. Format data agar sederhana
            result = []
            for q in questions:
                result.append({
                    "id_soaltryout": q["id_soaltryout"],
                    "nomor_urut": q["nomor_urut"],
                    "pertanyaan": q["pertanyaan"],
                    "opsi": {
                        "A": q["pilihan_a"],
                        "B": q["pilihan_b"],
                        "C": q["pilihan_c"],
                        "D": q["pilihan_d"],
                        "E": q["pilihan_e"],
                    }
                })

            return result, None

    except SQLAlchemyError as e:
        print(f"[ERROR get_tryout_questions] {e}")
        return None, "Gagal mengambil soal"
    
def get_remaining_attempts(id_tryout: int, id_user: int):
    engine = get_connection()
    try:
        with engine.begin() as conn:
            # 1. Ambil data max_attempt dari tryout
            tryout = conn.execute(text("""
                SELECT id_tryout, COALESCE(max_attempt, 0) AS max_attempt
                FROM tryout
                WHERE id_tryout = :id_tryout AND status = 1
                LIMIT 1
            """), {"id_tryout": id_tryout}).mappings().first()

            if not tryout:
                return None, "Tryout tidak ditemukan atau tidak aktif"

            # 2. Hitung jumlah attempt user pada tryout ini
            total_attempt = conn.execute(text("""
                SELECT COUNT(*) AS total
                FROM hasiltryout
                WHERE id_tryout = :id_tryout 
                  AND id_user = :id_user
                  AND status = 1
            """), {
                "id_tryout": id_tryout,
                "id_user": id_user
            }).scalar()

            # 3. Hitung sisa attempt
            remaining = tryout["max_attempt"] - total_attempt
            if remaining < 0:
                remaining = 0

            result = {
                "id_tryout": tryout["id_tryout"],
                "max_attempt": tryout["max_attempt"],
                "total_attempt": total_attempt,
                "remaining_attempts": remaining
            }

            return result, None

    except SQLAlchemyError as e:
        print(f"[ERROR get_remaining_attempts] {e}")
        return None, "Gagal menghitung sisa attempt"
    
def get_attempt_detail(id_tryout: int, id_user: int, attempt_token: str):
    engine = get_connection()
    try:
        with engine.begin() as conn:
            # 1. Ambil attempt berdasarkan id_tryout + token
            attempt = conn.execute(text("""
                SELECT id_hasiltryout, id_tryout, id_user, attempt_token, attempt_ke,
                       start_time, end_time, status_pengerjaan
                FROM hasiltryout
                WHERE id_tryout = :id_tryout 
                  AND id_user = :id_user
                  AND attempt_token = :attempt_token
                  AND status = 1
                LIMIT 1
            """), {
                "id_tryout": id_tryout,
                "id_user": id_user,
                "attempt_token": attempt_token
            }).mappings().first()

            if not attempt:
                return None, "Attempt tidak ditemukan"

            # 2. Hitung waktu tersisa (menit)
            waktu_tersisa = 0
            if attempt["status_pengerjaan"] == "ongoing" and attempt["end_time"]:
                now = datetime.now()
                selisih = (attempt["end_time"] - now).total_seconds() // 60
                waktu_tersisa = max(int(selisih), 0)

            # 3. Format response sederhana
            result = {
                "id_hasiltryout": attempt["id_hasiltryout"],
                "id_tryout": attempt["id_tryout"],
                "id_user": attempt["id_user"],
                "attempt_token": str(attempt["attempt_token"]),
                "attempt_ke": attempt["attempt_ke"],
                "start_time": attempt["start_time"],
                "end_time": attempt["end_time"],
                "status_pengerjaan": attempt["status_pengerjaan"],
                "waktu_tersisa": waktu_tersisa
            }

            return serialize_datetime_uuid(result), None

    except SQLAlchemyError as e:
        print(f"[ERROR get_attempt_detail] {e}")
        return None, "Gagal mengambil detail attempt"

def save_tryout_answer(attempt_token: str, id_user: int, nomor_soal: int, jawaban: str = None, ragu: int = 0):
    """
    Update jawaban_user untuk sebuah attempt berdasarkan attempt_token.
    - nomor_soal: angka 1..N (1-based)
    - jawaban: nilai jawaban (misal "A" / "B" / "C" / "D" / "E" / string)
    - ragu: 0 atau 1
    - ts: datetime ketika menjawab; jika None => sekarang (get_wita())
    Returns: dict(updated_row) on success or (None, "message") on error
    """
    engine = get_connection()
    try:
        with engine.begin() as conn:
            # Ambil attempt sesuai token
            row = conn.execute(text("""
                SELECT id_hasiltryout, id_user, jawaban_user, status_pengerjaan, end_time, start_time
                FROM hasiltryout
                WHERE attempt_token = :attempt_token AND status = 1
                LIMIT 1
            """), {"attempt_token": attempt_token}).mappings().fetchone()

            if not row:
                return None, "Attempt tidak ditemukan"

            # Pastikan pemiliknya sama
            if int(row["id_user"]) != int(id_user):
                return None, "Token tidak valid untuk user ini"

            # Pastikan status pengerjaan ongoing
            if row["status_pengerjaan"] != "ongoing":
                return None, "Attempt bukan dalam status ongoing"

            now = get_wita()

            # Cek apakah sudah melewati end_time
            end_time = row["end_time"]
            if end_time is not None and now > end_time:
                # Bisa langsung set status ke 'time_up' atau 'submitted' sesuai kebijakan
                conn.execute(text("""
                    UPDATE hasiltryout
                    SET status_pengerjaan = 'time_up', updated_at = :now
                    WHERE id_hasiltryout = :id_hasiltryout
                """), {"now": now, "id_hasiltryout": row["id_hasiltryout"]})
                return None, "Waktu attempt telah habis"

            # Ambil JSON jawaban_user (bisa None atau JSON)
            jawaban_user = row["jawaban_user"] or {}
            # Pastikan jawaban_user adalah dict
            if isinstance(jawaban_user, str):
                try:
                    jawaban_user = json.loads(jawaban_user)
                except Exception:
                    jawaban_user = {}

            soal_key = f"soal_{int(nomor_soal)}"
            # Jika belum ada struktur soal_key, buat default
            if soal_key not in jawaban_user or not isinstance(jawaban_user[soal_key], dict):
                jawaban_user[soal_key] = {"jawaban": None, "ragu": 0, "timestamp": None}

            # Update nilai
            jawaban_user[soal_key]["jawaban"] = jawaban if jawaban is not None else jawaban_user[soal_key].get("jawaban")
            jawaban_user[soal_key]["ragu"] = int(ragu) if ragu is not None else jawaban_user[soal_key].get("ragu", 0)
            # Simpan timestamp dalam ISO format
            jawaban_user[soal_key]["timestamp"] = now.isoformat()

            # Tulis kembali ke DB
            conn.execute(text("""
                UPDATE hasiltryout
                SET jawaban_user = :jawaban_user, updated_at = :now
                WHERE id_hasiltryout = :id_hasiltryout
            """), {
                "jawaban_user": json.dumps(jawaban_user),
                "now": now,
                "id_hasiltryout": row["id_hasiltryout"]
            })

            # Kembalikan jawaban_user yang sudah diupdate
            # return jawaban_user, None
            return True, None

    except SQLAlchemyError as e:
        print(f"[save_tryout_answer] Error: {e}")
        return None, "Internal server error"

# query/q_tryout.py
def submit_tryout_attempt(attempt_token: str, id_user: int):
    """
    Submit sebuah attempt berdasarkan attempt_token.
    Mengembalikan dict hasil (nilai, benar, salah, kosong, ragu_ragu, total_soal, attempt_ke, id_hasiltryout)
    Aturan:
    - Validasi attempt ada dan status=1
    - Validasi owner id_user sama dengan row.id_user
    - Terlepas dari end_time, submit tetap diproses
    - Jika sudah submitted sebelumnya -> kembalikan error
    """
    engine = get_connection()
    try:
        with engine.begin() as conn:
            # 1) Ambil attempt
            row = conn.execute(text("""
                SELECT h.id_hasiltryout, h.id_tryout, h.id_user, h.jawaban_user, h.status_pengerjaan, h.attempt_ke
                FROM hasiltryout h
                WHERE h.attempt_token = :attempt_token AND h.status = 1
                LIMIT 1
            """), {"attempt_token": attempt_token}).mappings().fetchone()

            if not row:
                return None, "Attempt tidak ditemukan"

            if int(row["id_user"]) != int(id_user):
                return None, "Token tidak valid untuk user ini"

            if row["status_pengerjaan"] == "submitted":
                return None, "Attempt sudah disubmit sebelumnya"

            id_hasiltryout = row["id_hasiltryout"]
            id_tryout = row["id_tryout"]
            jawaban_user = row["jawaban_user"] or {}
            # jika disimpan sebagai string JSON, parse
            if isinstance(jawaban_user, str):
                try:
                    jawaban_user = json.loads(jawaban_user)
                except Exception:
                    jawaban_user = {}

            # 2) Ambil kunci jawaban untuk tryout ini
            soal_rows = conn.execute(text("""
                SELECT nomor_urut, jawaban_benar
                FROM soaltryout
                WHERE id_tryout = :id_tryout AND status = 1
                ORDER BY nomor_urut
            """), {"id_tryout": id_tryout}).mappings().fetchall()

            if not soal_rows:
                return None, "Soal tryout tidak ditemukan"

            total_soal = len(soal_rows)
            benar = 0
            salah = 0
            kosong = 0
            ragu_ragu = 0

            # 3) Loop dan hitung
            for soal in soal_rows:
                nomor = int(soal["nomor_urut"])
                kunci = (soal["jawaban_benar"] or "").strip()
                key = f"soal_{nomor}"
                user_ans_obj = jawaban_user.get(key) if isinstance(jawaban_user, dict) else None

                # Normalisasi jawaban user jika ada
                user_answer = None
                user_ragu = 0
                if isinstance(user_ans_obj, dict):
                    # struktur expected: {"jawaban":..., "ragu":0/1, "timestamp": ...}
                    user_answer = user_ans_obj.get("jawaban")
                    user_ragu = int(user_ans_obj.get("ragu", 0) or 0)
                else:
                    # jawaban_user mungkin disimpan sebagai {"soal_1": "A"} (simple) — handle fallback
                    user_answer = user_ans_obj
                    user_ragu = 0

                # Normalisasi string
                if user_answer is None or str(user_answer).strip() == "" or str(user_answer).lower() == "none":
                    kosong += 1
                else:
                    ua = str(user_answer).strip().upper()
                    kb = str(kunci).strip().upper()
                    if kb == "" or kb.lower() == "none":
                        # jika kunci kosong, anggap tidak ada soal (treat as kosong)
                        kosong += 1
                    elif ua == kb:
                        benar += 1
                    else:
                        salah += 1

                if user_ragu:
                    ragu_ragu += 1

            # 4) Hitung nilai (skala 0-100)
            nilai = 0.0
            if total_soal > 0:
                nilai = round((benar / total_soal) * 100, 2)

            now = get_wita()

            # 5) Update hasiltryout
            conn.execute(text("""
                UPDATE hasiltryout
                SET nilai = :nilai,
                    benar = :benar,
                    salah = :salah,
                    kosong = :kosong,
                    ragu_ragu = :ragu_ragu,
                    status_pengerjaan = 'submitted',
                    updated_at = :now
                WHERE id_hasiltryout = :id_hasiltryout
            """), {
                "nilai": nilai,
                "benar": benar,
                "salah": salah,
                "kosong": kosong,
                "ragu_ragu": ragu_ragu,
                "now": now,
                "id_hasiltryout": id_hasiltryout
            })

            # 6) Kembalikan ringkasan
            return {
                "id_hasiltryout": id_hasiltryout,
                "id_tryout": id_tryout,
                "attempt_ke": row["attempt_ke"],
                "total_soal": total_soal,
                "benar": benar,
                "salah": salah,
                "kosong": kosong,
                "ragu_ragu": ragu_ragu,
                "nilai": nilai
            }, None

    except SQLAlchemyError as e:
        print(f"[submit_tryout_attempt] Error: {e}")
        return None, "Internal server error"


# Sumber data tunggakan: kelas (default, SQL identik dengan sebelumnya) atau booster
_TUNGGAKAN_SUMBER = {
    "kelas": {
        "__TRYOUT_FROM__": "to_paketkelas tp",
        "__TRYOUT_WHERE__": "tp.id_paketkelas = :id_paketkelas",
        "__PESERTA__": """SELECT DISTINCT ps.id_user, u.nama, u.email, u.no_hp
                    FROM pesertakelas ps
                    JOIN users u ON u.id_user = ps.id_user AND u.status = 1
                    WHERE ps.id_paketkelas = :id_paketkelas
                      AND ps.status = 1""",
    },
    "booster": {
        "__TRYOUT_FROM__": "booster_tryout tp",
        "__TRYOUT_WHERE__": "tp.id_booster = :id_booster",
        "__PESERTA__": """SELECT DISTINCT bp.id_peserta AS id_user, u.nama, u.email, u.no_hp
                    FROM booster_peserta bp
                    JOIN users u ON u.id_user = bp.id_peserta AND u.status = 1
                    WHERE bp.id_booster = :id_booster
                      AND bp.status = 1""",
    },
}


def _tunggakan_sql(sql, sumber):
    for key, value in _TUNGGAKAN_SUMBER[sumber].items():
        sql = sql.replace(key, value)
    return text(sql)


def get_tunggakan_monitoring(id_paketkelas: int = None, id_user: int = None, id_booster: int = None):
    """
    Monitoring tunggakan soal tryout berdasarkan paket kelas.

    Tryout yang aksesnya belum dimulai tidak dihitung; yang sudah berakhir tetap dihitung.

    Jika id_user tidak diberikan:
        return summary seluruh peserta dalam kelas.

    Jika id_user diberikan:
        return detail satu peserta beserta breakdown tryout.
    """

    engine = get_connection()
    sumber = "booster" if id_booster is not None else "kelas"
    target = {"id_booster": id_booster} if id_booster is not None else {"id_paketkelas": id_paketkelas}
    now = get_wita()
    target["now"] = now

    try:
        with engine.connect() as conn:

            # DETAIL SATU PESERTA
            if id_user is not None:
                query = _tunggakan_sql("""
                    WITH tryout_soal AS (
                        SELECT t.id_tryout, t.judul, t.access_start_at, t.access_end_at,
                            COUNT(DISTINCT st.id_soaltryout) AS total_soal
                        FROM __TRYOUT_FROM__
                        JOIN tryout t ON t.id_tryout = tp.id_tryout
                        LEFT JOIN soaltryout st ON st.id_tryout = t.id_tryout AND st.status = 1
                        WHERE __TRYOUT_WHERE__
                          AND tp.status = 1
                          AND t.status = 1
                          AND t.visibility = 'open'
                          AND (t.access_start_at IS NULL OR t.access_start_at <= :now)
                        GROUP BY t.id_tryout, t.judul, t.access_start_at, t.access_end_at
                    ),
                    answered_questions AS (
                        SELECT h.id_tryout, COUNT(DISTINCT question_id) AS soal_dikerjakan
                        FROM hasiltryout h
                        CROSS JOIN LATERAL jsonb_object_keys(COALESCE(h.jawaban_user, '{}'::jsonb)) AS question_id
                        WHERE h.id_user = :id_user
                          AND h.status = 1
                          AND h.id_tryout IN (SELECT id_tryout FROM tryout_soal)
                          AND NULLIF(h.jawaban_user -> question_id ->> 'answer', '') IS NOT NULL
                        GROUP BY h.id_tryout
                    )
                    SELECT
                        ts.id_tryout,
                        ts.judul,
                        ts.access_start_at,
                        ts.access_end_at,
                        ts.total_soal,
                        COALESCE(aq.soal_dikerjakan, 0) AS soal_dikerjakan
                    FROM tryout_soal ts
                    LEFT JOIN answered_questions aq ON aq.id_tryout = ts.id_tryout
                    ORDER BY ts.id_tryout ASC
                """, sumber)

                rows = conn.execute(
                    query,
                    {**target, "id_user": id_user}
                ).mappings().fetchall()

                tryouts = []
                total_tryout = total_soal = soal_dikerjakan = 0

                for row in rows:
                    total = int(row["total_soal"] or 0)
                    answered = min(int(row["soal_dikerjakan"] or 0), total)
                    outstanding = total - answered
                    progress = round((answered / total) * 100, 2) if total > 0 else 0

                    tryouts.append({
                        "id_tryout": row["id_tryout"],
                        "judul": row["judul"],
                        "access_start_at": row["access_start_at"].isoformat() if row["access_start_at"] else None,
                        "access_end_at": row["access_end_at"].isoformat() if row["access_end_at"] else None,
                        "sudah_berakhir": bool(row["access_end_at"] and row["access_end_at"] < now),
                        "total_soal": total,
                        "soal_dikerjakan": answered,
                        "tunggakan": outstanding,
                        "progress_percentage": progress
                    })

                    total_tryout += 1
                    total_soal += total
                    soal_dikerjakan += answered

                tunggakan = total_soal - soal_dikerjakan
                progress = round((soal_dikerjakan / total_soal) * 100, 2) if total_soal > 0 else 0

                return {
                    "id_user": id_user,
                    "summary": {
                        "total_tryout": total_tryout,
                        "total_soal": total_soal,
                        "soal_dikerjakan": soal_dikerjakan,
                        "tunggakan": tunggakan,
                        "progress_percentage": progress
                    },
                    "tryouts": tryouts
                }

            # MONITORING SEMUA PESERTA
            query = _tunggakan_sql("""
                WITH tryout_soal AS (
                    SELECT t.id_tryout, COUNT(DISTINCT st.id_soaltryout) AS total_soal
                    FROM __TRYOUT_FROM__
                    JOIN tryout t ON t.id_tryout = tp.id_tryout
                    LEFT JOIN soaltryout st ON st.id_tryout = t.id_tryout AND st.status = 1
                    WHERE __TRYOUT_WHERE__
                      AND tp.status = 1
                      AND t.status = 1
                      AND t.visibility = 'open'
                      AND (t.access_start_at IS NULL OR t.access_start_at <= :now)
                    GROUP BY t.id_tryout
                ),
                peserta AS (
                    __PESERTA__
                ),
                total_kewajiban AS (
                    SELECT COALESCE(SUM(total_soal), 0) AS total_soal
                    FROM tryout_soal
                ),
                answered_questions AS (
                    SELECT h.id_user, h.id_tryout, COUNT(DISTINCT question_id) AS soal_dikerjakan
                    FROM hasiltryout h
                    CROSS JOIN LATERAL jsonb_object_keys(COALESCE(h.jawaban_user, '{}'::jsonb)) AS question_id
                    WHERE h.status = 1
                      AND h.id_user IN (SELECT id_user FROM peserta)
                      AND h.id_tryout IN (SELECT id_tryout FROM tryout_soal)
                      AND NULLIF(h.jawaban_user -> question_id ->> 'answer', '') IS NOT NULL
                    GROUP BY h.id_user, h.id_tryout
                ),
                peserta_progress AS (
                    SELECT
                        p.id_user,
                        p.nama, p.email, p.no_hp,
                        COALESCE(tk.total_soal, 0) AS total_soal,
                        COALESCE(SUM(aq.soal_dikerjakan), 0) AS soal_dikerjakan
                    FROM peserta p
                    CROSS JOIN total_kewajiban tk
                    LEFT JOIN answered_questions aq ON aq.id_user = p.id_user
                    GROUP BY p.id_user, p.nama, p.email, p.no_hp, tk.total_soal
                )
                SELECT id_user, nama, email, no_hp, total_soal, soal_dikerjakan
                FROM peserta_progress
                ORDER BY (total_soal - soal_dikerjakan) DESC, nama ASC
            """, sumber)

            rows = conn.execute(query, target).mappings().fetchall()

            peserta = []
            total_peserta = total_tunggakan = total_progress = 0

            for row in rows:
                total = int(row["total_soal"] or 0)
                answered = min(int(row["soal_dikerjakan"] or 0), total)
                outstanding = total - answered
                progress = round((answered / total) * 100, 2) if total > 0 else 0

                peserta.append({
                    "id_user": row["id_user"],
                    "nama": row["nama"],
                    "email": row["email"],
                    "no_hp": format_no_hp(row["no_hp"]),
                    "total_soal": total,
                    "soal_dikerjakan": answered,
                    "tunggakan": outstanding,
                    "progress_percentage": progress
                })

                total_peserta += 1
                total_tunggakan += outstanding
                total_progress += progress

            rata_progress = round(total_progress / total_peserta, 2) if total_peserta > 0 else 0

            return {
                "summary": {
                    "total_peserta": total_peserta,
                    "rata_progress": rata_progress,
                    "total_tunggakan": total_tunggakan
                },
                "peserta": peserta
            }

    except SQLAlchemyError as e:
        print(f"[ERROR get_tunggakan_monitoring] {e}")
        return None