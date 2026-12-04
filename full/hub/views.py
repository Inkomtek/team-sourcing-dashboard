from datetime import timedelta

import segno
from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.validators import MinValueValidator
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import telegram
from .models import Request, User, VendorPrice
from .templatetags.hub_tags import rupiah

Status = Request.Status


class RequestForm(forms.ModelForm):
    class Meta:
        model = Request
        fields = ["pt_name", "category", "deadline", "items_detail", "sales_note"]
        widgets = {"deadline": forms.DateInput(attrs={"type": "date"}), "items_detail": forms.Textarea(attrs={"rows": 3})}


class PriceForm(forms.ModelForm):
    class Meta:
        model = VendorPrice
        fields = ["vendor", "odoo_code", "amount", "price", "note"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["amount"].required = True
        self.fields["amount"].validators.append(MinValueValidator(0))


class SettingsForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ["notify_ready", "notify_overdue_hours"]


TABS = [("active", "Aktif"), ("mine", "Kebutuhan Saya"), ("admin", "Tugas Admin"), ("archive", "✅ Selesai / Arsip")]


@login_required
def dashboard(request):
    p = request.GET
    tab = p.get("tab", "active")
    qs = Request.objects.select_related("sales").prefetch_related("prices", "history__by")

    if p.get("category") in Request.Category.values:
        qs = qs.filter(category=p["category"])
    if p.get("status") in Status.values:
        qs = qs.filter(status=p["status"])
    days = {"today": 1, "week": 7, "month": 30}.get(p.get("time"))
    if days:
        qs = qs.filter(created_at__gte=timezone.now() - timedelta(days=days))
    if p.get("sales", "").isdigit():
        qs = qs.filter(sales_id=int(p["sales"]))
    today = timezone.localdate()
    open_q = ~Q(status__in=[Status.READY, Status.CLOSED])
    if p.get("deadline") == "soon":
        qs = qs.filter(open_q, deadline__gte=today, deadline__lte=today + timedelta(days=3))
    elif p.get("deadline") == "overdue":
        qs = qs.filter(open_q, deadline__lt=today)
    q = p.get("q", "").strip()
    if q:
        # Cari juga di harga vendor lama, agar Admin tahu barang ini pernah ditanya ke siapa dan berapa.
        qs = qs.filter(
            Q(pt_name__icontains=q) | Q(items_detail__icontains=q) | Q(prices__vendor__icontains=q)
            | Q(prices__odoo_code__icontains=q) | Q(prices__note__icontains=q)
        ).distinct()
    if tab == "mine":
        qs = qs.filter(sales=request.user)
    elif tab == "admin":
        qs = qs.exclude(status=Status.READY)

    # shortcut: arsip disaring di Python (is_archived bergantung waktu); cukup untuk ribuan baris, pindah ke query bila lebih.
    # Saat mencari, arsip ikut tampil (diberi label) supaya harga lama ketemu.
    rows = [r for r in qs if q or r.is_archived == (tab == "archive")]

    counts = Request.objects.aggregate(
        total=Count("id"),
        waiting=Count("id", filter=Q(status=Status.WAITING)),
        ready=Count("id", filter=Q(status=Status.READY)),
        alternative=Count("id", filter=Q(status=Status.ALTERNATIVE)),
        project=Count("id", filter=Q(category=Request.Category.PROJECT)),
        retail=Count("id", filter=Q(category=Request.Category.RETAIL)),
    )
    counts["ready_pct"] = round(counts["ready"] / counts["total"] * 100) if counts["total"] else 0

    return render(request, "hub/dashboard.html", {
        "rows": rows,
        "counts": counts,
        "form": RequestForm(),
        "tabs": TABS,
        "tab": tab,
        "statuses": Status.choices,
        "categories": Request.Category.values,
        "f": p,
        "q": q,
        # Semua user aktif: Admin juga bisa membuat request (mis. lewat duplikat).
        "sales_users": User.objects.filter(is_active=True).order_by("first_name", "username"),
        "pt_names": _recent_distinct(Request.objects.order_by("-created_at").values_list("pt_name", flat=True)),
        "vendors": _recent_distinct(VendorPrice.objects.order_by("-at").values_list("vendor", flat=True)),
    })


def _recent_distinct(values, limit=300):
    """Nilai unik, terbaru dulu, untuk <datalist> autocomplete."""
    seen = {}
    for v in values[:limit * 5]:
        if v.strip():
            seen.setdefault(v.strip(), None)
        if len(seen) >= limit:
            break
    return list(seen)


def _back(request):
    nxt = request.POST.get("next", "")
    return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else "dashboard")


