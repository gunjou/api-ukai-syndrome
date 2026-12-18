from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from ..utils.helper import serialize_row
from ..utils.config import get_connection, get_wita
from .q_absensi import format_no_hp


"""#=== helper ===#"""
def is_valid_modul(id_modul):
    engine = get_connection()
    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT id_modul 
                FROM modul 
                WHERE id_modul = :id AND status = 1
            """), {"id": id_modul}).scalar()
            return result is not None
    except SQLAlchemyError:
        return False

def is_mentor_of_materi(id_mentor, id_materi, id_paketkelas):
    """Cek apakah mentor tertentu mengampu materi dalam paket kelas tertentu"""
    engine = get_connection()
    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT 1
                FROM materi m
                JOIN modul mo ON m.id_modul = mo.id_modul
                JOIN modulkelas mkls ON mo.id_modul = mkls.id_modul
                JOIN paketkelas pk ON mkls.id_paketkelas = pk.id_paketkelas
                JOIN mentorkelas mk ON pk.id_paketkelas = mk.id_paketkelas
                WHERE m.id_materi = :id_materi
                  AND pk.id_paketkelas = :id_paketkelas
                  AND mk.id_user = :id_mentor
                  AND m.status = 1
                  AND mk.status = 1
                  AND mkls.status = 1
            """), {
                "id_materi": id_materi,
                "id_paketkelas": id_paketkelas,
                "id_mentor": id_mentor
            }).first()
            return result is not None
    except SQLAlchemyError as e:
        print(f"[is_mentor_of_materi] Error: {e}")
        return False
    
def is_mentor_of_modul(id_user, id_modul):
    engine = get_connection()
    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT 1
                FROM modul m
                JOIN modulkelas mkls ON m.id_modul = mkls.id_modul AND mkls.status = 1
                JOIN mentorkelas mtr ON mkls.id_paketkelas = mtr.id_paketkelas AND mtr.status = 1
                WHERE m.id_modul = :id_modul
                  AND mtr.id_user = :id_user
                  AND m.status = 1

                UNION ALL

                -- modul booster aktif: semua mentor bisa mengajar di booster
                SELECT 1
                FROM modul m
                JOIN booster_modul bmd ON bmd.id_modul = m.id_modul AND bmd.status = 1
                JOIN booster bs ON bs.id_booster = bmd.id_booster AND bs.status = 1
                WHERE m.id_modul = :id_modul
                  AND m.status = 1
                LIMIT 1
            """), {"id_user": id_user, "id_modul": id_modul}).first()
            return result is not None
    except SQLAlchemyError as e:
        print(f"Error is_mentor_of_modul: {e}")
        return False

def is_user_have_access_to_materi(id_user, id_materi, role, id_paketkelas):
    """Validasi apakah user (mentor/peserta) punya akses ke materi dalam paket kelas tertentu"""
    engine = get_connection()
    try:
        with engine.connect() as conn:
            base_query = """
                FROM materi m
                JOIN modul mo ON m.id_modul = mo.id_modul
                JOIN modulkelas mkls ON mo.id_modul = mkls.id_modul
                JOIN paketkelas pk ON mkls.id_paketkelas = pk.id_paketkelas
            """

            if role == 'mentor':
                query = f"""
                    SELECT 1 {base_query}
                    JOIN mentorkelas mk ON pk.id_paketkelas = mk.id_paketkelas
                    WHERE mk.id_user = :id_user
                      AND pk.id_paketkelas = :id_paketkelas
                      AND m.id_materi = :id_materi
                      AND m.status = 1
                      AND mk.status = 1
                      AND mkls.status = 1
                """
            elif role == 'peserta':
                query = f"""
                    SELECT 1 {base_query}
                    JOIN pesertakelas ps ON pk.id_paketkelas = ps.id_paketkelas
                    WHERE ps.id_user = :id_user
                      AND pk.id_paketkelas = :id_paketkelas
                      AND m.id_materi = :id_materi
                      AND m.status = 1
                      AND ps.status = 1
                      AND mkls.status = 1
                """
            else:
                return False

            result = conn.execute(text(query), {
                "id_user": id_user,
                "id_materi": id_materi,
                "id_paketkelas": id_paketkelas
            }).first()
            return result is not None
    except SQLAlchemyError as e:
        print(f"[is_user_have_access_to_materi] Error: {e}")
        return False


"""#=== CRUD ===#"""
def get_all_materi(page=1, limit=20, search=None):
    engine = get_connection()
    offset = (page - 1) * limit

    try:
        with engine.connect() as conn:

            base_query = """
                FROM materi m
                JOIN modul mo 
                    ON m.id_modul = mo.id_modul 
                   AND mo.status = 1
                LEFT JOIN users u 
                    ON m.id_owner = u.id_user 
                   AND u.status = 1
                WHERE m.status = 1
            """

            params = {}

            # 🔍 SEARCH (opsional)
            if search:
                base_query += """
                AND m.judul ILIKE :search
                """
                params["search"] = f"%{search}%"

            # 🔹 DATA QUERY
            data_query = text(f"""
                SELECT 
                    m.id_materi, 
                    m.id_owner, 
                    u.nickname as owner, 
                    m.id_modul, 
                    m.tipe_materi, 
                    m.judul, 
                    m.url_file,
                    m.visibility, 
                    m.is_downloadable, 
                    m.status, 
                    m.created_at, 
                    m.updated_at,
                    mo.judul AS judul_modul
                {base_query}
                ORDER BY m.created_at DESC
                LIMIT :limit OFFSET :offset
            """)

            params.update({
                "limit": limit,
                "offset": offset
            })

            data = conn.execute(data_query, params).mappings().fetchall()

            # 🔹 COUNT QUERY (TOTAL DATA)
            count_query = text(f"""
                SELECT COUNT(m.id_materi)
                {base_query}
            """)

            total = conn.execute(count_query, params).scalar()

            return {
                "data": [serialize_row(row) for row in data],
                "total": total,
                "page": page,
                "limit": limit
            }

    except SQLAlchemyError as e:
        print(f"Error: {e}")
        return None

