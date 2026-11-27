"""
Uji tukar/pindah jadwal di DB asli TANPA menyimpan apa pun:
semua operasi berjalan di dalam satu transaksi luar yang selalu di-ROLLBACK.
Sengaja TIDAK diawali "test_" agar tidak ikut terkumpul oleh pytest,
karena skrip ini terhubung ke DB di .env (data asli).

Jalankan manual: venv/bin/python tests/manual_tukar_pindah_rollback.py
"""
import sys
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import text  # noqa: E402

from api.utils import config  # noqa: E402
from api.query import q_jadwal_tukar as qt  # noqa: E402

real_engine = config.get_connection()
conn = real_engine.connect()
outer = conn.begin()


class FakeEngine:
    """begin()/connect() memakai SAVEPOINT di koneksi yang sama."""

    @contextmanager
    def begin(self):
        sp = conn.begin_nested()
        try:
            yield conn
            sp.commit()
        except Exception:
            sp.rollback()
            raise

    connect = begin


qt.get_connection = lambda: FakeEngine()

results = []


def check(name, cond, info=""):
    results.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info and not cond else ""))


def expect_error(name, fn, code=None):
    try:
        fn()
        check(name, False, "tidak ada error")
    except qt.TukarError as e:
        check(name, code is None or e.code == code, f"{e.code} {e.message}")


def mentor_of(id_jadwal):
    return conn.execute(text("SELECT id_mentor FROM jadwal_kelas WHERE id_jadwal=:i"), {"i": id_jadwal}).scalar()


def find_source():
    """Cari grup jadwal masa depan yang punya kandidat mentor pindah."""
    rows = conn.execute(text(f"""
        SELECT DISTINCT ON (j.id_mentor, {qt.EFF_TANGGAL}, {qt.EFF_MULAI})
               j.id_jadwal, j.id_mentor
        FROM jadwal_kelas j
        WHERE j.status = 1 AND j.id_mentor IS NOT NULL
          AND ({qt.EFF_TANGGAL} + {qt.EFF_MULAI}) > now() AT TIME ZONE 'Asia/Jakarta' + interval '1 hour'
        ORDER BY j.id_mentor, {qt.EFF_TANGGAL}, {qt.EFF_MULAI}
        LIMIT 200
    """)).mappings().all()
    for r in rows:
        try:
            k = qt.get_kandidat_mentor_pindah(r["id_mentor"], r["id_jadwal"])
        except qt.TukarError:
            continue
        if k["kandidat"]:
            return r, k
    return None, None


