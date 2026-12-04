from datetime import date, timedelta
from unittest import mock

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Notification, Request, User
from .bot import handle_update
from .notify import tick
from .models import VendorPrice
from .season import current_season
from .templatetags.hub_tags import rupiah

S = Request.Status


class Base(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("clarin", password="pw-12345678", role=User.Role.ADMIN, telegram_chat_id="111", telegram_enabled=True)
        self.sales = User.objects.create_user("arsa", password="pw-12345678", telegram_chat_id="222", telegram_enabled=True)
        self.other = User.objects.create_user("irwan", password="pw-12345678")
        self.req = Request.objects.create(pt_name="PT A", category="Project", sales=self.sales, items_detail="10 laptop")


class ArchiveTests(Base):
    def test_ready_archives_two_days_after_ready_not_after_created(self):
        self.req.created_at = timezone.now() - timedelta(days=10)
        self.req.save()
        self.req.set_status(S.READY, self.admin)
        self.assertFalse(self.req.is_archived)  # baru siap, padahal dibuat 10 hari lalu
        self.req.ready_at = timezone.now() - timedelta(days=3)
        self.assertTrue(self.req.is_archived)

    def test_leaving_ready_clears_ready_at(self):
        self.req.set_status(S.READY, self.admin)
        self.req.set_status(S.CHECKING, self.admin)
        self.assertIsNone(self.req.ready_at)
        self.assertEqual(self.req.history.count(), 2)


class PermissionTests(Base):
    def test_login_required(self):
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 302)

    def test_sales_cannot_add_price(self):
        self.client.force_login(self.sales)
        r = self.client.post(reverse("add_price", args=[self.req.pk]), {"vendor": "V", "price": "1"})
        self.assertEqual(r.status_code, 403)

    def test_other_sales_cannot_change_status(self):
        self.client.force_login(self.other)
        r = self.client.post(reverse("change_status", args=[self.req.pk]), {"status": "CLOSED"})
        self.assertEqual(r.status_code, 403)

    def test_admin_price_moves_waiting_to_checking(self):
        self.client.force_login(self.admin)
        self.client.post(reverse("add_price", args=[self.req.pk]), {"vendor": "V", "amount": "1000000", "alternative": "0"})
        self.req.refresh_from_db()
        self.assertEqual(self.req.status, S.CHECKING)
        self.assertEqual(self.req.prices.count(), 1)

    def test_open_redirect_blocked(self):
        self.client.force_login(self.sales)
        r = self.client.post(reverse("create_request"), {"pt_name": "X", "category": "Retail", "items_detail": "y", "next": "//evil.com"})
        self.assertEqual(r.url, reverse("dashboard"))

    def test_html_is_escaped(self):
        self.client.force_login(self.sales)
        Request.objects.create(pt_name="<script>x()</script>", category="Retail", sales=self.sales, items_detail="a")
        self.assertNotContains(self.client.get(reverse("dashboard")), "<script>x()</script>")


@mock.patch("hub.notify.telegram.send", return_value=True)
class NotifyTests(Base):
    def test_ready_notifies_owner_once(self, send):
        self.req.set_status(S.READY, self.admin)
        tick(); tick()
        ready_calls = [c for c in send.call_args_list if "Harga siap" in c.args[1]]
        self.assertEqual(len(ready_calls), 1)
        self.assertEqual(ready_calls[0].args[0], "222")

    def test_overdue_after_x_hours_once_per_user(self, send):
        self.assertEqual(tick(), 0)  # belum 24 jam
        later = timezone.now() + timedelta(hours=25)
        self.assertEqual(tick(later), 2)  # admin + sales pemilik
        self.assertEqual(tick(later), 0)
        self.assertEqual(Notification.objects.filter(kind="OVERDUE").count(), 2)

    def test_failed_send_is_retried(self, send):
        send.return_value = False
        self.req.set_status(S.READY, self.admin)
        tick()
        self.assertFalse(Notification.objects.exists())
        send.return_value = True
        tick()
        self.assertTrue(Notification.objects.filter(kind="READY").exists())

    def test_zero_hours_disables_overdue(self, send):
        User.objects.update(notify_overdue_hours=0)
        self.assertEqual(tick(timezone.now() + timedelta(days=5)), 0)


