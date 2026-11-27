import random
import re
import string
import time
from datetime import datetime
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.security import generate_password_hash

from ..utils.helper import serialize_row
from ..utils.config import get_connection, get_wita


# ============================== HELPER FUNCTION ============================= #
def check_email_exists(email, exclude_id=None):
    engine = get_connection()

    try:
        with engine.connect() as connection:
            query = """
                SELECT id_user, nama, email FROM users WHERE email = :email AND status = 1
            """

            params = {"email": email}

            # Digunakan ketika update,
            # supaya email milik dirinya sendiri tidak dianggap duplicate
            if exclude_id is not None:
                query += " AND id_user != :exclude_id"
                params["exclude_id"] = exclude_id

            result = connection.execute(text(query), params).mappings().fetchone()

            return result

    except SQLAlchemyError as e:
        print(f"[ERROR check_email_exists] {e}")
        return None


def kelompok_lateral_join(batch_column=None):
    """LEFT JOIN LATERAL kelompok belajar peserta (alias kel).
    batch_column: kolom batch acuan (mis. 'b.id_batch'); None = kelompok aktif terbaru di batch mana pun."""
    batch_filter = f"AND kb.id_batch = {batch_column}" if batch_column else ""
    return f"""
                LEFT JOIN LATERAL (
                    SELECT kb.id_kelompok, kb.nama_kelompok
                    FROM kelompok_belajar_peserta kbp
                    INNER JOIN kelompok_belajar kb
                        ON kb.id_kelompok = kbp.id_kelompok
                       AND kb.status = 1
                    WHERE kbp.id_peserta = u.id_user
                      AND kbp.status = 1
                      {batch_filter}
                    ORDER BY kbp.created_at DESC
                    LIMIT 1
                ) kel ON TRUE
            """


def peserta_search_clause(batch_column=None, kelas_column=None):
    """Kondisi search nama/email/kelas/kelompok (param :search)."""
    batch_filter = f"AND kb_s.id_batch = {batch_column}" if batch_column else ""
    kelas_filter = f"OR {kelas_column} ILIKE :search" if kelas_column else ""
    return f"""
                AND (
                    u.nama ILIKE :search
                    OR u.email ILIKE :search
                    {kelas_filter}
                    OR EXISTS (
                        SELECT 1
                        FROM kelompok_belajar_peserta kbp_s
                        INNER JOIN kelompok_belajar kb_s
                            ON kb_s.id_kelompok = kbp_s.id_kelompok
                           AND kb_s.status = 1
                        WHERE kbp_s.id_peserta = u.id_user
                          AND kbp_s.status = 1
                          {batch_filter}
                          AND kb_s.nama_kelompok ILIKE :search
                    )
                )
            """


def get_all_peserta(search=None):
    engine = get_connection()
    try:
        with engine.connect() as connection:
            params = {}
            search_clause = ""
            if search:
                search_clause = peserta_search_clause("b.id_batch", "pk.nama_kelas")
                params["search"] = f"%{search}%"

            result = connection.execute(text(f"""
                SELECT 
                    u.id_user, u.nama, u.email, u.no_hp, u.password, u.kode_pemulihan, u.role,
                    b.nama_batch, b.tanggal_mulai, b.tanggal_selesai, ub.tanggal_join, ub.status_enroll,
                    pk.nama_kelas, pk.id_paketkelas, pk.id_batch, p.id_paket, p.nama_paket,
                    kel.id_kelompok, kel.nama_kelompok
                FROM users u
                LEFT JOIN userbatch ub 
                    ON ub.id_user = u.id_user 
                   AND ub.status = 1
                LEFT JOIN batch b 
                    ON b.id_batch = ub.id_batch 
                   AND b.status = 1
                LEFT JOIN pesertakelas pkls 
                    ON pkls.id_user = u.id_user 
                   AND pkls.status = 1
                LEFT JOIN paketkelas pk 
                    ON pk.id_paketkelas = pkls.id_paketkelas 
                   AND pk.status = 1
                LEFT JOIN paket p 
                    ON p.id_paket = pk.id_paket AND p.status = 1
                {kelompok_lateral_join("b.id_batch")}
                WHERE u.role = 'peserta'
                  AND u.status = 1
                  AND u.nama IS NOT NULL
                {search_clause}
            """), params).mappings().fetchall()

            return [serialize_row(row) for row in result]
    except SQLAlchemyError as e:
        print(f"Error occurred: {str(e)}")
        return []
    
    
