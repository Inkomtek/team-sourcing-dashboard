"""Satu putaran scheduler: kirim notifikasi Telegram yang jatuh tempo. Aman dijalankan berulang."""

from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError
from django.utils import timezone

from . import telegram
from .models import Notification, Request, User

Kind = Notification.Kind


def _link():
    return f"\n{settings.SITE_URL}/" if settings.SITE_URL else ""


def _deliver(user, req, kind, text):
    if not telegram.send(user.telegram_chat_id, text):
        return False  # tidak dicatat, dicoba lagi tick berikutnya
    try:
        Notification.objects.create(user=user, request=req, kind=kind)
    except IntegrityError:
        pass  # sudah tercatat oleh proses lain
    return True


def tick(now=None):
    now = now or timezone.now()
    sent = 0

    # Harga siap -> sales pemilik. Hanya yang siap <2 hari, agar chat ID baru tidak dibanjiri yang lama.
    ready = (
        Request.objects.filter(status=Request.Status.READY, ready_at__gte=now - timedelta(days=2),
                               sales__notify_ready=True, sales__is_active=True,
                               sales__telegram_enabled=True)
        .exclude(sales__telegram_chat_id="")
        .exclude(notification__kind=Kind.READY)
        .select_related("sales")
    )
    for r in ready:
        sent += _deliver(r.sales, r, Kind.READY, f"✅ Harga siap: {r.code} {r.pt_name}\n{r.items_detail[:200]}{_link()}")

    # Harga belum ada setelah X jam -> Admin (Sales di timnya; semua bila tanpa tim) / Sales (request miliknya).
    users = User.objects.filter(is_active=True, telegram_enabled=True, notify_overdue_hours__gt=0).exclude(telegram_chat_id="")
    for u in users:
        qs = Request.objects.filter(status=Request.Status.WAITING,
                                    created_at__lte=now - timedelta(hours=u.notify_overdue_hours))
        if not u.is_hub_admin:
            qs = qs.filter(sales=u)
        elif u.teams.exists():
            qs = qs.filter(sales__teams__in=u.teams.all()).distinct()
        qs = qs.exclude(notification__user=u, notification__kind=Kind.OVERDUE)
        for r in qs:
            sent += _deliver(u, r, Kind.OVERDUE,
                             f"⏰ Belum ada harga >{u.notify_overdue_hours} jam: {r.code} {r.pt_name} (oleh {r.sales}){_link()}")
    return sent
