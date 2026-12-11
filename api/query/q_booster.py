from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from ..utils.helper import serialize_value
from ..utils.config import get_connection, get_wib


# ============================================================================ #
#                               #ANCHOR - HELPER                               #
# ============================================================================ #

def is_nama_booster_exists(id_batch, nama_booster, exclude_id_booster=None):
    engine = get_connection()

    try:
        with engine.connect() as conn:
            query = """
                SELECT 1
                FROM booster
                WHERE id_batch = :id_batch
                  AND LOWER(nama_booster) = LOWER(:nama_booster)
                  AND status = 1
            """

            params = {
                "id_batch": id_batch,
                "nama_booster": nama_booster
            }

            if exclude_id_booster is not None:
                query += " AND id_booster <> :exclude_id_booster"
                params["exclude_id_booster"] = exclude_id_booster

            return bool(conn.execute(text(query), params).fetchone())

    except SQLAlchemyError as e:
        print(f"[is_nama_booster_exists] Error: {e}")
        return False


def count_peserta_booster(id_booster):
    engine = get_connection()

    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT COUNT(*)
                FROM booster_peserta bp
                INNER JOIN users u
                    ON u.id_user = bp.id_peserta
                   AND u.status = 1
                WHERE bp.id_booster = :id_booster
                  AND bp.status = 1
            """), {
                "id_booster": id_booster
            }).scalar()

            return result or 0

    except SQLAlchemyError as e:
        print(f"[count_peserta_booster] Error: {e}")
        return 0


def has_upcoming_jadwal_booster(id_booster):
    """Jadwal aktif mendatang milik booster."""
    engine = get_connection()

    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT 1
                FROM jadwal_kelas j
                WHERE j.id_booster = :id_booster
                  AND j.status = 1
                  AND COALESCE(j.tanggal_reschedule, j.tanggal) >= :today
                LIMIT 1
            """), {
                "id_booster": id_booster,
                "today": get_wib().date()
            }).fetchone()

            return bool(result)

    except SQLAlchemyError as e:
        print(f"[has_upcoming_jadwal_booster] Error: {e}")
        return False



# ============================================================================ #
#                          #ANCHOR - MANAJEMEN BOOSTER                         #
# ============================================================================ #

def get_all_booster(id_batch=None, search=None, page=1, limit=20):
    engine = get_connection()

    try:
        with engine.connect() as conn:
            where_clause = "WHERE bs.status = 1"
            params = {}

            if id_batch is not None:
                where_clause += " AND bs.id_batch = :id_batch"
                params["id_batch"] = id_batch

            if search and search.strip():
                where_clause += """
                    AND (
                        bs.nama_booster ILIKE :search
                        OR b.nama_batch ILIKE :search
                    )
                """
                params["search"] = f"%{search.strip()}%"

            total = conn.execute(
                text(f"""
                    SELECT COUNT(*)
                    FROM booster bs
                    LEFT JOIN batch b ON b.id_batch = bs.id_batch
                    {where_clause}
                """),
                params
            ).scalar() or 0

            params["limit"] = limit
            params["offset"] = (page - 1) * limit

            result = conn.execute(
                text(f"""
                    SELECT
                        bs.id_booster, bs.id_batch, b.nama_batch, bs.nama_booster, bs.deskripsi,
                        COALESCE(pst.jumlah_peserta, 0) AS jumlah_peserta,
                        bs.status, bs.created_at, bs.updated_at
                    FROM booster bs
                    LEFT JOIN batch b
                        ON b.id_batch = bs.id_batch
                    LEFT JOIN (
                        SELECT bp.id_booster, COUNT(*) AS jumlah_peserta
                        FROM booster_peserta bp
                        INNER JOIN users u
                            ON u.id_user = bp.id_peserta
                           AND u.status = 1
                        WHERE bp.status = 1
                        GROUP BY bp.id_booster
                    ) pst
                        ON pst.id_booster = bs.id_booster
                    {where_clause}
                    ORDER BY b.nama_batch ASC, bs.nama_booster ASC, bs.id_booster ASC
                    LIMIT :limit
                    OFFSET :offset
                """),
                params
            ).mappings().fetchall()

            total_page = (total + limit - 1) // limit if total > 0 else 0

            return {
                "data": [serialize_value(row) for row in result],
                "total": total,
                "page": page,
                "limit": limit,
                "total_page": total_page
            }

    except SQLAlchemyError as e:
        print(f"[get_all_booster] Error: {e}")
        raise


