# Progres — api-ukai-syndrome (Flask)

## Sekarang
- **2026-12-31: Landing 4 selesai di `../v2-landing-ukaisyndrome`, belum di-commit/deploy** — SSR, data dari `GET /landing…` disimpan ±1 menit; semua 21 bagian `konten` wajib terisi (jalankan `landing_konten_awal.sql`), kalau tidak situs menjawab 503. Cara pasang: `docs/deploy.md` di repo itu. Lanjut: Landing 5.
- **2026-12-30: Landing 2b selesai, belum di-commit/deploy** — susunan `isi` tiap bagian `landing_konten` kini diperiksa (`KONTEN` di `api/landing.py`; nama isian = `tampilanSitus.js` di `web-ukai-syndrome`). Tanda `{…}` yang tidak dikenal dan tujuan tautan yang tidak aman ditolak. Isi awal (semua teks landing sekarang): `docs/sql/2026-12-30_landing_konten_awal.sql`, **belum dijalankan**, dijalankan user; aman diulang (tidak menimpa). Tidak bergantung urutan deploy.
- **2026-12-30: landing page dikelola dari admin** (permintaan user; frontend `../v2-landing-ukaisyndrome`). SQL 10 tabel `landing_*` **sudah dijalankan user di DB asli** dan dicek (10 tabel): `docs/sql/2026-12-30_landing_tabel.sql`. Zona waktu DB = UTC, jadi `created_at`/`updated_at`/`terbit_pada` wajib diisi backend (`get_wib()`). **Backend selesai** (`api/landing.py`, `api/query/q_landing.py`, uji `tests/test_landing.py` di Postgres sementara); di-commit dan di-deploy user 2026-12-30; tabel kini berisi data contoh (lihat PROGRESS `web-ukai-syndrome`), wajib diganti data asli sebelum rilis; gambar landing masuk kategori CDN `assets` (keputusan user; CDN menolak kategori `landing`), sudah diuji user. Langkah berikutnya: user memeriksa → menu admin (tahap 3).
- **2026-12-29: absensi peserta yang dihapus bisa dicatat ulang.** Aturan unik `(id_jadwal, id_peserta)` diganti indeks parsial `uq_absensi_peserta_aktif` (`status = 1`); sudah dijalankan di DB asli, tanpa perubahan kode. SQL & rollback: `docs/sql/2026-12-29_absensi_peserta_unik_aktif.sql`.
- **2026-12-18: foto bukti hadir mentor** (permintaan user, untuk detail jadwal offline di web-ukai-mentor). `GET /absensi/mentor/<id_jadwal>/status` ditambah `evidence_checkin_url` & `evidence_checkout_url`; kolom lain tetap (lama vs baru sama di 40 jadwal). Tanpa perubahan skema DB. Sudah di-deploy (info user).
- **2026-12-18: PDF rekap kehadiran kelas** memuat email kecil di bawah nama (`e_rekap_kelas.py`, permintaan user). Belum di-commit/push/deploy; pytest `test_rekap_kelas.py` 10 lulus.
- **2026-12-18: data menu Kelas web-ukai-mentor** (di-commit, belum di-push/deploy; tanpa perubahan skema DB). Kontrak: `../web-ukai-mentor/docs/API.md` bagian E.
  - Rekap kelas & kelompok kini memakai satu CTE (`REKAP_*` di `q_absensi.py`). Perubahan angka yang disetujui user: sesi tanpa check-in mentor dan tanpa catatan = `belum_dicatat` (bukan Alpha, tidak masuk persentase); sesi kelompok dihitung sejak peserta bergabung, ditambah sesi yang sudah punya catatan.
  - Susulan langsung dihitung hadir tanpa verifikasi (keputusan user); verifikasi menyusul.
  - Baru: `/absensi/rekap/{kelas,kelompok}/<id>/{sesi,peserta/<id_peserta>}`, `/materi/progress/monitoring/<id_user>`. Monitoring materi menampilkan peserta walau kelasnya belum punya materi; tunggakan tryout mengabaikan tryout yang aksesnya belum dimulai.