def get_old_materi_by_id(id_materi):
    engine = get_connection()
    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT id_materi, id_modul, tipe_materi, judul, url_file,
                       visibility, is_downloadable, status, created_at, updated_at
                FROM materi
                WHERE id_materi = :id AND status = 1
            """), {"id": id_materi}).mappings().fetchone()
            return serialize_row(result) if result else None
    except SQLAlchemyError as e:
        print(f"Error: {e}")
        return None
    
def get_materi_by_id(id_materi):
    engine = get_connection()
    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT m.id_materi, m.id_owner, m.id_modul, m.tipe_materi, m.judul, m.url_file,
                       m.visibility, is_downloadable, m.status, m.created_at, m.updated_at,
                       mo.judul AS judul_modul
                FROM materi m
                JOIN modul mo ON m.id_modul = mo.id_modul AND mo.status = 1
                WHERE m.id_materi = :id AND m.status = 1
            """), {"id": id_materi}).mappings().fetchone()
            return serialize_row(result) if result else None
    except SQLAlchemyError as e:
        print(f"Error: {e}")
        return None

def insert_materi(payload):
    engine = get_connection()
    try:
        with engine.begin() as conn:
            now = get_wita()
            result = conn.execute(text("""
                INSERT INTO materi (id_modul, id_owner, tipe_materi, judul, url_file, visibility, is_downloadable, status, created_at, updated_at)
                VALUES (:id_modul, :id_owner, :tipe_materi, :judul, :url_file, :visibility, :is_downloadable, 1, :now, :now)
                RETURNING id_materi, judul
            """), {**payload, "now": now}).mappings().fetchone()
            return serialize_row(result)
    except SQLAlchemyError:
        return None

def update_materi(id_materi, payload):
    engine = get_connection()
    try:
        with engine.begin() as conn:
            now = get_wita()
            result = conn.execute(text("""
                UPDATE materi
                SET id_modul = :id_modul,
                    id_owner = :id_owner,
                    tipe_materi = :tipe_materi,
                    judul = :judul,
                    url_file = :url_file,
                    visibility = :visibility,
                    is_downloadable = :is_downloadable,
                    updated_at = :now
                WHERE id_materi = :id AND status = 1
                RETURNING id_materi, judul
            """), {**payload, "id": id_materi, "now": now}).mappings().fetchone()
            return dict(result) if result else None
    except SQLAlchemyError:
        return None

def delete_materi(id_materi):
    engine = get_connection()
    try:
        with engine.begin() as conn:
            result = conn.execute(text("""
                UPDATE materi
                SET status = 0, updated_at = :now
                WHERE id_materi = :id AND status = 1
                RETURNING id_materi, judul
            """), {"id": id_materi, "now": get_wita()}).mappings().fetchone()
            return dict(result) if result else None
    except SQLAlchemyError:
        return None