def get_dropdown_booster(id_batch=None):
    engine = get_connection()

    try:
        with engine.connect() as conn:
            query = """
                SELECT bs.id_booster, bs.nama_booster, bs.id_batch, b.nama_batch
                FROM booster bs
                LEFT JOIN batch b
                    ON b.id_batch = bs.id_batch
                WHERE bs.status = 1
            """

            params = {}

            if id_batch is not None:
                query += " AND bs.id_batch = :id_batch"
                params["id_batch"] = id_batch

            query += " ORDER BY bs.nama_booster ASC"

            result = conn.execute(text(query), params).mappings().fetchall()

            return [serialize_value(row) for row in result]

    except SQLAlchemyError as e:
        print(f"[get_dropdown_booster] Error: {e}")
        raise


def get_booster_by_id(id_booster):
    engine = get_connection()

    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT
                    bs.id_booster, bs.id_batch, b.nama_batch, bs.nama_booster, bs.deskripsi,
                    bs.status, bs.created_at, bs.updated_at
                FROM booster bs
                LEFT JOIN batch b
                    ON b.id_batch = bs.id_batch
                WHERE bs.id_booster = :id_booster
                  AND bs.status = 1
            """), {
                "id_booster": id_booster
            }).mappings().fetchone()

            return serialize_value(result) if result else None

    except SQLAlchemyError as e:
        print(f"[get_booster_by_id] Error: {e}")
        return None


def insert_booster(payload):
    engine = get_connection()

    try:
        with engine.begin() as conn:
            result = conn.execute(text("""
                INSERT INTO booster (
                    id_batch, nama_booster, deskripsi, status, created_at, updated_at
                )
                VALUES (
                    :id_batch, :nama_booster, :deskripsi, 1, :now, :now
                )
                RETURNING id_booster
            """), {
                **payload,
                "now": get_wib()
            }).scalar()

        if not result:
            return None

        return get_booster_by_id(result)

    except SQLAlchemyError as e:
        print(f"[insert_booster] Error: {e}")
        return None


def update_booster(payload):
    engine = get_connection()

    try:
        with engine.begin() as conn:
            result = conn.execute(text("""
                UPDATE booster
                SET
                    id_batch = :id_batch,
                    nama_booster = :nama_booster,
                    deskripsi = :deskripsi,
                    updated_at = :now
                WHERE id_booster = :id_booster
                  AND status = 1
                RETURNING id_booster
            """), {
                **payload,
                "now": get_wib()
            }).scalar()

        if not result:
            return None

        return get_booster_by_id(result)

    except SQLAlchemyError as e:
        print(f"[update_booster] Error: {e}")
        return None


def delete_booster(id_booster):
    """Soft delete booster beserta peserta, modul, dan tryout-nya."""
    engine = get_connection()

    try:
        with engine.begin() as conn:
            now = get_wib()
            params = {"id_booster": id_booster, "now": now}

            result = conn.execute(text("""
                UPDATE booster
                SET status = 0, updated_at = :now
                WHERE id_booster = :id_booster
                  AND status = 1
                RETURNING id_booster
            """), params).scalar()

            if not result:
                return False

            for table in ("booster_peserta", "booster_modul", "booster_tryout"):
                conn.execute(text(f"""
                    UPDATE {table}
                    SET status = 0, updated_at = :now
                    WHERE id_booster = :id_booster
                      AND status = 1
                """), params)

            return True

    except SQLAlchemyError as e:
        print(f"[delete_booster] Error: {e}")
        return False



# ============================================================================ #
#                          #ANCHOR - PESERTA BOOSTER                           #
# ============================================================================ #

def get_peserta_booster(id_booster):
    engine = get_connection()

    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT
                    bp.id_booster_peserta, bp.id_peserta,
                    u.nama, u.nickname, u.email, u.no_hp,
                    (
                        SELECT STRING_AGG(DISTINCT pk.nama_kelas, ', ' ORDER BY pk.nama_kelas)
                        FROM pesertakelas pks
                        INNER JOIN paketkelas pk
                            ON pk.id_paketkelas = pks.id_paketkelas
                           AND pk.status = 1
                        WHERE pks.id_user = bp.id_peserta
                          AND pks.status = 1
                          AND pk.id_batch = bs.id_batch
                    ) AS nama_kelas,
                    bp.created_at
                FROM booster_peserta bp
                INNER JOIN booster bs
                    ON bs.id_booster = bp.id_booster
                   AND bs.status = 1
                INNER JOIN users u
                    ON u.id_user = bp.id_peserta
                   AND u.role = 'peserta'
                   AND u.status = 1
                WHERE bp.id_booster = :id_booster
                  AND bp.status = 1
                ORDER BY u.nama ASC
            """), {
                "id_booster": id_booster
            }).mappings().fetchall()

            return [serialize_value(row) for row in result]

    except SQLAlchemyError as e:
        print(f"[get_peserta_booster] Error: {e}")
        raise