- **2026-12-17: kebutuhan refactor web-ukai-mentor** (sudah di-deploy). Baru: `GET /absensi/rekap/kelompok/<id>?bulan=` (mentor dengan jadwal aktif di kelompok; hitungan sama dengan rekap kelas, ditambah `email` & `nama_batch`). Akses `/tryout/tunggakan/monitoring` dan `/materi/progress/monitoring` kini admin + wali kelas kelas itu (keputusan user), mentor lain 403; tunggakan booster tidak berubah. pytest 143 lulus, SQL rekap dicocokkan dengan data nyata (SELECT saja). ⚠️ Deploy bersamaan dengan FE mentor baru: halaman lamanya akan 403 untuk mentor non-wali.
- **2026-12-11: kelompok booster dihapus total** (booster = satu kelompok, jadwal ONLINE/OFFLINE langsung ke booster). Endpoint `/booster/.../kelompok` dihapus; target jadwal `id_booster_kelompok`, kolom import `nama_kelompok`/`nama_kelompok_booster` dihapus; query jadwal/absensi/payroll/tukar tidak join `booster_kelompok` lagi. Uji HTTP :5001 19/19 PASS, pytest 134, smoke 152 GET (3 error 500 lama: `/kelas-private/user-selection`, `/materi/progress/monitoring` tanpa parameter wajib — bukan regresi). SQL DROP sudah dijalankan user di DB dev (tabel & kolom kelompok booster hilang, constraint target dibuat ulang); uji ulang 19/19 PASS. Di-commit & push 2026-12-11.
- **2026-12-11: booster tanpa assign mentor** (seperti kelompok). Semua mentor aktif bisa dijadwalkan di booster; cek `booster_mentor` dihapus dari jadwal (buat/edit grup/bulk/tukar), tryout & hasil tryout mentor, tunggakan, `/booster/mentor/me`. Endpoint admin `/booster/<id>/mentor` & `DELETE /booster/mentor/<id>` dihapus; tab Mentor di FE admin dihapus. Mentor bisa tambah materi ke modul booster aktif. Tabel `booster_mentor` sudah di-drop user di DB dev. **Uji API 12/12 PASS** (skrip `scratchpad/test_booster_tanpa_mentor.py`, Flask test client, sisa data uji 0), pytest 134 passed, query kandidat tukar/pindah jalan. Uji browser admin OK (tab Mentor hilang, tambah modul OK, form jadwal Booster menampilkan semua mentor). Di-commit & push 2026-12-11. Saat deploy: kode dulu, baru DROP TABLE di prod.
- Status: **fitur Booster selesai end-to-end** — backend Flask + Go, FE admin, FE mentor, FE peserta. Semua diuji (regresi backend 2026-12-09, uji browser FE 2026-12-10). Sisa data uji 0.
- **Di-commit 2026-12-10 di semua repo** (Flask, Go, 3 FE; sudah di-push ke origin/main). File milik user yang sengaja tidak di-commit (mis. `api/auth.py`, `.xlsx`, URL dev lokal) dibiarkan.
- ⚠️ `web-ukai-syndrome/src/utils/Api.jsx` & `web-ukai-mentor/src/utils/api.js` berisi URL dev lokal — jangan ikut commit. Tiap FE kini punya `CLAUDE.md` + `docs/PROGRESS.md`.
- Langkah persis berikutnya: deploy manual oleh user (urutan: skema DB → Flask → Go → FE admin/mentor/peserta). Opsional: pindahkan skrip uji ke repo.
- Backup file sebelum edit FE ada di scratchpad sesi (bisa terhapus): `backup_fe1`, `backup_fe1c`, `backup_fe1d`, `backup_mentor2`, `backup_peserta`.