""""#== Query lanjutan ==#"""
# def get_materi_by_peserta(id_user):
#     engine = get_connection()
#     try:
#         with engine.connect() as conn:
#             result = conn.execute(text("""
#                 SELECT m.id_materi, m.judul, m.tipe_materi, m.url_file,
#                        m.id_modul, pk.id_paketkelas, pk.nama_kelas
#                 FROM materi m
#                 JOIN modul mo ON m.id_modul = mo.id_modul
#                 JOIN modulkelas mk ON mk.id_modul = mo.id_modul
#                 JOIN paketkelas pk ON mk.id_paketkelas = pk.id_paketkelas
#                 JOIN userbatch ub ON ub.id_user = :id_user
#                 JOIN pesertakelas pkls ON pkls.id_user = :id_user
#                 WHERE pk.id_batch = ub.id_batch
#                   AND pkls.id_paketkelas = pk.id_paketkelas
#                   AND m.visibility = 'open'
#                   AND m.status = 1
#                   AND mk.status = 1
#                 ORDER BY mo.created_at ASC
#             """), {"id_user": id_user}).mappings().fetchall()
#             return [dict(row) for row in result]
#     except SQLAlchemyError as e:
#         print(f"[get_materi_by_peserta] Error: {str(e)}")
#         return []
    
def get_materi_by_peserta_web(id_user):
    engine = get_connection()
    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT m.id_materi, m.judul, m.tipe_materi, m.url_file, m.is_downloadable,
                       m.id_modul, pk.id_paketkelas, pk.nama_kelas
                FROM materi m
                JOIN modul mo ON m.id_modul = mo.id_modul
                JOIN modulkelas mk ON mk.id_modul = mo.id_modul
                JOIN paketkelas pk ON mk.id_paketkelas = pk.id_paketkelas
                JOIN userbatch ub ON ub.id_user = :id_user
                JOIN pesertakelas pkls ON pkls.id_user = :id_user
                WHERE pk.id_batch = ub.id_batch
                  AND pkls.id_paketkelas = pk.id_paketkelas
                  AND m.visibility = 'open'
                  AND m.status = 1
                  AND mk.status = 1
                ORDER BY mo.created_at ASC
            """), {"id_user": id_user}).mappings().fetchall()
            return [dict(row) for row in result]
    except SQLAlchemyError as e:
        print(f"[get_materi_by_peserta] Error: {str(e)}")
        return []
    
def get_materi_by_peserta_mobile(id_user):
    engine = get_connection()
    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT m.id_materi, m.judul, m.tipe_materi, m.url_file, m.is_downloadable,
                       m.id_modul, pk.id_paketkelas, pk.nama_kelas
                FROM materi m
                JOIN modul mo ON m.id_modul = mo.id_modul
                JOIN modulkelas mk ON mk.id_modul = mo.id_modul
                JOIN paketkelas pk ON mk.id_paketkelas = pk.id_paketkelas
                JOIN userbatch ub ON ub.id_user = :id_user
                JOIN pesertakelas pkls ON pkls.id_user = :id_user
                WHERE pk.id_batch = ub.id_batch
                  AND pkls.id_paketkelas = pk.id_paketkelas
                  AND m.visibility = 'open'
                  AND m.status = 1
                  AND mk.status = 1
                ORDER BY mo.created_at ASC
            """), {"id_user": id_user}).mappings().fetchall()
            return [dict(row) for row in result]
    except SQLAlchemyError as e:
        print(f"[get_materi_by_peserta] Error: {str(e)}")
        return []


