from sqlalchemy import text, bindparam
from sqlalchemy.exc import SQLAlchemyError

from ..utils.helper import serialize_row
from ..utils.config import get_connection, get_wita


"""#=== helper ===#"""
def get_jadwal_aktif(id_jadwal):
    """Ambil id_jadwal + id_mentor untuk cek kepemilikan."""
    engine = get_connection()
    try:
        with engine.connect() as conn:
            row = conn.execute(text("""
                SELECT id_jadwal, id_mentor
                FROM jadwal_kelas
                WHERE id_jadwal = :id_jadwal AND status = 1
            """), {"id_jadwal": id_jadwal}).mappings().fetchone()
            return dict(row) if row else None
    except SQLAlchemyError as e:
        print(f"[get_jadwal_aktif] Error: {e}")
        return None


def get_jadwal_materi_by_id(id_jadwal_materi):
    engine = get_connection()
    try:
        with engine.connect() as conn:
            row = conn.execute(text("""
                SELECT jm.id_jadwal_materi, jm.id_jadwal, jm.id_materi, j.id_mentor, m.id_owner
                FROM jadwal_materi jm
                JOIN jadwal_kelas j ON j.id_jadwal = jm.id_jadwal
                JOIN materi m ON m.id_materi = jm.id_materi
                WHERE jm.id_jadwal_materi = :id AND jm.status = 1
            """), {"id": id_jadwal_materi}).mappings().fetchone()
            return dict(row) if row else None
    except SQLAlchemyError as e:
        print(f"[get_jadwal_materi_by_id] Error: {e}")
        return None


"""#=== CRUD ===#"""
def get_materi_by_jadwal(id_jadwal):
    """Lampiran materi aktif sebuah jadwal. Visibility materi sengaja diabaikan (keputusan desain A)."""
    engine = get_connection()
    try:
        with engine.connect() as conn:
            rows = conn.execute(text("""
                SELECT jm.id_jadwal_materi, jm.id_jadwal,
                       m.id_materi, m.judul, m.tipe_materi, m.url_file, m.is_downloadable,
                       m.id_modul, mo.judul AS judul_modul, m.id_owner,
                       jm.created_at
                FROM jadwal_materi jm
                JOIN materi m ON m.id_materi = jm.id_materi AND m.status = 1
                LEFT JOIN modul mo ON mo.id_modul = m.id_modul
                WHERE jm.id_jadwal = :id_jadwal AND jm.status = 1
                ORDER BY jm.created_at ASC, jm.id_jadwal_materi ASC
            """), {"id_jadwal": id_jadwal}).mappings().fetchall()
            return [serialize_row(r) for r in rows]
    except SQLAlchemyError as e:
        print(f"[get_materi_by_jadwal] Error: {e}")
        return None


def insert_jadwal_materi(id_jadwal, id_materi_list, id_user):
    """Lampirkan banyak materi sekaligus; yang sudah terlampir dilewati. Return jumlah baris baru."""
    engine = get_connection()
    now = get_wita()
    try:
        with engine.begin() as conn:
            inserted = 0
            for id_materi in id_materi_list:
                res = conn.execute(text("""
                    INSERT INTO jadwal_materi (id_jadwal, id_materi, status, created_by, created_at, updated_by, updated_at)
                    VALUES (:id_jadwal, :id_materi, 1, :id_user, :now, :id_user, :now)
                    ON CONFLICT (id_jadwal, id_materi) WHERE status = 1 DO NOTHING
                    RETURNING id_jadwal_materi
                """), {"id_jadwal": id_jadwal, "id_materi": id_materi, "id_user": id_user, "now": now}).fetchone()
                if res:
                    inserted += 1
            return inserted
    except SQLAlchemyError as e:
        print(f"[insert_jadwal_materi] Error: {e}")
        return None


def delete_jadwal_materi(id_jadwal_materi, id_user):
    engine = get_connection()
    try:
        with engine.begin() as conn:
            row = conn.execute(text("""
                UPDATE jadwal_materi
                SET status = 0, updated_by = :id_user, updated_at = :now
                WHERE id_jadwal_materi = :id AND status = 1
                RETURNING id_jadwal_materi
            """), {"id": id_jadwal_materi, "id_user": id_user, "now": get_wita()}).fetchone()
            return row is not None
    except SQLAlchemyError as e:
        print(f"[delete_jadwal_materi] Error: {e}")
        return None