try:
    src, kand = find_source()
    if not src:
        print("SKIP: tidak ada grup jadwal masa depan dengan kandidat mentor")
        sys.exit(1)

    A = src["id_mentor"]
    ids_asal = kand["grup_asal"]["id_jadwal_list"]
    B = kand["kandidat"][0]["id_mentor"]
    print(f"Data uji: mentor A={A}, grup asal={ids_asal}, mentor B={B}, total kandidat={len(kand['kandidat'])}")

    check("kandidat tidak memuat diri sendiri", all(c["id_mentor"] != A for c in kand["kandidat"]))

    # ---------- validasi ----------
    expect_error("pindah ke diri sendiri ditolak", lambda: qt.create_tukar_request(
        A, ids_asal[0], jenis=qt.JENIS_PINDAH, id_mentor_tujuan=A), 400)
    expect_error("pindah ke mentor tidak ada ditolak", lambda: qt.create_tukar_request(
        A, ids_asal[0], jenis=qt.JENIS_PINDAH, id_mentor_tujuan=-1), 404)
    expect_error("pindah jadwal milik orang lain ditolak", lambda: qt.create_tukar_request(
        B, ids_asal[0], jenis=qt.JENIS_PINDAH, id_mentor_tujuan=A), 403)

    # ---------- ajukan -> terima ----------
    res = qt.create_tukar_request(A, ids_asal[0], alasan="uji", jenis=qt.JENIS_PINDAH, id_mentor_tujuan=B)
    rid = res["id_request"]
    check("create PINDAH status PENDING", res["status"] == "PENDING" and res["jenis"] == "PINDAH")
    check("create PINDAH grup_tujuan null", res["grup_tujuan"] is None)
    sisi = conn.execute(text("SELECT sisi, COUNT(*) FROM jadwal_tukar_request_detail WHERE id_request=:r GROUP BY sisi"),
                        {"r": rid}).all()
    check("detail hanya sisi ASAL", dict(sisi) == {"ASAL": len(ids_asal)}, str(sisi))

    expect_error("grup yang sama tidak bisa diajukan dua kali", lambda: qt.create_tukar_request(
        A, ids_asal[0], jenis=qt.JENIS_PINDAH, id_mentor_tujuan=B), 409)

    lst = qt.get_tukar_requests(B, "mentor", tipe="masuk", status="PENDING")
    item = next((x for x in lst["data"] if x["id_request"] == rid), None)
    check("muncul di request masuk B", item is not None)
    check("list: jenis & arah benar", item and item["jenis"] == "PINDAH" and item["arah"] == "masuk" and item["grup_tujuan"] is None)

    det = qt.get_tukar_request_detail(rid, A, "mentor")
    check("detail mentor A ok", det and det["arah"] == "keluar" and len(det["grup_asal"]["jadwal"]) == len(ids_asal))
    det_admin = qt.get_tukar_request_detail(rid, 0, "admin")
    check("detail admin ada log", det_admin and len(det_admin["log"]) == 1)

    expect_error("A tidak bisa menerima request sendiri", lambda: qt.accept_tukar_request(rid, A), 403)

    acc = qt.accept_tukar_request(rid, B, "oke")
    check("terima -> DITERIMA", acc["status"] == "DITERIMA" and acc["jadwal_ke_mentor_pengaju"] == [])
    check("semua jadwal grup pindah ke B", all(mentor_of(i) == B for i in ids_asal))
    left_A = conn.execute(text("SELECT COUNT(*) FROM jadwal_kelas WHERE id_jadwal = ANY(:ids) AND id_mentor=:a"),
                          {"ids": ids_asal, "a": A}).scalar()
    check("A tidak lagi punya jadwal tsb", left_A == 0)
    expect_error("terima dua kali ditolak", lambda: qt.accept_tukar_request(rid, B), 409)
    logs = qt.get_tukar_logs(id_request=rid)
    check("log DIAJUKAN + DITERIMA", [l["aksi"] for l in logs["data"]] == ["DITERIMA", "DIAJUKAN"])

    # ---------- tolak & batal: grup sekarang milik B -> ajukan ke kandidat resmi C ----------
    C = qt.get_kandidat_mentor_pindah(B, ids_asal[0])["kandidat"][0]["id_mentor"]
    A_orig = A
    A = C
    r2 = qt.create_tukar_request(B, ids_asal[0], jenis=qt.JENIS_PINDAH, id_mentor_tujuan=A)["id_request"]
    expect_error("B tidak bisa menolak request sendiri", lambda: qt.reject_tukar_request(r2, B), 403)
    check("tolak -> DITOLAK", qt.reject_tukar_request(r2, A, "tidak")["status"] == "DITOLAK")
    check("jadwal tetap milik B setelah ditolak", all(mentor_of(i) == B for i in ids_asal))

    r3 = qt.create_tukar_request(B, ids_asal[0], jenis=qt.JENIS_PINDAH, id_mentor_tujuan=A)["id_request"]
    expect_error("A tidak bisa membatalkan (bukan pengaju)", lambda: qt.cancel_tukar_request(r3, A), 403)
    check("batal -> DIBATALKAN", qt.cancel_tukar_request(r3, B)["status"] == "DIBATALKAN")

    # ---------- kadaluarsa: PINDAH dengan tujuan NULL tetap bisa expire ----------
    r4 = qt.create_tukar_request(B, ids_asal[0], jenis=qt.JENIS_PINDAH, id_mentor_tujuan=A)["id_request"]
    conn.execute(text("UPDATE jadwal_tukar_request SET tanggal_asal = DATE '2000-01-01' WHERE id_request=:r"), {"r": r4})
    qt.expire_pending_lewat(conn)
    st = conn.execute(text("SELECT status FROM jadwal_tukar_request WHERE id_request=:r"), {"r": r4}).scalar()
    check("PINDAH lewat waktu -> KADALUARSA", st == "KADALUARSA", st)

    A = A_orig

    # ---------- regresi TUKAR ----------
    tukar_done = False
    for r in conn.execute(text(f"""
        SELECT DISTINCT ON (j.id_mentor) j.id_jadwal, j.id_mentor FROM jadwal_kelas j
        WHERE j.status = 1 AND ({qt.EFF_TANGGAL} + {qt.EFF_MULAI}) > now() AT TIME ZONE 'Asia/Jakarta' + interval '1 hour'
        ORDER BY j.id_mentor, {qt.EFF_TANGGAL} LIMIT 100
    """)).mappings().all():
        try:
            kt = qt.get_kandidat_tukar(r["id_mentor"], r["id_jadwal"])
        except qt.TukarError:
            continue
        if not kt["kandidat"]:
            continue
        c = kt["kandidat"][0]
        ra = qt.create_tukar_request(r["id_mentor"], r["id_jadwal"], c["id_jadwal_list"][0])
        check("TUKAR create jenis=TUKAR", ra["jenis"] == "TUKAR" and ra["grup_tujuan"] is not None)
        acc = qt.accept_tukar_request(ra["id_request"], c["id_mentor"])
        check("TUKAR terima: asal->B", all(mentor_of(i) == c["id_mentor"] for i in acc["jadwal_ke_mentor_tujuan"]))
        check("TUKAR terima: tujuan->A", all(mentor_of(i) == r["id_mentor"] for i in acc["jadwal_ke_mentor_pengaju"]))
        tukar_done = True
        break
    if not tukar_done:
        print("SKIP regresi TUKAR: tidak ada pasangan kandidat")

finally:
    outer.rollback()
    conn.close()
    print("\nROLLBACK selesai, tidak ada data yang tersimpan.")

failed = [n for n, ok in results if not ok]
print(f"\n{len(results) - len(failed)}/{len(results)} PASS")
sys.exit(1 if failed else 0)