def get_peserta_tersedia_booster(id_batch, id_booster, search=None):
    engine = get_connection()

    try:
        with engine.connect() as conn:
            where_clause = ""
            params = {
                "id_batch": id_batch,
                "id_booster": id_booster
            }

            if search and search.strip():
                where_clause = """
                    AND (
                        u.nama ILIKE :search
                        OR u.email ILIKE :search
                        OR pk.nama_kelas ILIKE :search
                    )
                """
                params["search"] = f"%{search.strip()}%"

            # Peserta kelas pada batch tsb yang bukan peserta booster ini.
            # Peserta booster lain tetap tampil (bisa dipindahkan).
            result = conn.execute(
                text(f"""
                    SELECT
                        u.id_user AS id_peserta, u.nama, u.nickname, u.email,
                        STRING_AGG(DISTINCT pk.nama_kelas, ', ' ORDER BY pk.nama_kelas) AS nama_kelas,
                        bl.id_booster AS id_booster_saat_ini,
                        bl.nama_booster AS nama_booster_saat_ini
                    FROM pesertakelas pks
                    INNER JOIN paketkelas pk
                        ON pk.id_paketkelas = pks.id_paketkelas
                       AND pk.status = 1
                       AND pk.id_batch = :id_batch
                    INNER JOIN users u
                        ON u.id_user = pks.id_user
                       AND u.role = 'peserta'
                       AND u.status = 1
                    LEFT JOIN LATERAL (
                        SELECT bs.id_booster, bs.nama_booster
                        FROM booster_peserta bp
                        INNER JOIN booster bs
                            ON bs.id_booster = bp.id_booster
                           AND bs.status = 1
                        WHERE bp.id_peserta = u.id_user
                          AND bp.status = 1
                          AND bs.id_batch = :id_batch
                        ORDER BY bp.updated_at DESC
                        LIMIT 1
                    ) bl ON TRUE
                    WHERE pks.status = 1
                      AND bl.id_booster IS DISTINCT FROM :id_booster
                      {where_clause}
                    GROUP BY u.id_user, u.nama, u.nickname, u.email,
                             bl.id_booster, bl.nama_booster
                    ORDER BY (bl.id_booster IS NOT NULL) ASC, u.nama ASC
                """),
                params
            ).mappings().fetchall()

            return [serialize_value(row) for row in result]

    except SQLAlchemyError as e:
        print(f"[get_peserta_tersedia_booster] Error: {e}")
        raise


