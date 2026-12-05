from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from ..utils.config import get_connection, get_wita
from .q_materi import is_mentor_of_modul, get_materi_by_peserta_web, get_materi_by_mentor
from .q_kelasprivate import get_materi_private_by_user

# Nama tabel/kolom berasal dari dict ini saja (bukan input user), aman di f-string SQL.
JENIS = {
    "materi": {"table": "materi", "pk": "id_materi", "prefix": "materi"},
    "private": {"table": "materi_private", "pk": "id_materi_private", "prefix": "materi_private"},
}


def get_video_row(jenis, id_):
    t = JENIS[jenis]
    extra = "id_modul" if jenis == "materi" else "id_mentorship"
    engine = get_connection()
    try:
        with engine.connect() as conn:
            row = conn.execute(text(f"""
                SELECT {t['pk']} AS id, judul, tipe_materi, url_file, {extra}
                FROM {t['table']}
                WHERE {t['pk']} = :id AND status = 1
            """), {"id": id_}).mappings().fetchone()
            return dict(row) if row else None
    except SQLAlchemyError as e:
        print(f"[get_video_row] Error: {e}")
        return None


def can_manage_video(jenis, row, id_user, role):
    """Admin: semua. Mentor: reguler = mengampu modul, private = mentor dari mentorship."""
    if role == "admin":
        return True
    if role != "mentor":
        return False
    if jenis == "materi":
        return is_mentor_of_modul(id_user, row["id_modul"])
    engine = get_connection()
    try:
        with engine.connect() as conn:
            return conn.execute(text("""
                SELECT 1 FROM mentorship
                WHERE id_mentorship = :id_mentorship AND id_mentor = :id_user AND status = 1
            """), {"id_mentorship": row["id_mentorship"], "id_user": id_user}).first() is not None
    except SQLAlchemyError as e:
        print(f"[can_manage_video] Error: {e}")
        return False


def can_view_video(jenis, row, id_user, role):
    """Hak putar = hak kelola, ditambah peserta/mentor yang materinya muncul di daftar materi mereka."""
    if can_manage_video(jenis, row, id_user, role):
        return True
    if jenis == "materi" and role == "peserta":
        materi = get_materi_by_peserta_web(id_user)
    elif jenis == "materi" and role == "mentor":
        materi = get_materi_by_mentor(id_user)
    elif jenis == "private" and role == "peserta":
        materi = get_materi_private_by_user(int(id_user), "video")
    else:
        return False
    pk = "id_materi" if jenis == "materi" else "id_materi_private"
    return any(m.get(pk) == row["id"] for m in materi)


def update_url_file(jenis, id_, url_file):
    t = JENIS[jenis]
    engine = get_connection()
    try:
        with engine.begin() as conn:
            row = conn.execute(text(f"""
                UPDATE {t['table']}
                SET url_file = :url_file, updated_at = :now
                WHERE {t['pk']} = :id AND status = 1
                RETURNING {t['pk']} AS id, judul
            """), {"id": id_, "url_file": url_file, "now": get_wita()}).mappings().fetchone()
            return dict(row) if row else None
    except SQLAlchemyError as e:
        print(f"[update_url_file] Error: {e}")
        return None


def get_active_r2_urls(jenis):
    """Semua url_file r2:// milik materi yang masih aktif (status=1)."""
    t = JENIS[jenis]
    engine = get_connection()
    with engine.connect() as conn:
        rows = conn.execute(text(f"""
            SELECT url_file FROM {t['table']}
            WHERE status = 1 AND url_file LIKE 'r2://%'
        """)).scalars().all()
        return set(rows)


def get_r2_usage():
    """{url_file r2://: [{jenis, id, judul}]} dari materi aktif kedua tabel."""
    usage = {}
    engine = get_connection()
    with engine.connect() as conn:
        for jenis, t in JENIS.items():
            rows = conn.execute(text(f"""
                SELECT {t['pk']} AS id, judul, url_file FROM {t['table']}
                WHERE status = 1 AND url_file LIKE 'r2://%'
            """)).mappings().all()
            for r in rows:
                usage.setdefault(r["url_file"], []).append({"jenis": jenis, "id": r["id"], "judul": r["judul"]})
    return usage