def get_materi_by_mentor(id_user):
    engine = get_connection()
    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT m.id_materi, m.judul, m.tipe_materi, m.url_file, m.visibility, m.is_downloadable,
                       m.id_modul, pk.id_paketkelas, pk.nama_kelas
                FROM materi m
                JOIN modul mo ON m.id_modul = mo.id_modul
                JOIN modulkelas mk ON mk.id_modul = mo.id_modul
                JOIN paketkelas pk ON mk.id_paketkelas = pk.id_paketkelas
                JOIN mentorkelas mkls ON mkls.id_user = :id_user
                WHERE mkls.id_paketkelas = pk.id_paketkelas
                  AND m.status = 1
                  AND mk.status = 1
                  AND mkls.status = 1
                ORDER BY mo.created_at ASC
            """), {"id_user": id_user}).mappings().fetchall()
            return [dict(row) for row in result]
    except SQLAlchemyError as e:
        print(f"[get_materi_by_mentor] Error: {str(e)}")
        return []
    
def get_materi_by_mentor_and_kelas(id_user, id_paketkelas, id_modul=None):
    engine = get_connection()

    try:
        with engine.connect() as conn:

            base_query = """
                SELECT 
                    m.id_materi,
                    m.judul,
                    m.tipe_materi,
                    m.url_file,
                    m.visibility,
                    m.is_downloadable,
                    m.id_modul,
                    pk.id_paketkelas,
                    pk.nama_kelas
                FROM materi m
                JOIN modul mo ON m.id_modul = mo.id_modul
                JOIN modulkelas mk ON mk.id_modul = mo.id_modul
                JOIN paketkelas pk ON mk.id_paketkelas = pk.id_paketkelas
                JOIN mentorkelas mkls ON mkls.id_paketkelas = pk.id_paketkelas
                WHERE
                    mkls.id_user = :id_user
                    AND pk.id_paketkelas = :id_paketkelas
                    AND m.status = 1
                    AND mk.status = 1
                    AND mkls.status = 1
            """

            params = {
                "id_user": id_user,
                "id_paketkelas": id_paketkelas
            }

            # 🔥 FILTER MODUL (opsional)
            if id_modul:
                base_query += " AND m.id_modul = :id_modul"
                params["id_modul"] = id_modul

            base_query += " ORDER BY mo.created_at ASC"

            result = conn.execute(
                text(base_query),
                params
            ).mappings().fetchall()

            return [dict(row) for row in result]

    except SQLAlchemyError as e:
        print(f"[get_materi_by_mentor] Error: {str(e)}")
        return []
    
def update_materi_visibility(id_materi, visibility):
    engine = get_connection()
    try:
        with engine.begin() as conn:
            result = conn.execute(text("""
                UPDATE materi
                SET visibility = :visibility,
                    updated_at = :now
                WHERE id_materi = :id_materi AND status = 1
                RETURNING id_materi, judul
            """), {
                "id_materi": id_materi,
                "visibility": visibility,
                "now": get_wita()
            }).mappings().fetchone()
            return dict(result) if result else None
        
    except SQLAlchemyError as e:
        print(f"[update_materi_is_downloadable] Error: {e}")
        return None
    
def update_materi_downloadable(id_materi, is_downloadable):
    engine = get_connection()
    try:
        with engine.begin() as conn:
            result = conn.execute(text("""
                UPDATE materi
                SET is_downloadable = :is_downloadable,
                    updated_at = :now
                WHERE id_materi = :id_materi AND status = 1
                RETURNING id_materi, judul
            """), {
                "id_materi": id_materi,
                "is_downloadable": is_downloadable,
                "now": get_wita()
            }).mappings().fetchone()
            return dict(result) if result else None
    except SQLAlchemyError as e:
        print(f"[update_materi_is_downloadable] Error: {e}")
        return None


# LEFT JOIN: peserta tetap ada walau kelasnya belum punya materi terbuka
MATERI_PROGRESS_FROM = """
                FROM pesertakelas ps
                JOIN users u ON u.id_user = ps.id_user AND u.status = 1
                LEFT JOIN (
                    modulkelas mkls
                    JOIN modul mo ON mo.id_modul = mkls.id_modul AND mo.status = 1
                    JOIN materi m ON m.id_modul = mo.id_modul AND m.status = 1 AND m.visibility = 'open'
                ) ON mkls.id_paketkelas = ps.id_paketkelas AND mkls.status = 1
                    AND (CAST(:id_modul AS INTEGER) IS NULL OR mo.id_modul = CAST(:id_modul AS INTEGER))
                LEFT JOIN materi_progress mp ON mp.id_user = ps.id_user AND mp.id_materi = m.id_materi
                WHERE ps.id_paketkelas = :id_paketkelas AND ps.status = 1
