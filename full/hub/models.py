import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone


class User(AbstractUser):
    class Role(models.TextChoices):
        SALES = "SALES", "Sales"
        ADMIN = "ADMIN", "Admin"

    role = models.CharField(max_length=10, choices=Role.choices, default=Role.SALES)
    telegram_chat_id = models.CharField(max_length=32, blank=True)
    telegram_enabled = models.BooleanField(
        "Bot aktif", default=False, help_text="Hanya user aktif yang menerima data dari bot. Diatur Admin."
    )
    telegram_link_token = models.CharField(max_length=64, blank=True, editable=False)
    notify_ready = models.BooleanField("Notif saat harga siap", default=True)
    notify_overdue_hours = models.PositiveIntegerField(
        "Notif bila harga belum ada setelah (jam)", default=24, help_text="0 = mati"
    )

    def link_token(self):
        """Token sekali pakai untuk deep link QR; dibuat bila belum ada."""
        if not self.telegram_link_token:
            self.telegram_link_token = secrets.token_urlsafe(24)
            self.save(update_fields=["telegram_link_token"])
        return self.telegram_link_token

    @property
    def is_hub_admin(self):
        return self.role == self.Role.ADMIN

    def __str__(self):
        return self.get_full_name() or self.username

    def team_admins(self):
        """Admin satu tim dengan user ini; bila user belum punya tim, semua Admin aktif."""
        admins = User.objects.filter(is_active=True, role=self.Role.ADMIN)
        if self.teams.exists():
            admins = admins.filter(teams__in=self.teams.all())
        return admins.distinct()


class Team(models.Model):
    """Grup kerja: Sales mana dilayani Admin mana. Satu user boleh di beberapa tim."""

    name = models.CharField("Nama tim", max_length=100, unique=True)
    members = models.ManyToManyField(User, related_name="teams", blank=True, verbose_name="Anggota (Sales & Admin)")

    class Meta:
        ordering = ["name"]
        verbose_name = "Tim"
        verbose_name_plural = "Tim"

    def __str__(self):
        return self.name


class Request(models.Model):
    class Category(models.TextChoices):
        PROJECT = "Project"
        RETAIL = "Retail"

    class Status(models.TextChoices):
        WAITING = "WAITING", "Menunggu Harga"
        CHECKING = "CHECKING", "Proses Cek Vendor"
        ALTERNATIVE = "ALTERNATIVE", "Unit Kosong / Ada Pengganti"
        READY = "READY", "Harga Siap"
        CLOSED = "CLOSED", "Close / Selesai"

    pt_name = models.CharField("Nama PT", max_length=200)
    category = models.CharField(max_length=10, choices=Category.choices)
    sales = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="requests")
    deadline = models.DateField(null=True, blank=True)
    items_detail = models.TextField("Detail kebutuhan")
    sales_note = models.CharField("Catatan sales", max_length=300, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.WAITING)
    created_at = models.DateTimeField(default=timezone.now)
    ready_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.code} {self.pt_name}"

    @property
    def code(self):
        return f"REQ-{self.pk:04d}"

    @property
    def is_archived(self):
        if self.status == self.Status.CLOSED:
            return True
        cutoff = timezone.now() - timedelta(days=settings.ARCHIVE_READY_AFTER_DAYS)
        return self.status == self.Status.READY and self.ready_at is not None and self.ready_at < cutoff

    @property
    def is_stale(self):
        """Lebih dari 2 hari belum ada harga siap."""
        return (
            self.status not in (self.Status.READY, self.Status.CLOSED)
            and self.created_at < timezone.now() - timedelta(days=2)
        )

    @property
    def is_overdue(self):
        return (
            self.deadline is not None
            and self.deadline < timezone.localdate()
            and self.status not in (self.Status.READY, self.Status.CLOSED)
        )

    def set_status(self, status, by):
        if status == self.status:
            return
        self.status = status
        self.ready_at = timezone.now() if status == self.Status.READY else None
        self.save(update_fields=["status", "ready_at"])
        self.log(by, f'Ubah status ke "{self.get_status_display()}"')

    def log(self, by, action):
        self.history.create(by=by, action=action)


class VendorPrice(models.Model):
    request = models.ForeignKey(Request, on_delete=models.CASCADE, related_name="prices")
    vendor = models.CharField("Vendor / barang", max_length=200)
    odoo_code = models.CharField("Kode Odoo", max_length=60, blank=True)
    amount = models.DecimalField("Harga (Rp)", max_digits=15, decimal_places=0, null=True)
    price = models.CharField("Keterangan harga", max_length=60, blank=True, help_text="mis. /unit, incl. PPN")
    note = models.TextField(blank=True)
    is_alternative = models.BooleanField(default=False)
    is_chosen = models.BooleanField("Dipakai", default=False)
    by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["at"]


class History(models.Model):
    request = models.ForeignKey(Request, on_delete=models.CASCADE, related_name="history")
    by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    action = models.CharField(max_length=300)
    at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-at"]


class Notification(models.Model):
    """Log notifikasi terkirim; unique agar scheduler tidak mengirim dua kali."""

    class Kind(models.TextChoices):
        READY = "READY"
        OVERDUE = "OVERDUE"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    request = models.ForeignKey(Request, on_delete=models.CASCADE)
    kind = models.CharField(max_length=10, choices=Kind.choices)
    sent_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "request", "kind"], name="one_notification_per_kind")]