## Roadmap Booster
1. [x] Backend Flask (tahap 1–4a, A, B, C, C2)
2. [x] Backend Go peserta (4d, C) — lihat `../api-ukaisyndrome-v2/docs/PROGRESS.md`
3. [x] Frontend admin, mentor, peserta (2026-12-10)
4. [ ] Commit [x] 2026-12-10 → push [x] → deploy (manual user)

## Todo
- [x] Landing 1: user menjalankan SQL tabel `landing_*`
- [x] Landing 2: backend — publik `/landing`, `/landing/alumni`, `/landing/artikel`, `/landing/artikel/<slug>`; admin `/landing/admin/...` + upload gambar CDN (admin saja, cek jenis & ukuran)
- [x] Landing 2b: periksa susunan `isi` tiap kunci `landing_konten` di backend
- [ ] Landing: user menjalankan `docs/sql/2026-12-30_landing_konten_awal.sql`
- [ ] Landing: legal dicabut dari backend (keputusan user: statis di kode landing), sudah di-commit & push. Deploy backend DULU, baru user menjalankan `docs/sql/2026-12-30_landing_legal_hapus.sql` (drop `landing_legal`); terbalik = `GET /landing` error 500
- [x] Landing 3: menu "Landing Page" di `web-ukai-syndrome` (3a Data Landing, 3b Artikel, 3c Tampilan Situs)
- [x] Landing 4: `v2-landing-ukaisyndrome` pindah ke SSR + ambil data dari API
- [ ] Landing 5: isi konten awal (data contoh tidak ikut), uji, rilis
- [ ] Verifikasi absensi susulan oleh mentor/admin (kolom `status_verifikasi` sudah ada; data lama tersimpan `menunggu_verifikasi`)
- [ ] Rekap kehadiran: peserta yang pindah **kelas** masih dihitung seperti dulu (sesi sebelum bergabung = Alpha); kelompok sudah diperbaiki
- [x] Commit semua repo 2026-12-10
- [x] Push 2026-12-10
- [ ] Deploy (manual oleh user)
- [ ] Belum diuji end-to-end di UI (risiko minor, disepakati tidak diuji): bulk upload peserta/jadwal booster (admin); tampilan booster di Tukar Jadwal admin & mentor, Daftar Absen, Payroll; filter booster Schedules untuk mentor non-wali kelas; export PDF mentor berisi jadwal booster
- [ ] (opsional) `GET /tryout/list` role peserta belum memuat tryout booster — hanya perlu bila UI peserta lama di `web-ukai-syndrome` masih dipakai
- [ ] (opsional) pindahkan skrip uji booster dari scratchpad ke `tests/booster/` (scratchpad bisa terhapus)
- [ ] Ditunda, hanya bila client minta: ranking/leaderboard tryout booster (terpisah dari reguler), forum booster, monitoring booster di admin (Monitoring Materi, tunggakan tryout), laporan/rekap tryout booster di admin, Materi Progress & Rekap Kelas booster di FE mentor (backend belum ada)

## Frontend Booster (ringkas, karena repo FE tidak punya docs)
- **Admin** `web-ukai-syndrome/src`: `App.js` (route `/booster`, `/booster/:idBooster`), `components/admin/Header.jsx` (menu Booster), `pages/admin/DaftarBooster.jsx`, `pages/admin/booster/*` (DetailBooster 5 tab), `modal/ImportKelompokModal.jsx` (prop `resource`), `jadwal/jadwalTarget.js`, `jadwal/BoosterTargetFields.jsx`, `jadwal/modal/TambahJadwalForm.jsx`, `EditJadwalV2Form.jsx`, `jadwal/Daftarjadwal.jsx` (filter `b:<id>`), `jadwal/Daftarabsen.jsx` (cari), `jadwal/PertukaranJadwalAdmin.jsx`, `modal/DetailPayrollModal.jsx` (badge oranye).
- **Mentor** `web-ukai-mentor/src`: `utils/target.js` baru (`getBoosterName`, `getClassFilterKey`) dipakai ±15 tampilan jadwal/absensi/dashboard/PDF; `SchedulePage` + `ScheduleCalendar` (filter & hitungan kelas booster); `services/participantService.js` (`getMentorClassesWithBooster`, id picker `b<id>` → `/booster/mentor/me/<id>` & `/tryout/tunggakan/monitoring/booster`) dipakai Peserta & Tunggakan Tryout.
- **Peserta** `web-ukai-peserta/src`: `services/schedule.service.ts` (fallback nama booster), `types/schedule.ts` (field booster). Modul & tryout booster tampil otomatis dari Go.
- Prinsip: nama booster hanya fallback setelah `nama_kelas`/`nama_kelompok` → tampilan data lama identik.