def get_materi_options(search=None, limit=20, id_modul=None):
    """Dropdown materi aktif (semua visibility) untuk dipilih sebagai lampiran."""
    engine = get_connection()
    try:
        with engine.connect() as conn:
            query = """
                SELECT m.id_materi, m.judul, m.tipe_materi, m.visibility, mo.judul AS judul_modul
                FROM materi m
                LEFT JOIN modul mo ON mo.id_modul = m.id_modul
                WHERE m.status = 1
            """
            params = {"limit": limit}
            if id_modul:
                query += " AND m.id_modul = :id_modul"
                params["id_modul"] = id_modul
            if search:
                query += " AND m.judul ILIKE :search"
                params["search"] = f"%{search}%"
            query += " ORDER BY m.created_at DESC LIMIT :limit"
            rows = conn.execute(text(query), params).mappings().fetchall()
            return [dict(r) for r in rows]
    except SQLAlchemyError as e:
        print(f"[get_materi_options] Error: {e}")
        return None


"""#=== group (banyak jadwal sekaligus, untuk baris grup di admin) ===#"""
def get_jadwal_aktif_list(id_jadwal_list):
    engine = get_connection()
    try:
        with engine.connect() as conn:
            rows = conn.execute(text("""
                SELECT id_jadwal, id_mentor FROM jadwal_kelas
                WHERE id_jadwal IN :ids AND status = 1
            """).bindparams(bindparam("ids", expanding=True)), {"ids": list(id_jadwal_list)}).mappings().fetchall()
            return [dict(r) for r in rows]
    except SQLAlchemyError as e:
        print(f"[get_jadwal_aktif_list] Error: {e}")
        return None


def get_materi_by_jadwal_group(id_jadwal_list):
    """Lampiran gabungan: satu baris per materi + berapa jadwal dalam grup yang memakainya."""
    engine = get_connection()
    try:
        with engine.connect() as conn:
            rows = conn.execute(text("""
                SELECT m.id_materi, m.judul, m.tipe_materi, m.url_file, m.is_downloadable,
                       m.id_modul, mo.judul AS judul_modul, m.id_owner,
                       COUNT(DISTINCT jm.id_jadwal) AS jumlah_jadwal,
                       MIN(jm.created_at) AS created_at
                FROM jadwal_materi jm
                JOIN materi m ON m.id_materi = jm.id_materi AND m.status = 1
                LEFT JOIN modul mo ON mo.id_modul = m.id_modul
                WHERE jm.id_jadwal IN :ids AND jm.status = 1
                GROUP BY m.id_materi, m.judul, m.tipe_materi, m.url_file, m.is_downloadable, m.id_modul, mo.judul, m.id_owner
                ORDER BY MIN(jm.created_at) ASC, m.id_materi ASC
            """).bindparams(bindparam("ids", expanding=True)), {"ids": list(id_jadwal_list)}).mappings().fetchall()
            return [serialize_row(r) for r in rows]
    except SQLAlchemyError as e:
        print(f"[get_materi_by_jadwal_group] Error: {e}")
        return None


def insert_jadwal_materi_group(id_jadwal_list, id_materi_list, id_user):
    """Lampirkan semua materi ke semua jadwal dalam satu transaksi. Return jumlah baris baru."""
    engine = get_connection()
    now = get_wita()
    try:
        with engine.begin() as conn:
            inserted = 0
            for id_jadwal in id_jadwal_list:
                for id_materi in id_materi_list:
                    res = conn.execute(text("""
                        INSERT INTO jadwal_materi (id_jadwal, id_materi, status, created_by, created_at, updated_by, updated_at)
                        VALUES (:id_jadwal, :id_materi, 1, :id_user, :now, :id_user, :now)
                        ON CONFLICT (id_jadwal, id_materi) WHERE status = 1 DO NOTHING
                        RETURNING id_jadwal_materi
                    """), {"id_jadwal": id_jadwal, "id_materi": id_materi, "id_user": id_user, "now": now}).fetchone()
                    if res:
                        inserted += 1
            return inserted
    except SQLAlchemyError as e:
        print(f"[insert_jadwal_materi_group] Error: {e}")
        return None


def delete_jadwal_materi_group(id_jadwal_list, id_materi, id_user):
    """Lepas satu materi dari semua jadwal dalam grup. Return jumlah baris yang dilepas."""
    engine = get_connection()
    try:
        with engine.begin() as conn:
            return conn.execute(text("""
                UPDATE jadwal_materi
                SET status = 0, updated_by = :id_user, updated_at = :now
                WHERE id_jadwal IN :ids AND id_materi = :id_materi AND status = 1
            """).bindparams(bindparam("ids", expanding=True)), {
                "ids": list(id_jadwal_list), "id_materi": id_materi, "id_user": id_user, "now": get_wita()
            }).rowcount
    except SQLAlchemyError as e:
        print(f"[delete_jadwal_materi_group] Error: {e}")
        return None