def _require_admin(user):
    if not user.is_hub_admin:
        raise PermissionDenied("Hanya Admin.")


@login_required
@require_POST
def create_request(request):
    form = RequestForm(request.POST)
    if form.is_valid():
        r = form.save(commit=False)
        r.sales = request.user
        r.save()
        r.log(request.user, "Membuat request kebutuhan")
        messages.success(request, f"{r.code} terkirim ke Admin.")
    else:
        messages.error(request, "Lengkapi Nama PT, kategori dan detail kebutuhan.")
    return _back(request)


@login_required
@require_POST
def add_price(request, pk):
    _require_admin(request.user)
    r = get_object_or_404(Request, pk=pk)
    form = PriceForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Isi Nama Vendor/Barang dan Harga.")
        return _back(request)
    price = form.save(commit=False)
    price.request, price.by = r, request.user
    price.is_alternative = request.POST.get("alternative") == "1"
    price.save()
    shown = rupiah(price.amount) + (f" {price.price}" if price.price else "")
    if price.is_alternative:
        r.log(request.user, f"Unit kosong, ajukan pengganti: {price.vendor} ({shown})")
        r.set_status(Status.ALTERNATIVE, request.user)
    else:
        r.log(request.user, f"Input harga vendor {price.vendor} ({shown})")
        if r.status == Status.WAITING:
            r.set_status(Status.CHECKING, request.user)
    return _back(request)


@login_required
def edit_price(request, pk):
    _require_admin(request.user)
    price = get_object_or_404(VendorPrice.objects.select_related("request"), pk=pk)
    form = PriceForm(request.POST or None, instance=price)
    if request.method == "POST" and form.is_valid():
        changed = ", ".join(str(form.fields[f].label or f) for f in form.changed_data)
        form.save()
        if changed:
            price.request.log(request.user, f"Edit harga {price.vendor} ({rupiah(price.amount)}): {changed}")
        messages.success(request, f"Harga {price.vendor} diperbarui.")
        return redirect("dashboard")
    return render(request, "hub/edit_price.html", {"form": form, "price": price})


@login_required
@require_POST
def delete_price(request, pk):
    _require_admin(request.user)
    price = get_object_or_404(VendorPrice, pk=pk)
    price.request.log(request.user, f"Hapus harga vendor {price.vendor}")
    price.delete()
    return _back(request)


def _require_owner_or_admin(user, req):
    if not (user.is_hub_admin or req.sales_id == user.id):
        raise PermissionDenied("Hanya Admin atau pemilik request.")


@login_required
@require_POST
def choose_price(request, pk):
    """Tandai/batalkan harga yang dipakai; satu request hanya satu harga dipakai."""
    price = get_object_or_404(VendorPrice.objects.select_related("request"), pk=pk)
    r = price.request
    _require_owner_or_admin(request.user, r)
    with transaction.atomic():
        chosen = not price.is_chosen
        r.prices.update(is_chosen=False)
        if chosen:
            VendorPrice.objects.filter(pk=pk).update(is_chosen=True)
        r.log(request.user, f"{'Pakai' if chosen else 'Batal pakai'} harga {price.vendor} ({rupiah(price.amount)})")
    return _back(request)


@login_required
def edit_request(request, pk):
    r = get_object_or_404(Request, pk=pk)
    _require_owner_or_admin(request.user, r)
    form = RequestForm(request.POST or None, instance=r)
    if request.method == "POST" and form.is_valid():
        changed = ", ".join(str(form.fields[f].label or f) for f in form.changed_data)
        form.save()
        if changed:
            r.log(request.user, f"Edit request: {changed}")
        messages.success(request, f"{r.code} diperbarui.")
        return redirect("dashboard")
    return render(request, "hub/edit_request.html", {"form": form, "r": r})


@login_required
@require_POST
def delete_request(request, pk):
    r = get_object_or_404(Request, pk=pk)
    _require_owner_or_admin(request.user, r)
    if not request.user.is_hub_admin and r.prices.exists():
        raise PermissionDenied("Request yang sudah ada harga hanya bisa dihapus Admin.")
    code = r.code
    r.delete()  # harga, riwayat, notifikasi ikut terhapus (CASCADE)
    messages.success(request, f"{code} dihapus.")
    return _back(request)