## Selesai
- 2026-12 Tahap 1: CRUD booster, peserta, kelompok (+peserta), mentor, modul, bulk import peserta (`api/booster.py`, `q_booster.py`)
- 2026-12 Tahap 2: jadwal untuk target booster / kelompok booster (`q_jadwal.py`, `jadwal.py`)
- 2026-12 Tahap 3: absensi & payroll booster (`q_absensi.py`, `q_payroll.py`, `e_slip_payroll.py`); fix bug lama update status absensi
- 2026-12 Tahap 4a: jadwal & absensi sisi mentor; tukar/pindah jadwal booster (`q_jadwal_tukar.py`); `GET /jadwal` admin memuat kolom booster
- 2026-12 A: `GET /booster/mentor/me`, `/booster/mentor/me/<id>`
- 2026-12 B: bulk import jadwal booster (`q_jadwal_bulk.py`; kolom staging `booster_raw`, `id_booster`, `id_booster_kelompok`)
- 2026-12 C: tabel `booster_tryout` + endpoint; tryout eksklusif kelas ⟂ booster (409)
- 2026-12-09 C2: tryout booster di `/tryout/list` & `/hasil-tryout/mentor` (mentor); `GET /tryout/tunggakan/monitoring/booster`
- 2026-12-09 Regresi lengkap semua tahap
- 2026-12-09 FE admin 1a–1c: menu & detail booster, import peserta, jadwal booster (tambah/edit/filter)
- 2026-12-10 FE admin 1d: booster di Daftar Absen (cari), Tukar Jadwal, Payroll
- 2026-12-10 FE mentor 2a–2c: nama booster di jadwal/absensi/dashboard/PDF, filter Schedules, pilihan booster di Peserta & Tunggakan Tryout
- 2026-12-10 FE peserta: nama jadwal booster; modul booster terverifikasi tampil

## Keputusan
- Landing: konten dari service v1 ini (bukan `v2-api-ukaisyndrome`), semua teks/gambar diatur admin; SSR dengan cache ±1 menit agar SEO ikut berubah tanpa build ulang; tiap tahap menunggu persetujuan user.
- Booster terpisah dari kelas reguler (tabel `booster_*` sendiri), bukan memakai paketkelas — agar data & alur kelas lama tidak terdampak.
- Pola "booster-only": akses booster hanya ditambah untuk item yang tidak terjangkau jalur kelas — output lama (termasuk duplikat lama) tetap identik.
- Tryout eksklusif: tryout milik kelas tidak boleh di-assign ke booster & sebaliknya (409) — menghindari hasil/ranking tercampur.
- Ranking tryout booster tidak digabung dengan reguler; ditunda sampai client minta.
- Jadwal ONLINE tidak boleh menargetkan kelompok booster (kelompok hanya OFFLINE).
- Hapus booster ditolak (400) bila masih ada jadwal mendatang.
- FE: nama booster selalu fallback setelah nama kelas/kelompok (data lama tidak berubah); tiap FE punya helper sendiri (tidak saling salin kode).
- Path mentor memakai `/booster/mentor/me` (dulu karena `/booster/mentor/<int>` dipakai DELETE; DELETE itu sudah dihapus 2026-12-11).
- 2026-12-11: booster tidak memakai assign mentor — semua mentor bisa mengajar (seperti kelompok); konsekuensi: semua mentor melihat semua booster aktif & tryout booster.