def get_all_peserta_aktif(page=1, limit=20, search=None, id_batch=None, batch_filter=None):
    engine = get_connection()
    offset = (page - 1) * limit

    start_time = time.time()

    try:
        with engine.connect() as connection:

            join_clause = """
                LEFT JOIN userbatch ub 
                    ON ub.id_user = u.id_user AND ub.status = 1
                LEFT JOIN batch b 
                    ON b.id_batch = ub.id_batch
                LEFT JOIN pesertakelas pkls 
                    ON pkls.id_user = u.id_user AND pkls.status = 1
                LEFT JOIN paketkelas pk 
                    ON pk.id_paketkelas = pkls.id_paketkelas AND pk.status = 1
                LEFT JOIN paket p 
                    ON p.id_paket = pk.id_paket AND p.status = 1
            """

            kelompok_join = kelompok_lateral_join("b.id_batch")

            where_clause = """
                WHERE u.role = 'peserta'
                  AND u.status = 1
            """

            params = {}

            # 🔍 SEARCH
            if search:
                where_clause += peserta_search_clause("b.id_batch", "pk.nama_kelas")
                params["search"] = f"%{search}%"

            # 📦 FILTER ID BATCH (specific)
            if id_batch:
                where_clause += " AND b.id_batch = :id_batch"
                params["id_batch"] = id_batch

            # 🆕 FILTER KONDISI BATCH
            if batch_filter == "aktif":
                where_clause += " AND b.status = 1"

            elif batch_filter == "nonaktif":
                where_clause += " AND b.status = 0"

            elif batch_filter == "tanpa":
                where_clause += " AND b.id_batch IS NULL"

            elif batch_filter == "publik":
                where_clause += """
                AND (
                    b.status = 0
                    OR b.id_batch IS NULL
                )
                """

            # 🔹 DATA QUERY
            data_query = text(f"""
                SELECT 
                    u.id_user, u.nama, u.email, u.kode_pemulihan, u.no_hp,
                    b.nama_batch, b.tanggal_mulai, b.tanggal_selesai, b.status as batch_status,
                    ub.tanggal_join, ub.status_enroll,
                    pk.nama_kelas, pk.id_paketkelas, pk.id_batch, 
                    p.id_paket, p.nama_paket,
                    kel.id_kelompok, kel.nama_kelompok
                FROM users u
                {join_clause}
                {kelompok_join}
                {where_clause}
                ORDER BY u.id_user DESC
                LIMIT :limit OFFSET :offset
            """)

            params.update({
                "limit": limit,
                "offset": offset
            })

            data = connection.execute(data_query, params).mappings().fetchall()

            # 🔹 COUNT (FIX: DISTINCT biar tidak double)
            count_query = text(f"""
                SELECT COUNT(DISTINCT u.id_user)
                FROM users u
                {join_clause}
                {where_clause}
            """)

            total = connection.execute(count_query, params).scalar()

            execution_time = round((time.time() - start_time) * 1000, 2)

            return {
                "data": [serialize_row(row) for row in data],
                "total": total,
                "page": page,
                "limit": limit,
                "execution_time_ms": execution_time
            }

    except SQLAlchemyError as e:
        print(f"Error occurred: {str(e)}")
        return None