class SeasonTests(TestCase):
    def test_quarters(self):
        names = [current_season(date(2026, m, 1))["name"] for m in (1, 3, 4, 6, 7, 9, 10, 12)]
        self.assertEqual(names, ["Spring", "Spring", "Summer", "Summer", "Fall", "Fall", "Winter", "Winter"])


def _msg(chat_id, text, kind="private"):
    return {"update_id": 1, "message": {"chat": {"id": chat_id, "type": kind}, "text": text}}


@mock.patch("hub.bot.telegram.send", return_value=True)
class BotTests(Base):
    def test_qr_start_links_chat_once(self, send):
        token = self.other.link_token()
        handle_update(_msg(999, f"/start {token}"))
        self.other.refresh_from_db()
        self.assertEqual(self.other.telegram_chat_id, "999")
        self.assertEqual(self.other.telegram_link_token, "")
        self.assertIn("Menunggu Admin", send.call_args.args[1])
        handle_update(_msg(555, f"/start {token}"))  # token sudah terpakai
        self.assertIn("tidak valid", send.call_args.args[1])
        self.assertFalse(User.objects.filter(telegram_chat_id="555").exists())

    def test_unknown_chat_denied(self, send):
        handle_update(_msg(777, "halo"))
        self.assertIn("Akses ditolak", send.call_args.args[1])

    def test_group_ignored(self, send):
        handle_update(_msg(-100, f"/start {self.other.link_token()}", kind="group"))
        send.assert_not_called()

    def test_relink_moves_chat_off_previous_account(self, send):
        handle_update(_msg(222, f"/start {self.other.link_token()}"))  # chat 222 milik arsa
        self.sales.refresh_from_db()
        self.assertEqual(self.sales.telegram_chat_id, "")


@mock.patch("hub.notify.telegram.send", return_value=True)
class ActivationTests(Base):
    def test_disabled_user_gets_nothing(self, send):
        User.objects.update(telegram_enabled=False)
        self.req.set_status(S.READY, self.admin)
        self.assertEqual(tick(timezone.now() + timedelta(hours=25)), 0)
        send.assert_not_called()


class FeatureTests(Base):
    def _price(self, req, vendor="Synnex", amount=14200000, **kw):
        return VendorPrice.objects.create(request=req, vendor=vendor, amount=amount, by=self.admin, **kw)

    def test_rupiah(self):
        self.assertEqual(rupiah(12500000), "Rp 12.500.000")
        self.assertEqual(rupiah(None), "")

    def test_price_amount_required(self):
        self.client.force_login(self.admin)
        self.client.post(reverse("add_price", args=[self.req.pk]), {"vendor": "V", "price": "Rp 1jt"})
        self.assertEqual(self.req.prices.count(), 0)

    def test_search_finds_archived_by_vendor_once(self):
        self._price(self.req, odoo_code="LNV-M70")
        self._price(self.req, vendor="Synnex B")  # dua harga cocok -> request tetap tampil sekali
        self.req.set_status(S.CLOSED, self.admin)
        self.client.force_login(self.sales)
        rows = self.client.get(reverse("dashboard"), {"q": "synnex"}).context["rows"]
        self.assertEqual([r.pk for r in rows], [self.req.pk])
        rows = self.client.get(reverse("dashboard"), {"q": "LNV-M70"}).context["rows"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(self.client.get(reverse("dashboard")).context["rows"], [])  # tanpa cari: arsip tersembunyi

    def test_choose_price_single_and_toggle(self):
        a, b = self._price(self.req), self._price(self.req, vendor="Other")
        self.client.force_login(self.sales)  # pemilik request boleh memilih
        self.client.post(reverse("choose_price", args=[a.pk]))
        self.client.post(reverse("choose_price", args=[b.pk]))
        self.assertEqual(list(self.req.prices.filter(is_chosen=True).values_list("pk", flat=True)), [b.pk])
        self.client.post(reverse("choose_price", args=[b.pk]))
        self.assertFalse(self.req.prices.filter(is_chosen=True).exists())

    def test_choose_price_forbidden_for_other_sales(self):
        a = self._price(self.req)
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(reverse("choose_price", args=[a.pk])).status_code, 403)

    def test_duplicate_copies_to_current_user(self):
        self._price(self.req)
        self.client.force_login(self.other)
        self.client.post(reverse("duplicate_request", args=[self.req.pk]))
        new = Request.objects.exclude(pk=self.req.pk).get()
        self.assertEqual((new.pt_name, new.items_detail, new.sales, new.status), ("PT A", "10 laptop", self.other, S.WAITING))
        self.assertEqual(new.prices.count(), 0)

    def test_autocomplete_lists(self):
        self._price(self.req)
        Request.objects.create(pt_name="PT A", category="Retail", sales=self.sales, items_detail="x")
        self.client.force_login(self.sales)
        ctx = self.client.get(reverse("dashboard")).context
        self.assertEqual(ctx["pt_names"], ["PT A"])
        self.assertEqual(ctx["vendors"], ["Synnex"])


