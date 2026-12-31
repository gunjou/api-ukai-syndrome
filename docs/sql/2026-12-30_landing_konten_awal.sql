-- Isi awal menu admin "Tampilan Situs": semua teks, menu, dan SEO yang tampil di landing page per 2026-12-30.
-- Aman dijalankan ulang: bagian yang sudah ada (sudah diubah admin) tidak ditimpa.
-- Jalankan dengan: psql -v ON_ERROR_STOP=1 -f <file ini>
BEGIN;
INSERT INTO landing_konten (kunci, isi, created_at, updated_at) VALUES
('umum', $isi${
 "nama_situs": "Syndrome UKAI",
 "tagline": "Platform penyedia layanan pendidikan farmasi berbasis teknologi terbaik dan termurah",
 "logo": null,
 "favicon": null,
 "whatsapp": "628895946963",
 "telepon": "+62 889 5946 963",
 "email": "admin@ukaisyndrome.id",
 "play_store": "https://play.google.com/store/apps/details?id=com.ukaisyndrome.app",
 "app_store": "https://apps.apple.com/app/syndrome-ukai/id6776521389",
 "sosial": [
  {
   "nama": "Instagram",
   "akun": "@syndrome_ukai",
   "url": "https://www.instagram.com/syndrome_ukai/"
  },
  {
   "nama": "TikTok",
   "akun": "@syndrome_ukai",
   "url": "https://www.tiktok.com/@syndrome_ukai"
  }
 ],
 "hak_cipta": "© {tahun} Outlook-Project. All rights reserved."
}$isi$, now() AT TIME ZONE 'Asia/Jakarta', now() AT TIME ZONE 'Asia/Jakarta'),
('menu', $isi${
 "tautan": [
  {
   "label": "Mentor",
   "tujuan": "/#mentor"
  },
  {
   "label": "Modul",
   "tujuan": "/#modul"
  },
  {
   "label": "Sebaran Kelas",
   "tujuan": "/#sebaran"
  },
  {
   "label": "Program",
   "tujuan": "/#program"
  },
  {
   "label": "Alumni",
   "tujuan": "/alumni"
  },
  {
   "label": "Blog",
   "tujuan": "/blog"
  }
 ],
 "masuk": {
  "label": "Masuk",
  "tujuan": "https://app.ukaisyndrome.id/login"
 },
 "layanan_judul": "Layanan",
 "layanan": [
  {
   "label": "Mentor",
   "tujuan": "/#mentor"
  },
  {
   "label": "Modul",
   "tujuan": "/#modul"
  },
  {
   "label": "Sebaran Kelas",
   "tujuan": "/#sebaran"
  },
  {
   "label": "Program",
   "tujuan": "/#program"
  },
  {
   "label": "Alumni",
   "tujuan": "/alumni"
  },
  {
   "label": "Blog",
   "tujuan": "/blog"
  },
  {
   "label": "FAQ",
   "tujuan": "/#faq"
  },
  {
   "label": "Download Aplikasi",
   "tujuan": "/#download"
  }
 ],
 "bantuan_judul": "Bantuan",
 "bantuan": [
  {
   "label": "Kebijakan Privasi",
   "tujuan": "/privacy-policy-id"
  },
  {
   "label": "Hapus Akun",
   "tujuan": "/data-deletion-request-id"
  }
 ],
 "kontak_judul": "Hubungi Kami"
}$isi$, now() AT TIME ZONE 'Asia/Jakarta', now() AT TIME ZONE 'Asia/Jakarta'),
('seo', $isi${
 "beranda": {
  "judul": "Syndrome UKAI — Bimbingan UKAI untuk Apoteker Masa Depan",
  "deskripsi": "Bimbingan persiapan UKAI CBT & OSCE dengan jaringan mentor terluas se-Indonesia, modul terupdate, tryout CBT, dan garansi lulus."
 },
 "alumni": {
  "judul": "Wall of Alumni — Kisah Lulus UKAI",
  "deskripsi": "Kisah alumni Syndrome UKAI yang lulus UKAI CBT dan OSCE. Lengkap dengan kampus, periode, dan paket."
 },
 "blog": {
  "judul": "Blog & Materi UKAI",
  "deskripsi": "Tips lulus UKAI, pembahasan soal CBT, panduan OSCE, dan update regulasi dari mentor Syndrome UKAI."
 },
 "program_judul": "Paket {paket} — Bimbingan UKAI {pertemuan}x Pertemuan",
 "program_deskripsi": "Paket {paket} Syndrome UKAI: {pertemuan}x pertemuan, {fitur}, modul fisik, tryout CBT, dan garansi lulus. Lihat silabus dan jadwal.",
 "gambar_bagikan": null
}$isi$, now() AT TIME ZONE 'Asia/Jakarta', now() AT TIME ZONE 'Asia/Jakarta'),
('teks', $isi${
 "lulus": "LULUS",
 "garansi": "GARANSI",
 "paling_dipilih": "PALING DIPILIH",
 "paket": "Paket",
 "pertemuan": "pertemuan",
 "skor_akhir": "Skor akhir",
 "baca_artikel": "Baca artikel",
 "ikuti": "Ikuti",
 "menit_baca": "{menit} menit baca"
}$isi$, now() AT TIME ZONE 'Asia/Jakarta', now() AT TIME ZONE 'Asia/Jakarta'),
('hero', $isi${
 "tampil": true,
 "label": "Bimbingan persiapan UKAI CBT & OSCE",
 "judul": "Bimbingan berkualitas untuk *apoteker masa depan*",
 "deskripsi": "Platform penyedia layanan pendidikan farmasi berbasis teknologi terbaik dan termurah. Belajar bersama jaringan mentor terluas se-Indonesia, lengkap dengan modul, tryout, dan garansi lulus.",
 "tombol_utama": {
  "label": "Lihat Program",
  "tujuan": "/#program"
 },
 "tombol_kedua": {
  "label": "Konsultasi Gratis",
  "tujuan": "whatsapp"
 },
 "gambar": null,
 "statistik": [
  {
   "nilai": "5000+",
   "label": "Siswa terdaftar"
  },
  {
   "nilai": "92%",
   "label": "Tingkat kelulusan"
  },
  {
   "nilai": "{jumlah_mentor}",
   "label": "Mentor apoteker"
  },
  {
   "nilai": "{jumlah_halaman}",
   "label": "Halaman modul"
  }
 ]
}$isi$, now() AT TIME ZONE 'Asia/Jakarta', now() AT TIME ZONE 'Asia/Jakarta'),
('kelulusan', $isi${
 "tampil": true,
 "label": "Bukti kelulusan",
 "judul": "*{jumlah} dari 10* siswa kami lulus UKAI",
 "deskripsi": "Bandingkan dengan rata-rata nasional pada periode yang sama.",
 "label_nasional": "Rata-rata nasional",
 "label_kami": "Siswa Syndrome",
 "teks_jumlah": "{jumlah} dari 10 lulus",
 "ringkasan": "UKAI {ujian} {periode}: {persen}% siswa Syndrome lulus ({peserta} peserta), rata-rata nasional {nasional}%.",
 "judul_periode": "Lulus di setiap periode",
 "teks_peserta": "dari {peserta} siswa",
 "gambar": null
}$isi$, now() AT TIME ZONE 'Asia/Jakarta', now() AT TIME ZONE 'Asia/Jakarta'),
('alumni', $isi${
 "tampil": true,
 "label": "Wall of Alumni",
 "judul": "Mereka sudah jadi *apoteker*",
 "deskripsi": "Bukan sekadar angka. Ini wajah di balik stempel LULUS.",
 "tombol": {
  "label": "Lihat semua alumni",
  "tujuan": "/alumni"
 },
 "label_kartu": "HASIL UKAI"
}$isi$, now() AT TIME ZONE 'Asia/Jakarta', now() AT TIME ZONE 'Asia/Jakarta'),
('mentor', $isi${
 "tampil": true,
 "label": "Mentor",
 "judul": "Dibimbing langsung oleh *apoteker terbaik*",
 "deskripsi": "Lulusan cumlaude dan praktisi berpengalaman yang mendampingi sampai hari ujian.",
 "label_mode": "Mentor {mode}",
 "label_ipk": "IPK"
}$isi$, now() AT TIME ZONE 'Asia/Jakarta', now() AT TIME ZONE 'Asia/Jakarta'),
('modul', $isi${
 "tampil": true,
 "label": "Modul terupdate",
 "judul": "Literatur jelas, sesuai *blueprint terbaru*",
 "deskripsi": "Disusun dari referensi resmi dan diperbarui mengikuti pola soal UKAI terkini.",
 "label_halaman": "± {halaman} halaman",
 "label_isi": "MODUL {nama}"
}$isi$, now() AT TIME ZONE 'Asia/Jakarta', now() AT TIME ZONE 'Asia/Jakarta'),
('sebaran', $isi${
 "tampil": true,
 "label": "Sebaran kelas & mentor",
 "judul": "Belajar dekat, *di {jumlah_kota} kota*",
 "deskripsi": "Dengan jaringan mentor terluas, anda akan mendapatkan persiapan UKAI yang lebih optimal dan termurah.",
 "jumlah_mentor": 224,
 "label_mentor": "mentor apoteker",
 "label_kelompok": "kelompok belajar",
 "label_kota": "kota",
 "legenda_sedikit": "Sedikit",
 "legenda_banyak": "Banyak kelompok belajar",
 "judul_teratas": "KOTA TERAKTIF",
 "satuan": "kelompok",
 "judul_lainnya": "+ {jumlah} KOTA LAIN"
}$isi$, now() AT TIME ZONE 'Asia/Jakarta', now() AT TIME ZONE 'Asia/Jakarta'),
('alur', $isi${
 "tampil": true,
 "label": "Alur belajar",
 "judul": "Empat langkah menuju *lulus UKAI*",
 "langkah": [
  {
   "judul": "Pilih program",
   "deskripsi": "Tentukan paket sesuai kebutuhan dan jadwal ujianmu."
  },
  {
   "judul": "Belajar bersama mentor",
   "deskripsi": "Kelas intensif dan online, dipantau wali kelas."
  },
  {
   "judul": "Latihan & tryout",
   "deskripsi": "Ribuan soal, pretest, posttest, dan tryout CBT."
  },
  {
   "judul": "Siap UKAI",
   "deskripsi": "Kisi-kisi dan prediksi soal UKMPPAI menjelang ujian."
  }
 ]
}$isi$, now() AT TIME ZONE 'Asia/Jakarta', now() AT TIME ZONE 'Asia/Jakarta'),
('program', $isi${
 "tampil": true,
 "label": "Pilihan program",
 "judul": "Pilih paket sesuai *kebutuhanmu*",
 "deskripsi": "Semua paket sudah termasuk modul fisik, tryout CBT, dan garansi lulus.",
 "teks_geser": "Geser untuk melihat paket lain →",
 "tombol_harga": "Tanya harga {paket}",
 "pesan_wa": "Halo, saya ingin tahu harga & promo program {paket}",
 "tombol_detail": "Lihat detail",
 "judul_termasuk": "Semua paket termasuk",
 "termasuk": [
  "Akses rekaman kelas sampai UKAI",
  "Tryout CBT via website",
  "Pemantauan perkembangan oleh wali kelas",
  "Modul fisik UKAI CBT & OSCE",
  "Konsultasi kejiwaan oleh wali kelas/psikolog",
  "Networking antar kampus",
  "Kisi-kisi & prediksi soal UKMPPAI",
  "Garansi lulus*"
 ],
 "judul_garansi": "*Syarat garansi lulus",
 "info_garansi": "Garansi berlaku bila semua syarat terpenuhi.",
 "syarat_garansi": [
  "Tidak boleh bolos les lebih dari 3x.",
  "Hafalan seluruh materi wajib terpenuhi.",
  "Wajib mengerjakan semua pretest, posttest, dan tryout."
 ],
 "catatan": "Harga & promo terbaru langsung dari admin via WhatsApp."
}$isi$, now() AT TIME ZONE 'Asia/Jakarta', now() AT TIME ZONE 'Asia/Jakarta'),
('faq', $isi${
 "tampil": true,
 "label": "FAQ",
 "judul": "Pertanyaan yang *sering diajukan*",
 "kartu_judul": "Masih ada yang bikin ragu?",
 "kartu_deskripsi": "Tanyakan langsung ke admin kami lewat WhatsApp.",
 "tombol": {
  "label": "Tanya Admin",
  "tujuan": "whatsapp"
 }
}$isi$, now() AT TIME ZONE 'Asia/Jakarta', now() AT TIME ZONE 'Asia/Jakarta'),
('blog', $isi${
 "tampil": true,
 "label": "Blog & materi",
 "judul": "Belajar UKAI, *sedikit demi sedikit*",
 "deskripsi": "Tips, pembahasan soal, dan panduan OSCE dari mentor Syndrome UKAI.",
 "tombol": {
  "label": "Lihat semua artikel",
  "tujuan": "/blog"
 }
}$isi$, now() AT TIME ZONE 'Asia/Jakarta', now() AT TIME ZONE 'Asia/Jakarta'),
('ajakan', $isi${
 "tampil": true,
 "judul": "Giliranmu jadi *apoteker.*",
 "deskripsi": "Konsultasikan jadwal ujian dan kebutuhan belajarmu, admin kami bantu pilihkan program yang tepat.",
 "tombol_utama": {
  "label": "Konsultasi gratis",
  "tujuan": "whatsapp"
 },
 "tombol_kedua": {
  "label": "Lihat program",
  "tujuan": "/#program"
 },
 "teks_siswa": "Bergabung dengan *5000+ siswa terdaftar*",
 "gambar": null
}$isi$, now() AT TIME ZONE 'Asia/Jakarta', now() AT TIME ZONE 'Asia/Jakarta'),
('aplikasi', $isi${
 "tampil": true,
 "judul": "Belajar lebih mudah, *kapanpun & dimanapun*",
 "deskripsi": "Akses modul terbaru, mentor profesional, dan latihan soal interaktif langsung dari smartphone.",
 "fitur": [
  "Modul & rekaman kelas di genggaman",
  "Tryout CBT dengan skor langsung keluar",
  "Pantau progres belajar setiap hari"
 ],
 "label_toko": "Download di",
 "gambar": null
}$isi$, now() AT TIME ZONE 'Asia/Jakarta', now() AT TIME ZONE 'Asia/Jakarta'),
('halaman_alumni', $isi${
 "label": "Wall of Alumni",
 "judul": "Mereka sudah jadi *apoteker*",
 "deskripsi": "Kisah nyata alumni Syndrome UKAI yang sudah lulus UKAI.",
 "label_jumlah": "kisah alumni",
 "label_periode": "periode UKAI",
 "label_skor": "rata-rata skor akhir",
 "filter_semua": "Semua periode",
 "kosong": "Belum ada alumni untuk periode ini.",
 "tombol_kosong": "Lihat semua periode",
 "gambar": null
}$isi$, now() AT TIME ZONE 'Asia/Jakarta', now() AT TIME ZONE 'Asia/Jakarta'),
('halaman_blog', $isi${
 "label": "Blog & materi",
 "judul": "Belajar UKAI, *sedikit demi sedikit*",
 "deskripsi": "Tips, pembahasan soal, dan panduan OSCE dari mentor Syndrome UKAI.",
 "kategori": [
  "Tips UKAI",
  "Pembahasan Soal",
  "OSCE",
  "Regulasi"
 ],
 "filter_semua": "Semua",
 "label_terbaru": "Artikel terbaru",
 "kosong": "Belum ada artikel di kategori ini.",
 "tombol_kosong": "Lihat semua artikel"
}$isi$, now() AT TIME ZONE 'Asia/Jakarta', now() AT TIME ZONE 'Asia/Jakarta'),
('halaman_artikel', $isi${
 "tautan_kembali": "Blog & materi",
 "penulis": "Tim mentor {nama_situs}",
 "tombol_bagikan": "Bagikan ke WA",
 "tombol_salin": "Salin tautan",
 "teks_tersalin": "Tautan disalin",
 "judul_terkait": "Artikel terkait",
 "tautan_semua": "Semua artikel",
 "kartu_judul": "Siap belajar lebih terarah?",
 "kartu_deskripsi": "Pilih program bimbingan UKAI bersama mentor Syndrome.",
 "tombol": {
  "label": "Lihat program",
  "tujuan": "/#program"
 }
}$isi$, now() AT TIME ZONE 'Asia/Jakarta', now() AT TIME ZONE 'Asia/Jakarta'),
('halaman_program', $isi${
 "tautan_kembali": "Semua paket",
 "judul": "*{pertemuan}x pertemuan* menuju lulus UKAI",
 "tombol_bandingkan": "Bandingkan paket",
 "label_ringkasan": "ETIKET PAKET",
 "cocok_label": "Cocok untuk",
 "cocok_judul": "Paket ini untukmu bila…",
 "silabus_label": "Silabus",
 "silabus_judul": "Yang akan kamu pelajari",
 "termasuk_label": "Termasuk",
 "termasuk_judul": "Semua yang kamu dapat"
}$isi$, now() AT TIME ZONE 'Asia/Jakarta', now() AT TIME ZONE 'Asia/Jakarta'),
('halaman_404', $isi${
 "judul": "Ups, halaman ini tidak ada di resep kami",
 "deskripsi": "Halaman yang kamu cari mungkin sudah dipindahkan atau alamatnya salah ketik.",
 "tombol_utama": {
  "label": "Kembali ke beranda",
  "tujuan": "/"
 },
 "tombol_kedua": {
  "label": "Lihat program",
  "tujuan": "/#program"
 },
 "tautan": [
  {
   "label": "Alumni",
   "tujuan": "/alumni"
  },
  {
   "label": "Blog & materi",
   "tujuan": "/blog"
  },
  {
   "label": "FAQ",
   "tujuan": "/#faq"
  }
 ]
}$isi$, now() AT TIME ZONE 'Asia/Jakarta', now() AT TIME ZONE 'Asia/Jakarta')
ON CONFLICT (kunci) DO NOTHING;
COMMIT;

-- Pemeriksaan: harus 21.
SELECT count(*) FROM landing_konten;

-- Rollback (MENGHAPUS semua isi Tampilan Situs, termasuk perubahan admin): DELETE FROM landing_konten;