def assign_peserta_booster(id_booster, id_batch, list_id_peserta):
    engine = get_connection()

    try:
        with engine.begin() as conn:

            # Lock per batch: cegah 2 request paralel memasukkan peserta
            # yang sama ke 2 booster berbeda dalam batch yang sama
            conn.execute(text("""
                SELECT pg_advisory_xact_lock(hashtext('booster'), :id_batch)
            """), {
                "id_batch": id_batch
            })

            # 1. Peserta harus terdaftar di kelas pada batch booster tsb
            valid_peserta = set(conn.execute(text("""
                SELECT DISTINCT pks.id_user
                FROM pesertakelas pks
                INNER JOIN paketkelas pk
                    ON pk.id_paketkelas = pks.id_paketkelas
                   AND pk.status = 1
                   AND pk.id_batch = :id_batch
                INNER JOIN users u
                    ON u.id_user = pks.id_user
                   AND u.role = 'peserta'
                   AND u.status = 1
                WHERE pks.status = 1
                  AND pks.id_user = ANY(:list_id_peserta)
            """), {
                "id_batch": id_batch,
                "list_id_peserta": list_id_peserta
            }).scalars().all())

            # 2. Booster aktif peserta di batch yang sama (booster lain = dipindah)
            existing_rows = conn.execute(text("""
                SELECT bp.id_peserta, bs.id_booster
                FROM booster_peserta bp
                INNER JOIN booster bs
                    ON bs.id_booster = bp.id_booster
                   AND bs.status = 1
                WHERE bp.status = 1
                  AND bs.id_batch = :id_batch
                  AND bp.id_peserta = ANY(:list_id_peserta)
            """), {
                "id_batch": id_batch,
                "list_id_peserta": list_id_peserta
            }).mappings().fetchall()

            existing_peserta = {row["id_peserta"]: row["id_booster"] for row in existing_rows}

            errors = []

            for id_peserta in list_id_peserta:
                if id_peserta not in valid_peserta:
                    errors.append({
                        "id_peserta": id_peserta,
                        "message": "Peserta tidak terdaftar pada kelas di batch booster ini"
                    })
                elif existing_peserta.get(id_peserta) == id_booster:
                    errors.append({
                        "id_peserta": id_peserta,
                        "message": "Peserta sudah terdaftar di booster ini"
                    })

            if errors:
                return {"status": "INVALID", "errors": errors}

            now = get_wib()

            # 3. Keluarkan dari booster lama
            moved = {p: b for p, b in existing_peserta.items() if b != id_booster}

            if moved:
                moved_peserta = list(moved.keys())

                conn.execute(text("""
                    UPDATE booster_peserta bp
                    SET status = 0, updated_at = :now
                    FROM booster bs
                    WHERE bs.id_booster = bp.id_booster
                      AND bs.id_batch = :id_batch
                      AND bp.status = 1
                      AND bp.id_booster <> :id_booster
                      AND bp.id_peserta = ANY(:moved_peserta)
                """), {
                    "id_batch": id_batch,
                    "id_booster": id_booster,
                    "moved_peserta": moved_peserta,
                    "now": now
                })

            # 4. Insert baru / aktifkan baris lama (UNIQUE id_booster + id_peserta)
            rows = conn.execute(text("""
                INSERT INTO booster_peserta (
                    id_booster, id_peserta, status, created_at, updated_at
                )
                SELECT :id_booster, p, 1, :now, :now
                FROM UNNEST(CAST(:list_id_peserta AS BIGINT[])) AS p
                ON CONFLICT (id_booster, id_peserta)
                DO UPDATE SET status = 1, updated_at = EXCLUDED.updated_at
                RETURNING (xmax <> 0) AS reactivated
            """), {
                "id_booster": id_booster,
                "list_id_peserta": list_id_peserta,
                "now": now
            }).scalars().all()

            return {
                "status": "SUCCESS",
                "inserted_rows": len(list_id_peserta),
                "moved_rows": len(moved),
                "reactivated_rows": sum(1 for r in rows if r)
            }

    except SQLAlchemyError as e:
        print(f"[assign_peserta_booster] Error: {e}")
        return None


def get_booster_peserta_by_id(id_booster_peserta):
    engine = get_connection()

    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT
                    bp.id_booster_peserta, bp.id_booster, bs.nama_booster,
                    bp.id_peserta, u.nama, u.nickname,
                    bp.status, bp.created_at, bp.updated_at
                FROM booster_peserta bp
                INNER JOIN booster bs
                    ON bs.id_booster = bp.id_booster
                   AND bs.status = 1
                INNER JOIN users u
                    ON u.id_user = bp.id_peserta
                WHERE bp.id_booster_peserta = :id_booster_peserta
                  AND bp.status = 1
            """), {
                "id_booster_peserta": id_booster_peserta
            }).mappings().fetchone()

            return serialize_value(result) if result else None

    except SQLAlchemyError as e:
        print(f"[get_booster_peserta_by_id] Error: {e}")
        return None


def delete_booster_peserta(id_booster_peserta):
    """Keluarkan peserta dari booster."""
    engine = get_connection()

    try:
        with engine.begin() as conn:
            now = get_wib()

            row = conn.execute(text("""
                UPDATE booster_peserta
                SET status = 0, updated_at = :now
                WHERE id_booster_peserta = :id_booster_peserta
                  AND status = 1
                RETURNING id_booster, id_peserta
            """), {
                "id_booster_peserta": id_booster_peserta,
                "now": now
            }).fetchone()

            return row is not None

    except SQLAlchemyError as e:
        print(f"[delete_booster_peserta] Error: {e}")
        return False



# ============================================================================ #
#                       #ANCHOR - MODUL & TRYOUT BOOSTER                       #
# ============================================================================ #

# Tabel relasi booster yang strukturnya sama: (id_booster, <kolom>) UNIQUE + status
BOOSTER_RELASI = {
    "modul": {"table": "booster_modul", "pk": "id_booster_modul", "col": "id_modul"},
    "tryout": {"table": "booster_tryout", "pk": "id_booster_tryout", "col": "id_tryout"},
}


def get_booster_modul(id_booster):
    engine = get_connection()

    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT bm.id_booster_modul, bm.id_modul, m.judul, m.deskripsi, m.visibility, bm.created_at
                FROM booster_modul bm
                INNER JOIN modul m
                    ON m.id_modul = bm.id_modul
                   AND m.status = 1
                WHERE bm.id_booster = :id_booster
                  AND bm.status = 1
                ORDER BY m.judul ASC
            """), {"id_booster": id_booster}).mappings().fetchall()

            return [serialize_value(row) for row in result]

    except SQLAlchemyError as e:
        print(f"[get_booster_modul] Error: {e}")
        raise


