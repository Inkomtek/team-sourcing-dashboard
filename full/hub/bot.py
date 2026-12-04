"""Pesan masuk ke bot. Hanya chat yang tertaut ke user (lewat QR) dan diaktifkan Admin yang dilayani."""

from . import telegram
from .models import User


def handle_update(update):
    msg = update.get("message") or {}
    chat = msg.get("chat") or {}
    text = (msg.get("text") or "").strip()
    if chat.get("type") != "private" or "id" not in chat:
        return  # abaikan grup/channel
    chat_id = str(chat["id"])

    if text.startswith("/start "):
        token = text.split(" ", 1)[1].strip()
        user = User.objects.filter(telegram_link_token=token, is_active=True).first() if token else None
        if user is None:
            telegram.send(chat_id, "⛔ Kode QR tidak valid atau sudah dipakai. Buka Settings di dashboard untuk QR baru.")
            return
        # Satu chat hanya untuk satu akun.
        User.objects.filter(telegram_chat_id=chat_id).exclude(pk=user.pk).update(telegram_chat_id="")
        user.telegram_chat_id = chat_id
        user.telegram_link_token = ""  # sekali pakai
        user.save(update_fields=["telegram_chat_id", "telegram_link_token"])
        status = "Bot sudah aktif untuk Anda." if user.telegram_enabled else "Menunggu Admin mengaktifkan bot untuk akun Anda."
        telegram.send(chat_id, f"✅ Terhubung sebagai {user}. {status}")
        return

    user = User.objects.filter(telegram_chat_id=chat_id, is_active=True).first()
    if user is None:
        telegram.send(chat_id, "⛔ Akses ditolak. Bot ini hanya untuk anggota tim terdaftar. Scan QR di menu Settings dashboard.")
    elif not user.telegram_enabled:
        telegram.send(chat_id, f"⏳ Halo {user}, akun Anda belum diaktifkan Admin untuk bot ini.")
    else:
        telegram.send(chat_id, f"👋 Halo {user}. Bot aktif; notifikasi akan dikirim ke sini.")
