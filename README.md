# Team Sourcing Dashboard

Dashboard sourcing & harga untuk tim Sales dan Admin Inkomtek. Tersedia dua versi:

| | [`full/`](full/) | [`html/`](html/) |
|---|---|---|
| Jalan di | Server (Docker Compose, akses via Tailscale) | Browser, cukup buka `index.html` |
| Data | PostgreSQL, dipakai bersama semua user | `localStorage` browser itu saja |
| Login | Username + password | Pilih nama (tanpa password) |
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

Buka `html/index.html` di browser. Butuh internet untuk memuat Tailwind dan font dari CDN.
Data hanya ada di browser itu: pakai **👥 User, Tim & Backup → Export JSON** secara rutin.