class FilterTests(Base):
    def _ids(self, **params):
        return {r.pk for r in self.client.get(reverse("dashboard"), params).context["rows"]}

    def test_sales_and_deadline_filters(self):
        today = timezone.localdate()
        soon = Request.objects.create(pt_name="Soon", category="Retail", sales=self.other, items_detail="x", deadline=today + timedelta(days=3))
        late = Request.objects.create(pt_name="Late", category="Retail", sales=self.sales, items_detail="x", deadline=today - timedelta(days=1))
        Request.objects.create(pt_name="Far", category="Retail", sales=self.sales, items_detail="x", deadline=today + timedelta(days=4))
        done_late = Request.objects.create(pt_name="DoneLate", category="Retail", sales=self.sales, items_detail="x", deadline=today - timedelta(days=1))
        done_late.set_status(S.READY, self.admin)  # sudah siap: tidak dihitung lewat deadline
        self.client.force_login(self.admin)
        self.assertEqual(self._ids(sales=self.other.pk), {soon.pk})
        self.assertEqual(self._ids(deadline="soon"), {soon.pk})
        self.assertEqual(self._ids(deadline="overdue"), {late.pk})
        self.assertTrue(late.is_overdue)
        self.assertFalse(done_late.is_overdue)
        self.assertEqual(self.client.get(reverse("dashboard"), {"sales": "abc"}).status_code, 200)


class EditDeleteTests(Base):
    def test_owner_edits_and_change_is_logged(self):
        self.client.force_login(self.sales)
        page = self.client.get(reverse("edit_request", args=[self.req.pk]))
        self.assertContains(page, 'value="PT A"')
        self.client.post(reverse("edit_request", args=[self.req.pk]),
                         {"pt_name": "PT A Baru", "category": "Retail", "deadline": "2026-12-31", "items_detail": "10 laptop", "sales_note": ""})
        self.req.refresh_from_db()
        self.assertEqual((self.req.pt_name, self.req.category, str(self.req.deadline)), ("PT A Baru", "Retail", "2026-12-31"))
        self.assertIn("Edit request", self.req.history.first().action)
        self.assertContains(self.client.get(reverse("edit_request", args=[self.req.pk])), 'value="2026-12-31"')

    def test_other_sales_cannot_edit_or_delete(self):
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse("edit_request", args=[self.req.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("delete_request", args=[self.req.pk])).status_code, 403)
        self.assertTrue(Request.objects.filter(pk=self.req.pk).exists())

    def test_admin_deletes_with_prices(self):
        VendorPrice.objects.create(request=self.req, vendor="V", amount=1, by=self.admin)
        self.client.force_login(self.admin)
        self.client.post(reverse("delete_request", args=[self.req.pk]))
        self.assertFalse(Request.objects.exists())
        self.assertFalse(VendorPrice.objects.exists())

    def test_delete_requires_post(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("delete_request", args=[self.req.pk])).status_code, 405)