def get_all_peserta_public(page=1, limit=20, search=None):
    engine = get_connection()
    offset = (page - 1) * limit
    try:
        with engine.connect() as connection:
            from_clause = """
                FROM users u
                LEFT JOIN userbatch ub 
                    ON ub.id_user = u.id_user AND ub.status = 1
            """
            where_clause = """
                WHERE u.role = 'peserta'
                  AND ub.id_user IS NULL
                  AND u.status = 1
            """
            params = {"limit": limit, "offset": offset}

            # Peserta public tidak punya batch aktif → kelompok diambil dari batch mana pun
            if search:
                where_clause += peserta_search_clause()
                params["search"] = f"%{search}%"

            data = connection.execute(text(f"""
                SELECT 
                    u.id_user, u.nama, u.email, u.no_hp, u.password, u.kode_pemulihan, u.role,
                    kel.id_kelompok, kel.nama_kelompok
                {from_clause}
                {kelompok_lateral_join()}
                {where_clause}
                ORDER BY u.id_user DESC
                LIMIT :limit OFFSET :offset
            """), params).mappings().fetchall()

            total = connection.execute(text(f"""
                SELECT COUNT(DISTINCT u.id_user)
                {from_clause}
                {where_clause}
            """), params).scalar()

            return {
                "data": [serialize_row(row) for row in data],
                "total": total,
                "page": page,
                "limit": limit
            }
    except SQLAlchemyError as e:
        print(f"Error occurred: {str(e)}")
        return None

def insert_peserta_with_batch_kelas(payload):
    engine = get_connection()
    now = datetime.now()

    try:
        with engine.begin() as conn:
            email = payload.get("email")
            id_kelas = payload.get("id_kelas")
            id_batch = payload.get("id_batch")
            nama = payload.get("nama")
            no_hp = payload.get("no_hp")
            password = payload.get("password")

            # 1️⃣ Cek apakah email sudah ada di users
            user = conn.execute(
                text("SELECT id_user, nama FROM users WHERE email = :email AND status = 1"),
                {"email": email}
            ).mappings().fetchone()

            if user:
                id_user = user["id_user"]
                existing_nama = user["nama"]

                # 2️⃣ Cek apakah user sudah ada di kelas
                kelas_check = conn.execute(
                    text("""
                        SELECT * FROM pesertakelas 
                        WHERE id_user = :id_user AND status = 1
                    """),
                    {"id_user": id_user}
                ).mappings().fetchone()

                if kelas_check:
                    # Sudah ada peserta di kelas → return error
                    return {
                        "error": True,
                        "message": "Email sudah terdaftar di kelas ini",
                        "data": {"nama": existing_nama, "email": email}
                    }

            else:
                # Email belum ada → insert ke users
                hash_password = generate_password_hash(password, method='pbkdf2:sha256')
                kode_pemulihan = ''.join(random.choices(string.ascii_letters, k=6))

                result = conn.execute(
                    text("""
                        INSERT INTO users (nama, email, password, kode_pemulihan, role, status, created_at, updated_at, no_hp)
                        VALUES (:nama, :email, :password, :kode_pemulihan, 'peserta', 1, :now, :now, :no_hp)
                        RETURNING id_user, nama, email
                    """),
                    {
                        "nama": nama,
                        "email": email,
                        "password": hash_password,
                        "kode_pemulihan": kode_pemulihan,
                        "now": now,
                        "no_hp": no_hp
                    }
                ).mappings().fetchone()

                if not result:
                    return None

                id_user = result["id_user"]

            # 3️⃣ Insert ke pesertakelas
            conn.execute(
                text("""
                    INSERT INTO pesertakelas (id_user, id_paketkelas, status, created_at, updated_at)
                    VALUES (:id_user, :id_kelas, 1, :now, :now)
                """),
                {"id_user": id_user, "id_kelas": id_kelas, "now": now}
            )

            # 4️⃣ Insert ke userbatch
            conn.execute(
                text("""
                    INSERT INTO userbatch (id_user, id_batch, tanggal_join, status, created_at, updated_at)
                    VALUES (:id_user, :id_batch, :tanggal_join, 1, :now, :now)
                """),
                {"id_user": id_user, "id_batch": id_batch, "tanggal_join": now, "now": now}
            )

            return {"id_user": id_user, "nama": nama, "email": email}

    except Exception as e:
        print(f"[ERROR insert_peserta_with_batch_kelas] {e}")
        return None
    
# query/q_peserta.py
def _insert_kelas_batch(conn, id_user, kelas, now):
    conn.execute(
        text("""
            INSERT INTO pesertakelas (id_user, id_paketkelas, status, created_at, updated_at)
            VALUES (:id_user, :id_paketkelas, 1, :now, :now)
        """),
        {"id_user": id_user, "id_paketkelas": kelas["id_paketkelas"], "now": now}
    )
    conn.execute(
        text("""
            INSERT INTO userbatch (id_user, id_batch, tanggal_join, status, created_at, updated_at)
            VALUES (:id_user, :id_batch, :tanggal_join, 1, :now, :now)
        """),
        {"id_user": id_user, "id_batch": kelas["id_batch"], "tanggal_join": now, "now": now}
    )