def assign_booster_relasi(jenis, id_booster, list_id):
    """Tambah/aktifkan kembali mentor atau modul pada booster. Return (inserted, reactivated) atau None."""
    cfg = BOOSTER_RELASI[jenis]
    engine = get_connection()

    try:
        with engine.begin() as conn:
            rows = conn.execute(text(f"""
                INSERT INTO {cfg['table']} (id_booster, {cfg['col']}, status, created_at, updated_at)
                SELECT :id_booster, x, 1, :now, :now
                FROM UNNEST(CAST(:list_id AS BIGINT[])) AS x
                ON CONFLICT (id_booster, {cfg['col']})
                DO UPDATE SET status = 1, updated_at = EXCLUDED.updated_at
                RETURNING (xmax <> 0) AS reactivated
            """), {
                "id_booster": id_booster,
                "list_id": list_id,
                "now": get_wib()
            }).scalars().all()

            return len(rows), sum(1 for r in rows if r)

    except SQLAlchemyError as e:
        print(f"[assign_booster_relasi:{jenis}] Error: {e}")
        return None


def get_booster_tryout(id_booster):
    engine = get_connection()

    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT
                    bt.id_booster_tryout, bt.id_tryout, t.judul, t.jumlah_soal, t.durasi,
                    t.max_attempt, t.visibility, t.access_start_at, t.access_end_at, bt.created_at
                FROM booster_tryout bt
                INNER JOIN tryout t
                    ON t.id_tryout = bt.id_tryout
                   AND t.status = 1
                WHERE bt.id_booster = :id_booster
                  AND bt.status = 1
                ORDER BY t.judul ASC
            """), {"id_booster": id_booster}).mappings().fetchall()

            return [serialize_value(row) for row in result]

    except SQLAlchemyError as e:
        print(f"[get_booster_tryout] Error: {e}")
        raise


def is_valid_tryout(id_tryout):
    engine = get_connection()

    with engine.connect() as conn:
        return conn.execute(text("""
            SELECT 1 FROM tryout WHERE id_tryout = :id AND status = 1
        """), {"id": id_tryout}).fetchone() is not None


def is_tryout_dipakai_kelas(id_tryout):
    """Tryout booster harus khusus: tidak boleh sedang dipakai kelas reguler."""
    engine = get_connection()

    with engine.connect() as conn:
        return conn.execute(text("""
            SELECT 1 FROM to_paketkelas WHERE id_tryout = :id AND status = 1 LIMIT 1
        """), {"id": id_tryout}).fetchone() is not None


def is_tryout_dipakai_booster(id_tryout):
    engine = get_connection()

    with engine.connect() as conn:
        return conn.execute(text("""
            SELECT 1
            FROM booster_tryout bt
            INNER JOIN booster bs ON bs.id_booster = bt.id_booster AND bs.status = 1
            WHERE bt.id_tryout = :id AND bt.status = 1
            LIMIT 1
        """), {"id": id_tryout}).fetchone() is not None


def get_active_booster_relasi_ids(jenis, id_booster, list_id):
    """Id mentor/modul yang sudah aktif di booster (untuk validasi duplikat)."""
    cfg = BOOSTER_RELASI[jenis]
    engine = get_connection()

    try:
        with engine.connect() as conn:
            return set(conn.execute(text(f"""
                SELECT {cfg['col']} FROM {cfg['table']}
                WHERE id_booster = :id_booster AND status = 1 AND {cfg['col']} = ANY(:list_id)
            """), {"id_booster": id_booster, "list_id": list_id}).scalars().all())

    except SQLAlchemyError as e:
        print(f"[get_active_booster_relasi_ids:{jenis}] Error: {e}")
        raise


def delete_booster_relasi(jenis, id_relasi):
    cfg = BOOSTER_RELASI[jenis]
    engine = get_connection()

    try:
        with engine.begin() as conn:
            result = conn.execute(text(f"""
                UPDATE {cfg['table']}
                SET status = 0, updated_at = :now
                WHERE {cfg['pk']} = :id
                  AND status = 1
                RETURNING {cfg['pk']}
            """), {"id": id_relasi, "now": get_wib()}).scalar()

            return result is not None

    except SQLAlchemyError as e:
        print(f"[delete_booster_relasi:{jenis}] Error: {e}")
        return False



# ============================================================================ #
#                  #ANCHOR - BULK IMPORT PESERTA BOOSTER                       #
# ============================================================================ #
# Format & normalisasi file mengikuti bulk import kelompok (dipakai ulang, tidak diubah)

import io
import csv

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from .q_kelompok import (
    normalize_text, normalize_key, normalize_header, read_bulk_kelompok_file,
    EMAIL_REGEX, BULK_MAX_ROWS
)

BOOSTER_BULK_TEMPLATE_HEADERS = ["nama_booster", "email"]

BOOSTER_BULK_HEADER_ALIASES = {
    "nama_booster": "nama_booster",
    "booster": "nama_booster",
    "email": "email",
    "e_mail": "email",
    "email_peserta": "email"
}


def import_bulk_booster(file, filename, id_batch, dry_run=False):

    # 1. Baca file
    try:
        df = read_bulk_kelompok_file(file, filename)
    except ValueError as e:
        return {"status": "FILE_INVALID", "message": str(e)}
    except Exception as e:
        print(f"[import_bulk_booster] Read Error: {e}")
        return {"status": "FILE_INVALID", "message": "File tidak dapat dibaca, pastikan format sesuai template"}

    # 2. Validasi header
    column_map = {}

    for column in df.columns:
        target = BOOSTER_BULK_HEADER_ALIASES.get(normalize_header(column))

        if target and target not in column_map:
            column_map[target] = column

    for required in ("nama_booster", "email"):
        if required not in column_map:
            return {"status": "FILE_INVALID", "message": f"Kolom {required} wajib ada"}

    # 3. Ambil baris (header = baris 1)
    rows = []

    for index, record in enumerate(df.to_dict("records")):
        row = {
            "row": index + 2,
            "nama_booster": normalize_text(record.get(column_map["nama_booster"])),
            "email": normalize_text(record.get(column_map["email"]))
        }

        if row["nama_booster"] or row["email"]:
            rows.append(row)

    if not rows:
        return {"status": "FILE_INVALID", "message": "File tidak memiliki data"}

    if len(rows) > BULK_MAX_ROWS:
        return {"status": "FILE_INVALID", "message": f"Jumlah data maksimal {BULK_MAX_ROWS} baris per file"}

    # 4. Validasi & simpan dalam satu transaction
    engine = get_connection()

    try:
        with engine.begin() as conn:

            conn.execute(text("SELECT pg_advisory_xact_lock(hashtext('booster'), :id_batch)"), {"id_batch": id_batch})

            booster_map = {
                normalize_key(r["nama_booster"]): dict(r)
                for r in conn.execute(text("""
                    SELECT id_booster, nama_booster FROM booster
                    WHERE id_batch = :id_batch AND status = 1
                """), {"id_batch": id_batch}).mappings().fetchall()
            }

            peserta_by_id = {}
            email_map = {}

            for r in conn.execute(text("""
                SELECT DISTINCT u.id_user, u.nama, u.email
                FROM pesertakelas pks
                INNER JOIN paketkelas pk
                    ON pk.id_paketkelas = pks.id_paketkelas
                   AND pk.status = 1
                   AND pk.id_batch = :id_batch
                INNER JOIN users u
                    ON u.id_user = pks.id_user
                   AND u.role = 'peserta'
                   AND u.status = 1
                WHERE pks.status = 1
            """), {"id_batch": id_batch}).mappings().fetchall():
                peserta_by_id[r["id_user"]] = dict(r)
                email_key = normalize_key(r["email"])

                if email_key:
                    email_map.setdefault(email_key, []).append(r["id_user"])

            # Booster aktif peserta di batch
            existing_booster = {
                r["id_peserta"]: dict(r)
                for r in conn.execute(text("""
                    SELECT bp.id_peserta, bs.id_booster, bs.nama_booster
                    FROM booster_peserta bp
                    INNER JOIN booster bs ON bs.id_booster = bp.id_booster AND bs.status = 1
                    WHERE bp.status = 1 AND bs.id_batch = :id_batch
                """), {"id_batch": id_batch}).mappings().fetchall()
            }

            errors, skipped, to_process = [], [], []
            seen_peserta = {}

            for row in rows:
                messages = []
                id_peserta = booster = None

                # --- booster ---
                if not row["nama_booster"]:
                    messages.append("nama_booster wajib diisi")
                else:
                    booster = booster_map.get(normalize_key(row["nama_booster"]))

                    if not booster:
                        messages.append(f"Booster '{row['nama_booster']}' tidak ditemukan pada batch ini")

                # --- peserta ---
                email_key = normalize_key(row["email"])

                if not email_key:
                    messages.append("Email peserta wajib diisi")
                elif not EMAIL_REGEX.match(row["email"]):
                    messages.append(f"Format email '{row['email']}' tidak valid")
                else:
                    matches = email_map.get(email_key, [])

                    if not matches:
                        messages.append(f"Peserta dengan email '{row['email']}' tidak ditemukan pada kelas di batch ini")
                    elif len(matches) > 1:
                        messages.append(f"Email '{row['email']}' terdaftar pada lebih dari satu peserta")
                    else:
                        id_peserta = matches[0]

                # --- duplikat di file ---
                if id_peserta is not None:
                    if id_peserta in seen_peserta:
                        messages.append(f"Peserta sudah muncul di baris {seen_peserta[id_peserta]}")
                    else:
                        seen_peserta[id_peserta] = row["row"]

                # --- keanggotaan yang sudah ada ---
                insert_booster = False

                if id_peserta is not None and booster:
                    current = existing_booster.get(id_peserta)

                    if current and current["id_booster"] != booster["id_booster"]:
                        messages.append(f"Peserta sudah terdaftar di booster {current['nama_booster']}")
                    else:
                        insert_booster = not current

                if messages:
                    errors.append({**row, "messages": messages})
                elif not insert_booster:
                    skipped.append({**row, "message": "Peserta sudah terdaftar di booster ini"})
                else:
                    peserta = peserta_by_id[id_peserta]
                    to_process.append({
                        "row": row["row"],
                        "id_booster": booster["id_booster"],
                        "nama_booster": booster["nama_booster"],
                        "id_peserta": id_peserta,
                        "nama": peserta["nama"],
                        "email": peserta["email"],
                        "insert_booster": insert_booster
                    })

            summary = {
                "total_rows": len(rows),
                "valid_rows": len(to_process) + len(skipped),
                "invalid_rows": len(errors)
            }

            if errors:
                return {"status": "INVALID", **summary, "errors": errors}

            per_booster = {}

            for item in to_process:
                per_booster[item["nama_booster"]] = per_booster.get(item["nama_booster"], 0) + 1

            result = {
                **summary,
                "skipped_rows": len(skipped),
                "per_booster": [{"nama_booster": n, "jumlah": j} for n, j in per_booster.items()],
                "skipped": skipped
            }

            if dry_run:
                return {"status": "VALID", **result, "will_insert_rows": len(to_process), "preview": to_process}

            now = get_wib()

            booster_pairs = [(i["id_booster"], i["id_peserta"]) for i in to_process if i["insert_booster"]]

            if booster_pairs:
                conn.execute(text("""
                    INSERT INTO booster_peserta (id_booster, id_peserta, status, created_at, updated_at)
                    SELECT b, p, 1, :now, :now
                    FROM UNNEST(CAST(:b AS BIGINT[]), CAST(:p AS BIGINT[])) AS t(b, p)
                    ON CONFLICT (id_booster, id_peserta)
                    DO UPDATE SET status = 1, updated_at = EXCLUDED.updated_at
                """), {"b": [b for b, _ in booster_pairs], "p": [p for _, p in booster_pairs], "now": now})

            return {
                "status": "SUCCESS",
                **result,
                "inserted_rows": len(to_process),
                "inserted_booster_rows": len(booster_pairs)
            }

    except SQLAlchemyError as e:
        print(f"[import_bulk_booster] Error: {e}")
        return None


def build_template_booster(id_batch=None, file_format="xlsx"):
    daftar = []

    if id_batch is not None:
        engine = get_connection()

        with engine.connect() as conn:
            daftar = conn.execute(text("""
                SELECT bs.nama_booster
                FROM booster bs
                WHERE bs.id_batch = :id_batch AND bs.status = 1
                ORDER BY bs.nama_booster ASC
            """), {"id_batch": id_batch}).fetchall()

    contoh_booster = daftar[0][0] if daftar else "Booster A"

    contoh_rows = [
        [contoh_booster, "peserta1@email.com"],
        [contoh_booster, "peserta2@email.com"]
    ]

    if file_format == "csv":
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(BOOSTER_BULK_TEMPLATE_HEADERS)
        writer.writerows(contoh_rows)

        return io.BytesIO(output.getvalue().encode("utf-8-sig")), "template_import_booster.csv", "text/csv"

    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor="1F4E78")

    wb = Workbook()

    # Sheet 1: Import (harus sheet pertama, import membaca sheet_name=0)
    ws = wb.active
    ws.title = "Import"
    ws.append(BOOSTER_BULK_TEMPLATE_HEADERS)

    for row in contoh_rows:
        ws.append(row)

    for cell in ws[1]:
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center")

    for col in ("A", "B"):
        ws.column_dimensions[col].width = 32

    ws.freeze_panes = "A2"

    # Sheet 2: Daftar Booster + dropdown booster
    if daftar:
        ws_daftar = wb.create_sheet("Daftar Booster")
        ws_daftar.append(["nama_booster"])

        for cell in ws_daftar[1]:
            cell.font = header_font
            cell.fill = header_fill

        ws_daftar.column_dimensions["A"].width = 35

        for (nama_booster,) in daftar:
            ws_daftar.append([nama_booster])

        nama_booster_unik = list(dict.fromkeys(d[0] for d in daftar))
        ws_daftar["D1"] = "booster_unik"
        ws_daftar.column_dimensions["D"].width = 35

        for i, nama in enumerate(nama_booster_unik, start=2):
            ws_daftar[f"D{i}"] = nama

        dv = DataValidation(
            type="list",
            formula1=f"='Daftar Booster'!$D$2:$D${len(nama_booster_unik) + 1}",
            allow_blank=True,
            showErrorMessage=True,
            errorTitle="Booster tidak valid",
            error="Pilih nama booster dari daftar"
        )
        ws.add_data_validation(dv)
        dv.add(f"A2:A{BULK_MAX_ROWS + 1}")

    ws_petunjuk = wb.create_sheet("Petunjuk")
    ws_petunjuk.column_dimensions["A"].width = 100

    for line in [
        "PETUNJUK IMPORT PESERTA BOOSTER",
        "",
        "1. Isi data pada sheet 'Import'. Jangan mengubah nama kolom pada baris pertama.",
        "2. nama_booster wajib diisi dan harus sama dengan booster yang terdaftar pada batch.",
        "3. email wajib diisi dan harus milik peserta yang terdaftar di kelas pada batch tersebut.",
        "4. Satu peserta hanya boleh muncul satu kali dan hanya boleh berada di satu booster per batch.",
        "5. Peserta yang sudah terdaftar di booster yang sama akan dilewati (tidak dianggap error).",
        "6. Huruf besar/kecil dan spasi berlebih tidak berpengaruh pada pencocokan.",
        f"7. Maksimal {BULK_MAX_ROWS} baris per file. Jika ada satu baris error, tidak ada data yang disimpan.",
        "8. Hapus baris contoh sebelum mengunggah file."
    ]:
        ws_petunjuk.append([line])

    ws_petunjuk["A1"].font = Font(bold=True, size=12)

    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)

    return buffer, "template_import_booster.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"



# ============================================================================ #
#                     #ANCHOR - VALIDASI JADWAL BOOSTER                        #
# ============================================================================ #

def get_booster_by_mentor(id_mentor):
    """Daftar semua booster aktif (semua mentor bisa mengajar), beserta jumlah peserta dan modul."""
    engine = get_connection()

    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT
                    bs.id_booster, bs.id_batch, b.nama_batch, bs.nama_booster, bs.deskripsi,
                    (
                        SELECT COUNT(*)
                        FROM booster_peserta bp
                        INNER JOIN users u ON u.id_user = bp.id_peserta AND u.status = 1
                        WHERE bp.id_booster = bs.id_booster AND bp.status = 1
                    ) AS jumlah_peserta,
                    (
                        SELECT COUNT(*)
                        FROM booster_modul bmd
                        INNER JOIN modul m ON m.id_modul = bmd.id_modul AND m.status = 1
                        WHERE bmd.id_booster = bs.id_booster AND bmd.status = 1
                    ) AS jumlah_modul
                FROM booster bs
                LEFT JOIN batch b
                    ON b.id_batch = bs.id_batch
                WHERE bs.status = 1
                ORDER BY b.nama_batch ASC, bs.nama_booster ASC, bs.id_booster ASC
            """), {"id_mentor": id_mentor}).mappings().fetchall()

            return [serialize_value(row) for row in result]

    except SQLAlchemyError as e:
        print(f"[get_booster_by_mentor] Error: {e}")
        raise


def is_peserta_aktif_booster(id_peserta, id_booster):
    engine = get_connection()

    with engine.connect() as conn:
        return conn.execute(text("""
            SELECT 1 FROM booster_peserta
            WHERE id_peserta = :p AND id_booster = :b AND status = 1
        """), {"p": id_peserta, "b": id_booster}).fetchone() is not None
