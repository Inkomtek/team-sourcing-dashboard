import logging
import time

from django.core.management.base import BaseCommand

from hub import telegram
from hub.bot import handle_update
from hub.notify import tick

log = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Loop: layani pesan bot (long polling) dan kirim notifikasi tiap --interval detik."

    def add_arguments(self, parser):
        parser.add_argument("--interval", type=int, default=300)
        parser.add_argument("--once", action="store_true")

    def handle(self, *args, interval, once, **opts):
        offset, last_tick = None, 0.0
        while True:
            try:
                if time.monotonic() - last_tick >= interval or once:
                    log.info("scheduler tick: %d notifikasi terkirim", tick())
                    last_tick = time.monotonic()
                if once:
                    return
                if not telegram.enabled():
                    time.sleep(interval)
                    continue
                # Long polling: menunggu hingga 20 dtk, jadi scan QR terhubung dalam hitungan detik.
                for update in telegram.get_updates(offset):
                    offset = update["update_id"] + 1
                    handle_update(update)
            except Exception:
                log.exception("scheduler loop gagal")  # jangan matikan loop
                time.sleep(5)