def insert_bulk_peserta(peserta_list):
    engine = get_connection()
    now = get_wita()

    try:
        with engine.begin() as conn:
            print(peserta_list)
            emails = [p["email"].strip().lower() for p in peserta_list if p.get("email")]
            if not emails:
                return {"inserted": [], "duplicates": [], "invalid_kelas": []}

            # 1️⃣ Ambil semua email existing
            q_check = text("""
                SELECT id_user, email, nama 
                FROM users 
                WHERE lower(email) = ANY(:emails) AND status = 1
            """)
            existing = conn.execute(q_check, {"emails": emails}).mappings().all()
            existing_emails = {row["email"].lower(): row for row in existing}

            # 2️⃣ Ambil semua kelas unik dari CSV
            kelas_names = {str(p["kelas"]).strip().lower() for p in peserta_list if p.get("kelas")}
            kelas_in_db = conn.execute(
                text("""
                    -- nama kelas bisa sama di beberapa batch: ambil yang terbaru di batch aktif
                    SELECT DISTINCT ON (lower(pk.nama_kelas))
                        lower(pk.nama_kelas) AS nama_kelas, pk.id_paketkelas, pk.id_batch
                    FROM paketkelas pk
                    JOIN batch b ON b.id_batch = pk.id_batch AND b.status = 1
                    WHERE lower(pk.nama_kelas) = ANY(:kelas_names) AND pk.status = 1
                    ORDER BY lower(pk.nama_kelas), pk.id_paketkelas DESC
                """),
                {"kelas_names": list(kelas_names)}
            ).mappings().all()

            kelas_map = {row["nama_kelas"]: row for row in kelas_in_db}
            kelas_not_found = [k for k in kelas_names if k not in kelas_map]

            # 🚨 Kalau ada kelas yang tidak ada → return error
            if kelas_not_found:
                return {
                    "inserted": [],
                    "duplicates": [],
                    "invalid_kelas": [{"kelas": k} for k in kelas_not_found],
                }

            inserted = []
            duplicates = []

            # 3️⃣ Loop peserta
            for peserta in peserta_list:
                email = str(peserta["email"]).strip().lower()

                kelas = kelas_map.get(str(peserta.get("kelas")).strip().lower())
                if not kelas:
                    continue  # (safety, meski sudah difilter di atas)

                # ✅ User lama: duplikat hanya jika sudah ada di batch kelas tujuan
                existing_user = existing_emails.get(email)
                if existing_user:
                    id_user = existing_user["id_user"]
                    sudah_di_batch = conn.execute(
                        text("""
                            SELECT 1 FROM userbatch
                            WHERE id_user = :id_user AND id_batch = :id_batch AND status = 1
                            LIMIT 1
                        """),
                        {"id_user": id_user, "id_batch": kelas["id_batch"]}
                    ).first()
                    if sudah_di_batch:
                        duplicates.append({
                            "nama": peserta.get("nama"),
                            "email": peserta.get("email")
                        })
                        continue
                    _insert_kelas_batch(conn, id_user, kelas, now)
                    inserted.append({
                        "id_user": id_user,
                        "nama": existing_user["nama"],
                        "email": existing_user["email"]
                    })
                    continue

                # ✅ Normalisasi no_hp
                raw_no_hp = str(peserta.get("no_hp", "")).strip() 
                raw_no_hp = re.sub(r"[^\d+]", "", raw_no_hp)# Hapus semua karakter kecuali angka dan '+'
                if raw_no_hp.startswith("'"): # Hapus tanda kutip tunggal di depan
                    raw_no_hp = raw_no_hp[1:] 
                if raw_no_hp.startswith("+62"): # Jika diawali dengan +62 → ganti jadi 0...
                    raw_no_hp = "0" + raw_no_hp[3:] 
                if raw_no_hp and not raw_no_hp.startswith("0"): # Jika tidak kosong dan tidak diawali dengan 0 → tambahkan 0
                    raw_no_hp = "0" + raw_no_hp

                # ✅ Insert ke users
                hash_password = generate_password_hash("123456", method="pbkdf2:sha256")
                kode_pemulihan = ''.join(random.choices(string.ascii_letters + string.digits, k=6))

                user_result = conn.execute(
                    text("""
                        INSERT INTO users (nama, email, no_hp, password, kode_pemulihan, role, status, created_at, updated_at)
                        VALUES (:nama, :email, :no_hp, :password, :kode_pemulihan, 'peserta', 1, :now, :now)
                        RETURNING id_user, nama, email
                    """),
                    {
                        "nama": str(peserta["nama"]).strip(),
                        "email": email,
                        "no_hp": raw_no_hp,
                        "password": hash_password,
                        "kode_pemulihan": kode_pemulihan,
                        "now": now
                    }
                ).mappings().fetchone()

                if not user_result:
                    continue

                id_user = user_result["id_user"]

                _insert_kelas_batch(conn, id_user, kelas, now)

                inserted.append({
                    "id_user": id_user,
                    "nama": user_result["nama"],
                    "email": user_result["email"]
                })

            return {
                "inserted": inserted,
                "duplicates": duplicates,
                "invalid_kelas": []
            }

    except SQLAlchemyError as e:
        print(f"[ERROR insert_bulk_peserta] {e}")
        return None