"""#=== materi milik mentor (buat + nonaktifkan langsung dari jadwal) ===#"""
def get_materi_owner_map(id_materi_list):
    """{id_materi: {"id_owner", "id_modul"}} untuk materi aktif."""
    engine = get_connection()
    try:
        with engine.connect() as conn:
            rows = conn.execute(text("""
                SELECT id_materi, id_owner, id_modul FROM materi
                WHERE id_materi IN :ids AND status = 1
            """).bindparams(bindparam("ids", expanding=True)), {"ids": list(id_materi_list)}).mappings().fetchall()
            return {r["id_materi"]: {"id_owner": r["id_owner"], "id_modul": r["id_modul"]} for r in rows}
    except SQLAlchemyError as e:
        print(f"[get_materi_owner_map] Error: {e}")
        return None


def create_materi_and_attach(payload, id_jadwal_list, id_user):
    """Insert materi + lampirkan ke semua jadwal dalam SATU transaksi. Return {id_materi, judul}."""
    engine = get_connection()
    now = get_wita()
    try:
        with engine.begin() as conn:
            materi = conn.execute(text("""
                INSERT INTO materi (id_modul, id_owner, tipe_materi, judul, url_file, visibility, is_downloadable, status, created_at, updated_at)
                VALUES (:id_modul, :id_owner, :tipe_materi, :judul, :url_file, 'hold', :is_downloadable, 1, :now, :now)
                RETURNING id_materi, judul
            """), {**payload, "id_owner": id_user, "now": now}).mappings().fetchone()
            for id_jadwal in id_jadwal_list:
                conn.execute(text("""
                    INSERT INTO jadwal_materi (id_jadwal, id_materi, status, created_by, created_at, updated_by, updated_at)
                    VALUES (:id_jadwal, :id_materi, 1, :id_user, :now, :id_user, :now)
                """), {"id_jadwal": id_jadwal, "id_materi": materi["id_materi"], "id_user": id_user, "now": now})
            return dict(materi)
    except SQLAlchemyError as e:
        print(f"[create_materi_and_attach] Error: {e}")
        return None


def nonaktifkan_materi(id_materi, id_user):
    """Soft delete materi + lepas semua lampirannya. Return judul atau None."""
    engine = get_connection()
    now = get_wita()
    try:
        with engine.begin() as conn:
            row = conn.execute(text("""
                UPDATE materi SET status = 0, updated_at = :now
                WHERE id_materi = :id AND status = 1
                RETURNING judul
            """), {"id": id_materi, "now": now}).fetchone()
            if not row:
                return None
            conn.execute(text("""
                UPDATE jadwal_materi SET status = 0, updated_by = :id_user, updated_at = :now
                WHERE id_materi = :id AND status = 1
            """), {"id": id_materi, "id_user": id_user, "now": now})
            return row[0]
    except SQLAlchemyError as e:
        print(f"[nonaktifkan_materi] Error: {e}")
        return None


def get_jumlah_lampiran(id_jadwal_list, id_mentor=None):
    """{id_jadwal: jumlah materi aktif terlampir}. id_mentor diisi -> hanya jadwal milik mentor itu."""
    engine = get_connection()
    try:
        with engine.connect() as conn:
            query = """
                SELECT jm.id_jadwal, COUNT(DISTINCT jm.id_materi) AS jumlah
                FROM jadwal_materi jm
                JOIN materi m ON m.id_materi = jm.id_materi AND m.status = 1
                JOIN jadwal_kelas j ON j.id_jadwal = jm.id_jadwal AND j.status = 1
                WHERE jm.id_jadwal IN :ids AND jm.status = 1
            """
            params = {"ids": list(id_jadwal_list)}
            if id_mentor is not None:
                query += " AND j.id_mentor = :id_mentor"
                params["id_mentor"] = id_mentor
            query += " GROUP BY jm.id_jadwal"
            rows = conn.execute(text(query).bindparams(bindparam("ids", expanding=True)), params).fetchall()
            return {str(r[0]): int(r[1]) for r in rows}
    except SQLAlchemyError as e:
        print(f"[get_jumlah_lampiran] Error: {e}")
        return None
