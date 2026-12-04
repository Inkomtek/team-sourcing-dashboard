# Team Sourcing Dashboard

Dashboard sourcing & harga untuk tim Sales dan Admin Inkomtek. Tersedia dua versi:

| | [`full/`](full/) | [`html/`](html/) |
|---|---|---|
| Jalan di | Server (Docker Compose, akses via Tailscale) | Browser, cukup buka `index.html` |
| Data | PostgreSQL, dipakai bersama semua user | Firebase Firestore, real-time untuk semua user (atau `localStorage` bila `projectId` dikosongkan) |
| Login | Username + password | Pilih nama (tanpa password, tanpa Firebase Auth) |
| Notifikasi | Telegram (QR, aktivasi Admin, scheduler) | Pengingat di dalam aplikasi |
| Backup | Belum ada | Export / Import JSON |

Fitur yang sama di kedua versi: request kebutuhan, harga vendor (Rupiah) dan barang pengganti, tandai harga yang dipakai, edit dan hapus, duplikat, riwayat aktivitas, arsip otomatis 2 hari setelah harga siap, filter (kategori, waktu, status, pembuat, deadline), pencarian termasuk harga lama, autocomplete PT dan vendor, tim Sales–Admin, tombol Remind, dan tema musiman.

## Versi lengkap

Lihat [full/README.md](full/README.md). Singkatnya:

```bash
cd full
cp .env.example .env   # isi secret, host Tailscale, token bot
docker compose up -d --build
docker compose exec web python manage.py createsuperuser
```

## Versi HTML

Buka `html/index.html` di browser. Butuh internet (Tailwind, font, dan Firebase dari CDN).

- Data disimpan di Firestore proyek yang ada di `firebaseConfig` (koleksi `team_sourcing_hub`, dokumen `state`). Semua yang membuka file ini melihat data yang sama.
- Simpanan memakai transaksi + nomor versi: bila dua orang menyimpan bersamaan, yang kedua ditolak dan diminta mengulang, bukan menimpa diam-diam.
- Kosongkan `projectId` di `firebaseConfig` untuk mode lokal (data hanya di browser itu).
- **Keamanan:** tidak ada login Firebase, jadi siapa pun yang punya file ini bisa membaca dan mengubah data. Batasi lewat Firestore Security Rules atau tambahkan Firebase Auth sebelum dipakai di luar tim.
- Export JSON rutin lewat **👥 User, Tim & Backup**.
