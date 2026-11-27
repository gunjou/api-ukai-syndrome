import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from api.query import q_peserta  # noqa: E402


class FakeConn:
    """Balas query berdasarkan isi SQL; catat semua INSERT."""

    def __init__(self, users=(), kelas=(), userbatch=()):
        self.users = list(users)          # dict: id_user, email, nama
        self.kelas = list(kelas)          # dict: nama_kelas, id_paketkelas, id_batch (hasil query DB)
        self.userbatch = set(userbatch)   # (id_user, id_batch)
        self.inserts = []
        self.sqls = []
        self.next_id = 100

    def execute(self, stmt, params=None):
        sql = str(stmt)
        self.sqls.append(sql)
        res = MagicMock()
        if "FROM users" in sql:
            res.mappings.return_value.all.return_value = self.users
        elif "FROM paketkelas" in sql:
            res.mappings.return_value.all.return_value = self.kelas
        elif "FROM userbatch" in sql:
            hit = (params["id_user"], params["id_batch"]) in self.userbatch
            res.first.return_value = (1,) if hit else None
        elif "INSERT INTO users" in sql:
            self.next_id += 1
            self.inserts.append(("users", self.next_id))
            res.mappings.return_value.fetchone.return_value = {
                "id_user": self.next_id, "nama": params["nama"], "email": params["email"]}
        elif "INSERT INTO pesertakelas" in sql:
            self.inserts.append(("pesertakelas", params["id_user"], params["id_paketkelas"]))
        elif "INSERT INTO userbatch" in sql:
            self.inserts.append(("userbatch", params["id_user"], params["id_batch"]))
        return res


def run(conn, peserta_list):
    engine = MagicMock()
    engine.begin.return_value.__enter__.return_value = conn
    with patch.object(q_peserta, "get_connection", return_value=engine), \
         patch.object(q_peserta, "generate_password_hash", return_value="x"):
        return q_peserta.insert_bulk_peserta(peserta_list)


def row(email, kelas="Kelas A", nama="Budi"):
    return {"nama": nama, "email": email, "no_hp": "0812", "kelas": kelas}


KELAS_A_BARU = {"nama_kelas": "kelas a", "id_paketkelas": 20, "id_batch": 2}


def test_query_kelas_filter_batch_aktif_dan_ambil_terbaru():
    conn = FakeConn(kelas=[KELAS_A_BARU])
    run(conn, [row("a@x.com")])
    sql = next(s for s in conn.sqls if "FROM paketkelas" in s)
    assert "JOIN batch b" in sql and "b.status = 1" in sql
    assert "DISTINCT ON" in sql and "id_paketkelas DESC" in sql


def test_user_baru_masuk_kelas_dan_batch_hasil_query():
    conn = FakeConn(kelas=[KELAS_A_BARU])
    res = run(conn, [row("baru@x.com")])
    assert len(res["inserted"]) == 1 and res["duplicates"] == []
    uid = res["inserted"][0]["id_user"]
    assert ("pesertakelas", uid, 20) in conn.inserts
    assert ("userbatch", uid, 2) in conn.inserts


def test_kelas_hanya_di_batch_tidak_aktif_ditolak():
    conn = FakeConn(kelas=[])  # query tidak mengembalikan kelas dari batch nonaktif
    res = run(conn, [row("baru@x.com")])
    assert res["invalid_kelas"] == [{"kelas": "kelas a"}]
    assert conn.inserts == []


def test_user_lama_belum_di_batch_dimasukkan_tanpa_buat_user():
    lama = {"id_user": 7, "email": "lama@x.com", "nama": "Lama"}
    conn = FakeConn(users=[lama], kelas=[KELAS_A_BARU], userbatch={(7, 1)})  # hanya di batch lama
    res = run(conn, [row("lama@x.com")])
    assert res["inserted"] == [{"id_user": 7, "nama": "Lama", "email": "lama@x.com"}]
    assert not any(i[0] == "users" for i in conn.inserts)
    assert ("pesertakelas", 7, 20) in conn.inserts
    assert ("userbatch", 7, 2) in conn.inserts


def test_user_lama_sudah_di_batch_jadi_duplikat():
    lama = {"id_user": 7, "email": "lama@x.com", "nama": "Lama"}
    conn = FakeConn(users=[lama], kelas=[KELAS_A_BARU], userbatch={(7, 2)})
    res = run(conn, [row("LAMA@x.com")])
    assert res["inserted"] == []
    assert res["duplicates"] == [{"nama": "Budi", "email": "LAMA@x.com"}]
    assert conn.inserts == []
