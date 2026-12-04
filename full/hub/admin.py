from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import History, Notification, Request, Team, User, VendorPrice


@admin.register(Team)
class TeamAdmin(admin.ModelAdmin):
    list_display = ["name", "sales_list", "admin_list"]
    filter_horizontal = ["members"]

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("members")

    @admin.display(description="Sales")
    def sales_list(self, obj):
        return ", ".join(str(u) for u in obj.members.all() if not u.is_hub_admin) or "-"

    @admin.display(description="Admin")
    def admin_list(self, obj):
        return ", ".join(str(u) for u in obj.members.all() if u.is_hub_admin) or "-"


@admin.register(User)
class HubUserAdmin(UserAdmin):
    list_display = ["username", "first_name", "role", "team_names", "is_active", "telegram_linked", "telegram_enabled"]

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("teams")

    @admin.display(description="Tim")
    def team_names(self, obj):
        return ", ".join(t.name for t in obj.teams.all()) or "-"
    list_editable = ["telegram_enabled"]
    list_filter = ["role", "is_active", "telegram_enabled"]
    actions = ["enable_bot", "disable_bot"]
    fieldsets = UserAdmin.fieldsets + (
        ("Sourcing Hub", {"fields": ["role", "telegram_enabled", "telegram_chat_id", "notify_ready", "notify_overdue_hours"]}),
    )

    @admin.display(boolean=True, description="Telegram terhubung")
    def telegram_linked(self, obj):
        return bool(obj.telegram_chat_id)

    @admin.action(description="Aktifkan bot untuk user terpilih")
    def enable_bot(self, request, queryset):
        queryset.update(telegram_enabled=True)

    @admin.action(description="Nonaktifkan bot untuk user terpilih")
    def disable_bot(self, request, queryset):
        queryset.update(telegram_enabled=False)
    add_fieldsets = UserAdmin.add_fieldsets + (("Sourcing Hub", {"fields": ["first_name", "role"]}),)


class VendorPriceInline(admin.TabularInline):
    model = VendorPrice
    extra = 0


@admin.register(Request)
class RequestAdmin(admin.ModelAdmin):
    list_display = ["code", "pt_name", "category", "sales", "status", "created_at"]
    list_filter = ["status", "category", "sales"]
    search_fields = ["pt_name", "items_detail"]
    inlines = [VendorPriceInline]


admin.site.register(History)
admin.site.register(Notification)
