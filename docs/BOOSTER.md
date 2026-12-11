# Fitur Booster — referensi

Booster = kelas intensif per batch, terpisah dari kelas reguler (paketkelas). Peserta booster tetap peserta reguler; booster menambah akses (jadwal, modul, tryout), tidak mengganti.
Swagger lengkap (payload/response): `GET /` atau namespace `booster` di Swagger UI service ini.

## Tabel (semua soft delete `status`)
| Tabel | Kolom kunci | Catatan |
|---|---|---|
| `booster` | `id_booster`, `id_batch`, `nama_booster`, `deskripsi` | nama unik per batch |
| `booster_peserta` | `id_booster`, `id_peserta` | peserta harus dari batch yang sama |
| `booster_modul` | `id_booster`, `id_modul` | akses materi |
| `booster_tryout` | `id_booster`, `id_tryout` | `UNIQUE(id_booster,id_tryout)`, index `id_tryout` |
| `jadwal_kelas` (+kolom) | `id_booster` | jadwal punya **tepat 1 target**: kelas / kelompok / kelas private / booster |
| `jadwal_import_detail` (+kolom) | `booster_raw`, `id_booster` | staging bulk import, tanpa FK |

## Aturan bisnis
- Booster tidak punya kelompok (dihapus 2026-12-11): booster sendiri dianggap satu kelompok, jadwal booster bisa **ONLINE maupun OFFLINE**.
- Semua mentor aktif bisa mengajar di booster, sama seperti kelompok (tanpa assign mentor; tabel `booster_mentor` tidak dipakai lagi sejak 2026-12-11).
- Tryout eksklusif: dipakai kelas → tidak bisa ke booster, dan sebaliknya (409, juga di `/tryout/assign-to-class`).
- Hapus booster (cascade relasi) ditolak 400 bila masih ada jadwal mendatang.
- Mentor melihat semua booster aktif; email & no_hp peserta disembunyikan untuk mentor.
- Ranking/leaderboard tryout booster: **belum ada** (todo).
- Frontend: admin, mentor, peserta sudah mendukung booster (2026-12-10); daftar file per FE: `PROGRESS.md` § Frontend Booster.

## Endpoint Flask (prefix `/booster`, role admin kecuali disebut)
| Method & path | Fungsi |
|---|---|
| `GET /booster` (`page,limit≤100,search,id_batch`), `POST /booster` | list (paginasi) / buat |
| `GET /booster/all` (`id_batch`) | dropdown |
| `GET/PUT/DELETE /booster/<id>` | detail / ubah / hapus (cascade) |
| `GET /booster/<id>/peserta-tersedia`, `POST /booster/<id>/peserta`, `DELETE /booster/peserta/<id_bp>` | peserta |
| `GET/POST /booster/<id>/modul`, `DELETE /booster/modul/<id_bmd>` | modul |
| `GET/POST /booster/<id>/tryout`, `DELETE /booster/tryout/<id_bt>` | tryout (409 bila konflik) |
| `POST /booster/bulk/import`, `GET /booster/bulk/template` | bulk peserta |
| **mentor** `GET /booster/mentor/me`, `GET /booster/mentor/me/<id>` | semua booster aktif + detail |

Endpoint lain yang mendukung booster (format respons lama tetap, kolom booster ditambah):
- Jadwal: `POST/PUT /jadwal` (target `id_booster`), `GET /jadwal` (+`id_booster`, `nama_booster`, `target_type`), bulk `POST /jadwal/bulk/validate` → `GET /jadwal/bulk/<import_id>` → commit (kolom template `nama_booster`).
- Mentor: jadwal saya, absensi peserta jadwal booster, tukar/pindah jadwal (`q_jadwal_tukar.py`), payroll/slip.
- Tryout: `GET /tryout/list` (mentor: baris booster punya `id_booster`,`nama_booster`, `id_paketkelas=null`), `GET /hasil-tryout/mentor`, **baru** `GET /tryout/tunggakan/monitoring/booster?id_booster=&id_user=` (admin / mentor booster; format = versi per kelas).

## Peserta (Go v2)
Akses booster peserta: jadwal, lampiran, absensi/check-in, modul, materi, tryout (daftar, mulai, tunggakan). Lihat `../api-ukaisyndrome-v2/docs/PROGRESS.md`.

- Mentor boleh menambah materi ke modul yang terpasang di booster aktif (`is_mentor_of_modul` di `q_materi.py`).