def get_peserta_by_id(id_peserta):
    engine = get_connection()
    try:
        with engine.connect() as connection:
            result = connection.execute(text("""
                SELECT id_user, nama, email, role, kode_pemulihan
                FROM users
                WHERE id_user = :id_peserta AND role = 'peserta' AND status = 1;
            """), {'id_peserta': id_peserta}).mappings().fetchone()
            return dict(result) if result else None
    except SQLAlchemyError as e:
        print(f"Error occurred: {str(e)}")
        return None

def update_peserta(id_peserta, payload):
    engine = get_connection()
    now = get_wita()
    try:
        with engine.begin() as connection:
            # --- Ambil data lama peserta ---
            old_data = connection.execute(
                text("""
                    SELECT u.id_user, u.nama, u.email, u.no_hp, u.password, u.kode_pemulihan,
                           pk.id_paketkelas AS id_kelas,
                           ub.id_batch
                    FROM users u
                    LEFT JOIN pesertakelas pk ON pk.id_user = u.id_user AND pk.status = 1
                    LEFT JOIN userbatch ub ON ub.id_user = u.id_user AND ub.status = 1
                    WHERE u.id_user = :id_peserta AND u.role = 'peserta' AND u.status = 1
                """),
                {"id_peserta": id_peserta}
            ).mappings().fetchone()

            if not old_data:
                return None

            # --- Users update ---
            # ✅ Normalisasi no_hp
            raw_no_hp = str(payload.get("no_hp", "")).strip() 
            raw_no_hp = re.sub(r"[^\d+]", "", raw_no_hp)# Hapus semua karakter kecuali angka dan '+'
            if raw_no_hp.startswith("'"): # Hapus tanda kutip tunggal di depan
                raw_no_hp = raw_no_hp[1:] 
            if raw_no_hp.startswith("+62"): # Jika diawali dengan +62 → ganti jadi 0...
                raw_no_hp = "0" + raw_no_hp[3:] 
            if raw_no_hp and not raw_no_hp.startswith("0"): # Jika tidak kosong dan tidak diawali dengan 0 → tambahkan 0
                raw_no_hp = "0" + raw_no_hp

            fields_to_update = {
                "nama": payload.get("nama", old_data["nama"]),
                "email": payload.get("email", old_data["email"]),
                "kode_pemulihan": payload.get("kode_pemulihan", old_data["kode_pemulihan"]),
                "no_hp": raw_no_hp,
                "updated_at": now,
                "id_peserta": id_peserta
            }

            if payload.get("password"):  # password hanya diupdate jika tidak kosong/null
                fields_to_update["password"] = generate_password_hash(payload["password"], method='pbkdf2:sha256')
                query_users = text("""
                    UPDATE users
                    SET nama = :nama, email = :email, password = :password,
                        kode_pemulihan = :kode_pemulihan, no_hp = :no_hp,
                        updated_at = :updated_at
                    WHERE id_user = :id_peserta AND role = 'peserta' AND status = 1
                    RETURNING nama
                """)
            else:
                query_users = text("""
                    UPDATE users
                    SET nama = :nama, email = :email,
                        kode_pemulihan = :kode_pemulihan, no_hp = :no_hp,
                        updated_at = :updated_at
                    WHERE id_user = :id_peserta AND role = 'peserta' AND status = 1
                    RETURNING nama
                """)

            result = connection.execute(query_users, fields_to_update).mappings().fetchone()
            if not result:
                return None

            # --- Pesertakelas update ---
            id_kelas_baru = payload.get("id_kelas", old_data["id_kelas"])
            if id_kelas_baru != old_data["id_kelas"]:
                connection.execute(
                    text("""
                        UPDATE pesertakelas
                        SET id_paketkelas = :id_kelas,
                            updated_at = :now
                        WHERE id_user = :id_peserta AND status = 1
                    """),
                    {"id_kelas": id_kelas_baru, "id_peserta": id_peserta, "now": now}
                )

            # --- Userbatch update ---
            id_batch_baru = payload.get("id_batch", old_data["id_batch"])
            if id_batch_baru != old_data["id_batch"]:
                connection.execute(
                    text("""
                        UPDATE userbatch
                        SET id_batch = :id_batch,
                            updated_at = :now
                        WHERE id_user = :id_peserta AND status = 1
                    """),
                    {"id_batch": id_batch_baru, "id_peserta": id_peserta, "now": now}
                )

            return dict(result)

    except SQLAlchemyError as e:
        print(f"[ERROR update_peserta] {e}")
        return None


