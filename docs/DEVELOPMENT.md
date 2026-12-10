# Development — api-ukai-syndrome

## Menjalankan
- `venv/bin/python` (Python 3.10), dependency `requirements.txt`, konfigurasi `.env` (jangan ditampilkan).
- Dev server lokal dipakai di `http://127.0.0.1:5001` (debug, auto-reload saat file berubah). Dijalankan oleh user.
- Go peserta: `../api-ukaisyndrome-v2` di :8080 (user restart manual setelah perubahan Go).

## Konvensi
- Endpoint: `@<ns>.route`, `@jwt_required()`, `@role_required([...])`; respons `{"status","message","data"}`; kode: 400 validasi, 403 akses, 404 tidak ada, 409 konflik.
- Query: `text()` + parameter bind, tidak pernah f-string untuk nilai. Filter `status = 1`.
- Fitur baru: tambah fungsi/cabang baru; jangan ubah SQL lama kecuali terbukti identik.

## Cara uji aman (dipakai sepanjang fitur booster)
1. **Backup** file sebelum edit (scratchpad sesi).
2. **Lama vs baru pada data nyata**: muat modul lama dari backup via `importlib.util.spec_from_file_location`, panggil fungsi lama & baru dengan argumen nyata, bandingkan output (`==`; untuk urutan yang memang tidak deterministik, bandingkan per id).
3. **HTTP dengan data uji**: buat booster/jadwal/user uji berawalan `__T`, token via `create_access_token(identity=str(id), additional_claims={"role": ...})` dalam `api.app_context()`, panggil endpoint di :5001.
4. **Cleanup di `finally`**: hapus permanen data uji, cetak sisa (harus 0).
5. Uji Go: lihat `../api-ukaisyndrome-v2/docs/DEVELOPMENT.md` (sesi Redis peserta uji, server sementara :8090).

Skrip uji booster saat ini ada di scratchpad sesi (`test_booster_tahap*.py`) — sementara, bisa terhapus.
Tes pytest repo: `tests/` (`venv/bin/python -m pytest tests -q`).
