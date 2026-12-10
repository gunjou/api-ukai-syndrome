# api-ukai-syndrome — backend API admin & mentor (Flask)

Backend v1 platform UKAI Syndrome: admin (kelola batch, kelas, kelompok, booster, jadwal, tryout, payroll) dan mentor (jadwal, absensi, tukar jadwal, tryout). Peserta dilayani service Go `../api-ukaisyndrome-v2` (lihat CLAUDE.md di sana).

## Arsitektur
- Flask 3 + flask-restx (namespace per modul di `api/*.py`, didaftarkan di `api/__init__.py`), JWT (`flask_jwt_extended`) + `role_required([...])` (`api/utils`).
- Lapisan: endpoint `api/<modul>.py` → query `api/query/q_<modul>.py` (SQLAlchemy Core `text()`, raw SQL, PostgreSQL via `get_connection()`).
- Soft delete: `status = 1` aktif, `status = 0` nonaktif. Data jarang dihapus permanen.
- Skema DB: `TableDB.md` (lokal, di-gitignore) — grep nama tabel, jangan baca utuh.
- Peta frontend → backend:
  - `web-ukai-syndrome` (admin + UI mentor lama `Mentor.js`) → service ini.
  - `web-ukai-mentor` (aplikasi mentor baru) → service ini.
  - aplikasi peserta → Go v2.
- Fitur berjalan: **Booster** (kelas intensif di samping kelas reguler). Referensi: `docs/BOOSTER.md`.

## Batasan (jangan melebar)
- Kerjakan hanya yang ada di `docs/PROGRESS.md`. Ide baru → tawarkan sebagai opsi.
- **Endpoint & data yang sudah jalan tidak boleh berubah perilaku.** Fitur baru ditambah sebagai cabang/endpoint baru; ubah query lama hanya bila hasil lama dibuktikan identik (uji lama vs baru, lihat `docs/DEVELOPMENT.md`).
- Perubahan skema DB: berikan SQL ke user, **user yang menjalankan** manual, lalu konfirmasi.
- Jangan salin kode antar service/aplikasi (web-ukai-syndrome ↔ web-ukai-mentor); panggil API boleh.
- Tidak menambah dependency tanpa persetujuan.
- **Di luar cakupan sekarang**: ranking/leaderboard tryout booster, forum booster (todo, hanya bila client minta).

## Aturan kerja (wajib)
- **Konfirmasi dulu** sebelum apa pun yang mengubah kode/alur/data (edit, migrate, commit, uji yang menulis DB). Membaca file & query SELECT boleh.
- Data uji: boleh buat akun/data uji, **wajib dihapus permanen setelah uji** (cek sisa = 0). Data nonaktif lama tidak apa-apa.
- Jangan tampilkan isi `.env`.
- Respons singkat & sederhana, Bahasa Indonesia. **Setiap respons diakhiri opsi langkah berikutnya** (1/2/3).
- Backup file sebelum edit besar; laporkan hasil uji apa adanya (cek gagal dijelaskan: regresi vs ekspektasi tes keliru).

## Urutan baca
1. File ini. 2. `docs/PROGRESS.md` (Sekarang, Todo, Keputusan) — cukup untuk mulai.
3. Bila perlu: `docs/BOOSTER.md` (tabel, aturan, endpoint), `docs/DEVELOPMENT.md` (jalan, uji). `docs/log/` = arsip.

## Wajib setelah tiap tugas
- Perbarui `docs/PROGRESS.md` (Todo + handoff **Sekarang**). Jika menyentuh Go, perbarui juga PROGRESS di `../api-ukaisyndrome-v2`.