# def delete_peserta(id_peserta):
#     engine = get_connection()
#     try:
#         with engine.begin() as connection:
#             result = connection.execute(text("""
#                 UPDATE users
#                 SET status = 0,
#                     updated_at = :timestamp_wita
#                 WHERE id_user = :id_peserta AND role = 'peserta' AND status = 1
#                 RETURNING nama;
#             """), {
#                 "id_peserta": id_peserta,
#                 "timestamp_wita": get_wita()
#             }).mappings().fetchone()
#             return dict(result) if result else None
#     except SQLAlchemyError as e:
#         print(f"Error: {e}")
#         return None

def delete_peserta(id_peserta):
    engine = get_connection()
    now = get_wita()
    try:
        with engine.begin() as connection:
            # 1️⃣ Nonaktifkan pesertakelas
            connection.execute(
                text("""
                    UPDATE pesertakelas
                    SET status = 0,
                        updated_at = :now
                    WHERE id_user = :id_user AND status = 1
                """),
                {"id_user": id_peserta, "now": now}
            )

            # 2️⃣ Nonaktifkan userbatch
            connection.execute(
                text("""
                    UPDATE userbatch
                    SET status = 0,
                        updated_at = :now
                    WHERE id_user = :id_user AND status = 1
                """),
                {"id_user": id_peserta, "now": now}
            )

            # 3️⃣ Nonaktifkan users
            result = connection.execute(
                text("""
                    UPDATE users
                    SET status = 0,
                        updated_at = :now
                    WHERE id_user = :id_user AND role = 'peserta' AND status = 1
                    RETURNING nama
                """),
                {"id_user": id_peserta, "now": now}
            ).mappings().fetchone()

            return dict(result) if result else None

    except SQLAlchemyError as e:
        print(f"[ERROR delete_peserta] {e}")
        return None
    
def reset_password_peserta(id_peserta):
    engine = get_connection()
    try:
        password_default = generate_password_hash("123456", method="pbkdf2:sha256")
        with engine.begin() as conn:
            conn.execute(text("""
                UPDATE users
                SET password = :password_default, updated_at = :now
                WHERE id_user = :id_peserta AND status = 1
            """), {
                "id_peserta": id_peserta,
                "password_default": password_default,
                "now": get_wita()
            })
            return True
    except SQLAlchemyError:
        return False

