import json
import logging
import urllib.request

from django.conf import settings

log = logging.getLogger(__name__)


def enabled():
    return bool(settings.TELEGRAM_BOT_TOKEN)


def call(method, payload, timeout=10):
    """Panggil Bot API; kembalikan 'result' atau None bila gagal. Tidak pernah melempar error."""
    if not enabled():
        return None
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/{method}",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.load(resp)
            return body.get("result") if body.get("ok") else None
    except Exception as exc:  # jaringan/Telegram gagal: pemanggil mencoba lagi nanti
        log.warning("Telegram %s failed: %s", method, type(exc).__name__)  # jangan log URL: berisi token
        return None


def send(chat_id, text):
    """True bila Telegram menerima pesan."""
    if not chat_id:
        return False
    return call("sendMessage", {"chat_id": chat_id, "text": text, "disable_web_page_preview": True}) is not None


def get_updates(offset, wait=20):
    return call("getUpdates", {"offset": offset, "timeout": wait, "allowed_updates": ["message"]}, timeout=wait + 10) or []
