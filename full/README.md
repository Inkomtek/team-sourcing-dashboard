# Team Sourcing Hub

Dashboard sourcing & harga untuk Sales dan Admin. Django + PostgreSQL + scheduler notifikasi Telegram, dijalankan dengan Docker Compose dan diakses lewat Tailscale.

## Isi
- `web`: Django (gunicorn), port `HUB_PORT` (default 8000). Migrasi DB otomatis saat start.
- `db`: PostgreSQL 17, data di volume `pgdata`.
- `scheduler`: tiap 5 menit kirim notifikasi Telegram (harga siap, harga belum ada setelah X jam). Aman diulang: tiap notifikasi tercatat sekali per user per request; yang gagal dicoba lagi.

Belum ada: backup database (sengaja ditunda), fitur compare (TBD).

## Pasang di server Ubuntu

1. Pasang Docker dan Tailscale, lalu `sudo tailscale up`. Catat nama MagicDNS server (mis. `hub.tailnet-xxxx.ts.net`).
2. Salin folder ini ke server, lalu:
   ```bash
   cp .env.example .env
   ```
   Isi `.env`: `DJANGO_SECRET_KEY` (acak, panjang), `POSTGRES_PASSWORD`, nama Tailscale di `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS` dan `SITE_URL`, serta `TELEGRAM_BOT_TOKEN` dari @BotFather.
3. Jalankan:
   ```bash
   docker compose up -d --build
   ```
4. Buat akun Admin pertama:
   ```bash
   docker compose exec web python manage.py createsuperuser
   ```
   Lalu buka `http://<nama-tailscale>:8000/admin/`, set **Role = Admin** untuk akun itu, dan tambahkan akun Sales (menu Users, Role = Sales).

Agar port tidak terbuka di jaringan lain, batasi lewat firewall, misalnya `sudo ufw allow in on tailscale0 to any port 8000` lalu `sudo ufw deny 8000`.

## Peran
- **Sales**: buat request, ubah status request miliknya, lihat semua.
- **Admin**: tambah/hapus harga vendor & pengganti, ubah status semua request.
- **Akun & reset password**: user dengan centang *staff* lewat `/admin/`.

## Notifikasi Telegram
Tiap user membuka **⚙️ Settings**, mengisi Chat ID, lalu klik **Simpan & kirim tes**. Admin menerima notifikasi "belum ada harga" untuk semua request; Sales hanya untuk request miliknya.

## Tes
```bash
docker compose run --rm web python manage.py test hub
```

## Update
```bash
git pull   # atau salin file baru
docker compose up -d --build
```
