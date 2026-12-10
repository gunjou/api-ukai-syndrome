# Fitur Booster — referensi

Booster = kelas intensif per batch, terpisah dari kelas reguler (paketkelas). Peserta booster tetap peserta reguler; booster menambah akses (jadwal, modul, tryout), tidak mengganti.
Swagger lengkap (payload/response): `GET /` atau namespace `booster` di Swagger UI service ini.

## Tabel (semua soft delete `status`)
| Tabel | Kolom kunci | Catatan |
|---|---|---|
| `booster` | `id_booster`, `id_batch`, `nama_booster`, `deskripsi` | nama unik per batch |
| `booster_peserta` | `id_booster`, `id_peserta` | peserta harus dari batch yang sama |
| `booster_mentor` | `id_booster`, `id_mentor` | |
| `booster_kelompok` | `id_booster_kelompok`, `id_booster`, nama | kelompok di dalam booster (OFFLINE) |
| `booster_kelompok_peserta` | `id_booster_kelompok`, `id_peserta` | peserta harus peserta aktif booster |
| `booster_modul` | `id_booster`, `id_modul` | akses materi |
| `booster_tryout` | `id_booster`, `id_tryout` | `UNIQUE(id_booster,id_tryout)`, index `id_tryout` |
| `jadwal_kelas` (+kolom) | `id_booster`, `id_booster_kelompok` | jadwal punya **tepat 1 target**: kelas / kelompok / booster / kelompok booster |
| `jadwal_import_detail` (+kolom) | `booster_raw`, `id_booster`, `id_booster_kelompok` | staging bulk import, tanpa FK |

## Aturan bisnis
- Jadwal target kelompok booster hanya **OFFLINE**; ONLINE ditolak.
- Mentor jadwal booster harus mentor booster tsb (cek juga di tukar/pindah jadwal → 403).
- Tryout eksklusif: dipakai kelas → tidak bisa ke booster, dan sebaliknya (409, juga di `/tryout/assign-to-class`).
- Hapus booster (cascade relasi) ditolak 400 bila masih ada jadwal mendatang.
- Mentor hanya melihat data booster yang ia ampu (404/403 selain itu); email & no_hp peserta disembunyikan untuk mentor.
- Ranking/leaderboard tryout booster: **belum ada** (todo).
- Frontend: admin, mentor, peserta sudah mendukung booster (2026-12-10); daftar file per FE: `PROGRESS.md` § Frontend Booster.

## Endpoint Flask (prefix `/booster`, role admin kecuali disebut)
| Method & path | Fungsi |
|---|---|
| `GET /booster` (`page,limit≤100,search,id_batch`), `POST /booster` | list (paginasi) / buat |
| `GET /booster/all` (`id_batch`) | dropdown |
| `GET/PUT/DELETE /booster/<id>` | detail / ubah / hapus (cascade) |
| `GET /booster/<id>/peserta-tersedia`, `POST /booster/<id>/peserta`, `DELETE /booster/peserta/<id_bp>` | peserta |
| `GET/POST /booster/<id>/kelompok`, `GET/PUT/DELETE /booster/kelompok/<id_bk>` | kelompok |
| `GET /booster/kelompok/<id_bk>/peserta-tersedia`, `POST .../peserta`, `DELETE /booster/kelompok/peserta/<id>` | peserta kelompok |
| `GET/POST /booster/<id>/mentor`, `DELETE /booster/mentor/<id_bm>` | mentor |
| `GET/POST /booster/<id>/modul`, `DELETE /booster/modul/<id_bmd>` | modul |
| `GET/POST /booster/<id>/tryout`, `DELETE /booster/tryout/<id_bt>` | tryout (409 bila konflik) |
| `POST /booster/bulk/import`, `GET /booster/bulk/template` | bulk peserta |
| **mentor** `GET /booster/mentor/me`, `GET /booster/mentor/me/<id>` | booster yang diampu + detail |

Endpoint lain yang mendukung booster (format respons lama tetap, kolom booster ditambah):
- Jadwal: `POST/PUT /jadwal` (target `id_booster` / `id_booster_kelompok`), `GET /jadwal` (+`id_booster`, `nama_booster`, `target_type`), bulk `POST /jadwal/bulk/validate` → `GET /jadwal/bulk/<import_id>` → commit (kolom template `nama_booster`, `nama_kelompok_booster`).
- Mentor: jadwal saya, absensi peserta jadwal booster, tukar/pindah jadwal (`q_jadwal_tukar.py`), payroll/slip.
- Tryout: `GET /tryout/list` (mentor: baris booster punya `id_booster`,`nama_booster`, `id_paketkelas=null`), `GET /hasil-tryout/mentor`, **baru** `GET /tryout/tunggakan/monitoring/booster?id_booster=&id_user=` (admin / mentor booster; format = versi per kelas).

## Peserta (Go v2)
Akses booster peserta: jadwal, lampiran, absensi/check-in, modul, materi, tryout (daftar, mulai, tunggakan). Lihat `../api-ukaisyndrome-v2/docs/PROGRESS.md`.