REMIND_COOLDOWN = timedelta(minutes=30)


@login_required
@require_POST
def remind(request, pk):
    """Sales -> Admin timnya; Admin -> Sales pemilik. Lewat Telegram, maks. 1x per 30 menit per orang per request."""
    r = get_object_or_404(Request.objects.select_related("sales"), pk=pk)
    u = request.user
    _require_owner_or_admin(u, r)
    if r.history.filter(by=u, action__startswith="Remind", at__gte=timezone.now() - REMIND_COOLDOWN).exists():
        messages.error(request, "Reminder untuk request ini sudah dikirim kurang dari 30 menit lalu.")
        return _back(request)

    targets = [r.sales] if u.is_hub_admin else list(r.sales.team_admins())
    targets = [t for t in targets if t.pk != u.pk]
    text = (f"🔔 Reminder dari {u}: {r.code} {r.pt_name}\nStatus: {r.get_status_display()}"
            f"\n{r.items_detail[:200]}" + (f"\n{settings.SITE_URL}/" if settings.SITE_URL else ""))
    sent, inactive, failed = [], [], []
    for t in targets:
        if not (t.telegram_enabled and t.telegram_chat_id):
            inactive.append(str(t))
        elif telegram.send(t.telegram_chat_id, text):
            sent.append(str(t))
        else:
            failed.append(str(t))

    if sent:
        r.log(u, f"Remind ke {', '.join(sent)}")
        messages.success(request, f"Reminder terkirim ke {', '.join(sent)}.")
    if inactive:
        messages.error(request, f"Tidak terkirim ke {', '.join(inactive)}: Telegram belum terhubung atau belum diaktifkan Admin.")
    if failed:
        messages.error(request, f"Gagal kirim ke {', '.join(failed)}: Telegram menolak/tidak terjangkau. Cek token bot di server.")
    if not targets:
        messages.error(request, "Tidak ada penerima. Atur tim di menu Akun.")
    return _back(request)


@login_required
@require_POST
def duplicate_request(request, pk):
    src = get_object_or_404(Request, pk=pk)
    r = Request.objects.create(
        pt_name=src.pt_name, category=src.category, sales=request.user,
        items_detail=src.items_detail, sales_note=src.sales_note,
    )
    r.log(request.user, f"Membuat request (duplikat dari {src.code})")
    messages.success(request, f"{r.code} dibuat dari {src.code}. Ubah detailnya bila perlu lewat request baru.")
    return _back(request)


@login_required
@require_POST
def change_status(request, pk):
    r = get_object_or_404(Request, pk=pk)
    _require_owner_or_admin(request.user, r)
    if request.POST.get("status") in Status.values:
        r.set_status(request.POST["status"], request.user)
    return _back(request)


@login_required
def user_settings(request):
    u = request.user
    action = request.POST.get("action")
    form = SettingsForm(request.POST if action == "save" else None, instance=u)
    if action == "save" and form.is_valid():
        form.save()
        messages.success(request, "Pengaturan disimpan.")
        return redirect("settings")
    if action == "test":
        if not u.telegram_enabled:
            messages.error(request, "Bot belum diaktifkan Admin untuk akun Anda.")
        elif telegram.send(u.telegram_chat_id, "✅ Tes notifikasi Team Sourcing Hub berhasil."):
            messages.success(request, "Pesan tes terkirim.")
        else:
            messages.error(request, "Gagal kirim. Scan ulang QR atau cek token bot di server.")
        return redirect("settings")
    if action == "unlink":
        u.telegram_chat_id = ""
        u.save(update_fields=["telegram_chat_id"])
        messages.success(request, "Telegram diputus. Scan QR untuk menghubungkan lagi.")
        return redirect("settings")

    qr = link = None
    if telegram.enabled() and settings.TELEGRAM_BOT_USERNAME and not u.telegram_chat_id:
        link = f"https://t.me/{settings.TELEGRAM_BOT_USERNAME}?start={u.link_token()}"
        qr = segno.make(link, error="m").svg_inline(scale=5, dark="#0f172a", light="#ffffff")
    return render(request, "hub/settings.html", {"form": form, "bot_ready": telegram.enabled(), "qr": qr, "link": link})