"""


def get_materi_progress_monitoring(id_paketkelas, id_user=None, id_modul=None, page=1, limit=20):
    """
    Monitoring progress materi peserta berdasarkan paket kelas.

    Filter:
    - id_paketkelas: wajib
    - id_user: optional
    - id_modul: optional

    Return:
    {
        "data": [...],
        "total": ...,
        "page": ...,
        "limit": ...
    }
    """

    engine = get_connection()
    offset = (page - 1) * limit

    try:
        with engine.connect() as conn:
            base_query = MATERI_PROGRESS_FROM
            params = {"id_paketkelas": id_paketkelas, "id_modul": id_modul}

            if id_user is not None:
                base_query += " AND ps.id_user = :id_user"
                params["id_user"] = id_user

            data_query = text(f"""
                SELECT
                    ps.id_user,
                    u.nama, u.email, u.no_hp,
                    COUNT(DISTINCT m.id_materi) AS total_materi,
                    COUNT(DISTINCT mp.id_materi) AS materi_dibuka,
                    MAX(mp.last_opened_at) AS last_opened_at
                {base_query}
                GROUP BY ps.id_user, u.nama, u.email, u.no_hp
                ORDER BY u.nama ASC, ps.id_user ASC
                LIMIT :limit OFFSET :offset
            """)

            rows = conn.execute(data_query, {**params, "limit": limit, "offset": offset}).mappings().fetchall()
            data = []

            for row in rows:
                total_materi = int(row["total_materi"] or 0)
                materi_dibuka = int(row["materi_dibuka"] or 0)
                materi_belum_dibuka = total_materi - materi_dibuka
                progress_percentage = round((materi_dibuka / total_materi) * 100, 2) if total_materi > 0 else 0

                data.append({
                    "id_user": row["id_user"],
                    "nama": row["nama"],
                    "email": row["email"],
                    "no_hp": format_no_hp(row["no_hp"]),
                    "last_opened_at": row["last_opened_at"].isoformat() if row["last_opened_at"] else None,
                    "total_materi": total_materi,
                    "materi_dibuka": materi_dibuka,
                    "materi_belum_dibuka": materi_belum_dibuka,
                    "progress_percentage": progress_percentage
                })

            count_query = text(f"SELECT COUNT(DISTINCT ps.id_user) {base_query}")
            total = conn.execute(count_query, params).scalar()

            return {"data": data, "total": total or 0, "page": page, "limit": limit}

    except SQLAlchemyError as e:
        print(f"[get_materi_progress_monitoring] Error: {e}")
        return None


def get_materi_progress_peserta(id_paketkelas, id_user):
    """Materi terbuka satu peserta per modul; None bila bukan peserta aktif kelas itu."""
    engine = get_connection()

    try:
        with engine.connect() as conn:
            rows = conn.execute(text(f"""
                SELECT DISTINCT
                    ps.id_user, u.nama, u.email, u.no_hp, mo.id_modul, mo.judul AS nama_modul,
                    m.id_materi, m.judul, m.tipe_materi, mp.first_opened_at, mp.last_opened_at
                {MATERI_PROGRESS_FROM}
                  AND ps.id_user = :id_user
                ORDER BY mo.id_modul, m.id_materi
            """), {
                "id_paketkelas": id_paketkelas,
                "id_user": id_user,
                "id_modul": None
            }).mappings().fetchall()

    except SQLAlchemyError as e:
        print(f"[get_materi_progress_peserta] Error: {e}")
        raise

    if not rows:
        return None

    modul = {}

    for row in rows:
        # Kelas tanpa materi terbuka tetap punya satu baris dengan id_materi kosong
        if row["id_materi"] is None:
            continue

        item = modul.setdefault(row["id_modul"], {
            "id_modul": row["id_modul"], "nama_modul": row["nama_modul"], "materi": []
        })
        item["materi"].append({
            "id_materi": row["id_materi"],
            "judul": row["judul"],
            "tipe_materi": row["tipe_materi"],
            "sudah_dibuka": row["first_opened_at"] is not None,
            "first_opened_at": row["first_opened_at"].isoformat() if row["first_opened_at"] else None,
            "last_opened_at": row["last_opened_at"].isoformat() if row["last_opened_at"] else None
        })

    def hitung(materi):
        total = len(materi)
        dibuka = sum(item["sudah_dibuka"] for item in materi)
        return {
            "total_materi": total,
            "materi_dibuka": dibuka,
            "materi_belum_dibuka": total - dibuka,
            "progress_percentage": round(dibuka / total * 100, 2) if total else 0
        }

    return {
        "id_user": rows[0]["id_user"],
        "nama": rows[0]["nama"],
        "email": rows[0]["email"],
        "no_hp": format_no_hp(rows[0]["no_hp"]),
        "summary": hitung([materi for item in modul.values() for materi in item["materi"]]),
        "modul": [{**item, **hitung(item["materi"])} for item in modul.values()]
    }