class EditPriceTests(Base):
    def setUp(self):
        super().setUp()
        self.price = VendorPrice.objects.create(request=self.req, vendor="Synnex", amount=14200000, by=self.admin)

    def test_admin_edits_amount_and_logs(self):
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("edit_price", args=[self.price.pk])), 'value="14200000"')
        self.client.post(reverse("edit_price", args=[self.price.pk]), {"vendor": "Synnex", "amount": "13900000", "price": "/unit"})
        self.price.refresh_from_db()
        self.assertEqual((int(self.price.amount), self.price.price), (13900000, "/unit"))
        self.assertIn("Rp 13.900.000", self.req.history.first().action)

    def test_sales_cannot_edit_price(self):
        self.client.force_login(self.sales)
        self.assertEqual(self.client.get(reverse("edit_price", args=[self.price.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("edit_price", args=[self.price.pk]), {"vendor": "X", "amount": "1"}).status_code, 403)
        self.price.refresh_from_db()
        self.assertEqual(self.price.vendor, "Synnex")

    def test_invalid_amount_rejected(self):
        self.client.force_login(self.admin)
        self.client.post(reverse("edit_price", args=[self.price.pk]), {"vendor": "Synnex", "amount": "-5"})
        self.price.refresh_from_db()
        self.assertEqual(int(self.price.amount), 14200000)


@mock.patch("hub.views.telegram.send", return_value=True)
class TeamRemindTests(Base):
    def setUp(self):
        super().setUp()
        from .models import Team
        self.admin2 = User.objects.create_user("admin2", password="pw-12345678", role=User.Role.ADMIN, telegram_chat_id="333", telegram_enabled=True)
        self.team = Team.objects.create(name="Tim A")
        self.team.members.add(self.sales, self.admin)  # admin2 di luar tim

    def test_sales_remind_goes_only_to_team_admins(self, send):
        self.client.force_login(self.sales)
        self.client.post(reverse("remind", args=[self.req.pk]))
        self.assertEqual([c.args[0] for c in send.call_args_list], ["111"])
        self.assertIn("Remind ke clarin", self.req.history.first().action)

    def test_sales_without_team_reminds_all_admins(self, send):
        self.team.members.remove(self.sales)
        self.client.force_login(self.sales)
        self.client.post(reverse("remind", args=[self.req.pk]))
        self.assertEqual(sorted(c.args[0] for c in send.call_args_list), ["111", "333"])

    def test_admin_info_goes_to_owner_sales(self, send):
        self.client.force_login(self.admin)
        self.client.post(reverse("remind", args=[self.req.pk]))
        self.assertEqual([c.args[0] for c in send.call_args_list], ["222"])

    def test_cooldown_blocks_second_remind(self, send):
        self.client.force_login(self.sales)
        self.client.post(reverse("remind", args=[self.req.pk]))
        self.client.post(reverse("remind", args=[self.req.pk]))
        self.assertEqual(send.call_count, 1)

    def test_disabled_target_skipped_and_not_logged(self, send):
        User.objects.filter(pk=self.admin.pk).update(telegram_enabled=False)
        self.client.force_login(self.sales)
        self.client.post(reverse("remind", args=[self.req.pk]))
        send.assert_not_called()
        self.assertFalse(self.req.history.filter(action__startswith="Remind").exists())

    def test_other_sales_cannot_remind(self, send):
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(reverse("remind", args=[self.req.pk])).status_code, 403)

    def test_overdue_for_admin_scoped_to_team(self, send):
        # hub.views.telegram dan hub.notify.telegram modul yang sama: satu mock kelas sudah cukup.
        Request.objects.create(pt_name="Luar tim", category="Retail", sales=self.other, items_detail="x")
        tick(timezone.now() + timedelta(hours=25))
        to = [c.args[0] for c in send.call_args_list]
        self.assertEqual(to.count("111"), 1)  # hanya PT A (Sales timnya)
        self.assertEqual(to.count("333"), 2)  # Admin tanpa tim: semua


@mock.patch("hub.views.telegram.send", return_value=False)
class RemindFailureTests(Base):
    def test_send_failure_reported_separately_from_inactive(self, send):
        self.client.force_login(self.sales)
        msgs = [str(m) for m in self.client.post(reverse("remind", args=[self.req.pk]), follow=True).context["messages"]]
        self.assertTrue(any("Gagal kirim ke clarin" in m for m in msgs), msgs)
        self.assertFalse(any("belum terhubung" in m for m in msgs), msgs)


class SalesDeleteGuardTests(Base):
    def test_sales_cannot_delete_request_with_prices(self):
        VendorPrice.objects.create(request=self.req, vendor="V", amount=1, by=self.admin)
        self.client.force_login(self.sales)
        self.assertEqual(self.client.post(reverse("delete_request", args=[self.req.pk])).status_code, 403)
        self.assertTrue(Request.objects.filter(pk=self.req.pk).exists())

    def test_sales_can_delete_own_request_without_prices(self):
        self.client.force_login(self.sales)
        self.client.post(reverse("delete_request", args=[self.req.pk]))
        self.assertFalse(Request.objects.filter(pk=self.req.pk).exists())
