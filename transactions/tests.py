from datetime import date, timedelta
from decimal import Decimal
import json

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from unittest.mock import MagicMock, patch

from .models import (
    BankAccount,
    BankReconciliation,
    BankTransfer,
    Budget,
    Category,
    SavingsGoal,
    Transaction,
)


class PersonalFinanceViewsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="lan", password="test-password-123")
        self.client.force_login(self.user)

    def test_chatbot_answers_monthly_financial_summary(self):
        today = timezone.localdate()
        Transaction.objects.create(
            user=self.user,
            type=Transaction.Type.INCOME,
            title="Lương",
            amount=Decimal("5000000"),
            date=today,
        )
        Transaction.objects.create(
            user=self.user,
            type=Transaction.Type.EXPENSE,
            title="Tiền nhà",
            amount=Decimal("1500000"),
            date=today,
        )

        response = self.client.post(
            reverse("chatbot"),
            data={"message": "Số dư tháng này"},
        )

        self.assertEqual(response.status_code, 200)
        reply = response.json()["reply"]
        self.assertIn("5.000.000 đ", reply)
        self.assertIn("1.500.000 đ", reply)
        self.assertIn("3.500.000 đ", reply)

    @override_settings(GEMINI_API_KEY="test-key")
    def test_chatbot_uses_gemini_for_unmatched_questions(self):
        gemini_response = MagicMock()
        gemini_response.read.return_value = (
            b'{"candidates":[{"content":{"parts":[{"text":"Neu giam chi an uong."}]}}]}'
        )
        gemini_response.__enter__.return_value = gemini_response

        with patch("transactions.views.urllib.request.urlopen", return_value=gemini_response):
            response = self.client.post(
                reverse("chatbot"),
                data=json.dumps({"message": "Toi nen tiet kiem nhu the nao?"}),
                content_type="application/json",
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["reply"], "Neu giam chi an uong.")

    def test_dashboard_and_account_pages_render(self):
        for page in (
            "dashboard",
            "income_list",
            "expense_list",
            "reports",
            "budget",
            "savings",
            "bank_accounts",
        ):
            with self.subTest(page=page):
                self.assertEqual(self.client.get(reverse(page)).status_code, 200)

    def test_admin_index_lists_bank_accounts_transfers_and_reconciliations(self):
        admin_user = User.objects.create_superuser(
            username="admin", email="admin@example.com", password="test-password-123"
        )
        self.client.force_login(admin_user)

        response = self.client.get(reverse("admin:index"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Tài khoản ngân hàng")
        self.assertContains(response, "Chuyển khoản nội bộ")
        self.assertContains(response, "Đối soát tài khoản")
        self.assertContains(response, "Báo cáo thống kê")
        self.assertContains(response, "Cài đặt hệ thống")
        self.assertContains(response, "Nhật ký hoạt động")
        self.assertContains(response, "Đăng xuất")
        self.assertEqual(self.client.get(reverse("admin_reports")).status_code, 200)
        self.assertEqual(self.client.get(reverse("admin_system_settings")).status_code, 200)

    def test_dashboard_builds_daily_chart_data(self):
        today = timezone.localdate()
        Transaction.objects.create(
            user=self.user,
            type=Transaction.Type.INCOME,
            title="Lương",
            amount=Decimal("2000"),
            date=today,
        )

        response = self.client.get(reverse("dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["income"], Decimal("2000"))
        self.assertEqual(response.context["chart"]["income"][-1], 2000.0)

    def test_dashboard_shows_total_bank_balance(self):
        account = BankAccount.objects.create(
            user=self.user, name="Tài khoản chính", bank_name="Ngân hàng A", opening_balance=1000
        )
        Transaction.objects.create(
            user=self.user,
            bank_account=account,
            type=Transaction.Type.INCOME,
            title="Lương",
            amount=500,
            date=timezone.localdate(),
        )

        response = self.client.get(reverse("dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["bank_total_balance"], Decimal("1500"))
        self.assertContains(response, "Tổng số dư ngân hàng")
        self.assertContains(response, "1.500 ₫")

    def test_dashboard_year_chart_groups_income_and_expenses_by_month(self):
        today = timezone.localdate()
        Transaction.objects.create(
            user=self.user,
            type=Transaction.Type.INCOME,
            title="Thu tháng 1",
            amount=1000,
            date=date(today.year, 1, 15),
        )
        Transaction.objects.create(
            user=self.user,
            type=Transaction.Type.EXPENSE,
            title="Chi tháng 1",
            amount=300,
            date=date(today.year, 1, 16),
        )
        Transaction.objects.create(
            user=self.user,
            type=Transaction.Type.INCOME,
            title="Thu tháng 2",
            amount=500,
            date=date(today.year, 2, 10),
        )

        response = self.client.get(reverse("dashboard"), {"period": "year"})
        chart = response.context["chart"]

        self.assertEqual(chart["labels"], [f"T{month}" for month in range(1, 13)])
        self.assertEqual(chart["income"][:2], [1000.0, 500.0])
        self.assertEqual(chart["expense"][:2], [300.0, 0.0])

    def test_transaction_create_assigns_signed_in_user(self):
        account = BankAccount.objects.create(
            user=self.user,
            name="Tài khoản chính",
            bank_name="Ngân hàng A",
        )
        response = self.client.post(
            reverse("transaction_create"),
            {
                "type": Transaction.Type.INCOME,
                "title": "Lương",
                "category": "Công việc",
                "bank_account": account.pk,
                "amount": "15000000",
                "date": timezone.localdate().isoformat(),
                "note": "",
            },
        )

        transaction = Transaction.objects.get()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(transaction.user, self.user)
        self.assertEqual(transaction.amount, Decimal("15000000"))
        self.assertEqual(transaction.bank_account, account)

    def test_bank_account_balance_tracks_linked_transactions(self):
        response = self.client.post(
            reverse("bank_accounts"),
            {
                "name": "Tài khoản chính",
                "bank_name": "Ngân hàng A",
                "account_number": "123456789012",
                "opening_balance": "1000000",
            },
        )
        account = BankAccount.objects.get(user=self.user)
        self.assertEqual(response.status_code, 302)

        Transaction.objects.create(
            user=self.user,
            bank_account=account,
            type=Transaction.Type.INCOME,
            title="Nhận lương",
            amount=Decimal("500000"),
            date=timezone.localdate(),
        )
        Transaction.objects.create(
            user=self.user,
            bank_account=account,
            type=Transaction.Type.EXPENSE,
            title="Mua đồ",
            amount=Decimal("200000"),
            date=timezone.localdate(),
        )

        response = self.client.get(reverse("bank_accounts"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["accounts"][0].balance, Decimal("1300000"))
        self.assertContains(response, "1.300.000 ₫")
        self.assertContains(response, "•••• 9012")

    def test_internal_transfer_updates_account_balances_without_counting_as_income_or_expense(self):
        source = BankAccount.objects.create(
            user=self.user, name="Tài khoản chính", bank_name="Ngân hàng A", opening_balance=1000
        )
        destination = BankAccount.objects.create(
            user=self.user, name="Tài khoản phụ", bank_name="Ngân hàng B", opening_balance=300
        )
        Transaction.objects.create(
            user=self.user,
            bank_account=source,
            type=Transaction.Type.INCOME,
            title="Lương",
            amount=500,
            date=timezone.localdate(),
        )
        Transaction.objects.create(
            user=self.user,
            bank_account=source,
            type=Transaction.Type.EXPENSE,
            title="Mua đồ",
            amount=200,
            date=timezone.localdate(),
        )

        response = self.client.post(
            reverse("bank_accounts"),
            {
                "action": "transfer",
                "source_account": source.pk,
                "destination_account": destination.pk,
                "amount": "250",
                "date": timezone.localdate().isoformat(),
                "note": "",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(BankTransfer.objects.count(), 1)
        account_response = self.client.get(reverse("bank_accounts"))
        balances = {account.pk: account.balance for account in account_response.context["accounts"]}
        self.assertEqual(balances[source.pk], Decimal("1050"))
        self.assertEqual(balances[destination.pk], Decimal("550"))
        self.assertEqual(account_response.context["total_balance"], Decimal("1600"))

        dashboard_response = self.client.get(reverse("dashboard"))
        self.assertEqual(dashboard_response.context["income"], Decimal("500"))
        self.assertEqual(dashboard_response.context["expense"], Decimal("200"))

    def test_reconciliation_records_difference_and_account_history_running_balances(self):
        account = BankAccount.objects.create(
            user=self.user, name="Tài khoản", bank_name="Ngân hàng A", opening_balance=1000
        )
        Transaction.objects.create(
            user=self.user,
            bank_account=account,
            type=Transaction.Type.INCOME,
            title="Lương",
            amount=100,
            date=timezone.localdate(),
        )
        BankTransfer.objects.create(
            user=self.user,
            source_account=account,
            destination_account=BankAccount.objects.create(
                user=self.user, name="Tài khoản khác", bank_name="Ngân hàng B"
            ),
            amount=30,
            date=timezone.localdate(),
        )

        response = self.client.post(
            reverse("bank_accounts"),
            {
                "action": "reconcile",
                "bank_account": account.pk,
                "statement_balance": "1100",
                "date": timezone.localdate().isoformat(),
                "note": "Phí ngân hàng",
            },
        )

        self.assertEqual(response.status_code, 302)
        reconciliation = BankReconciliation.objects.get()
        self.assertEqual(reconciliation.system_balance, Decimal("1070"))
        self.assertEqual(reconciliation.difference, Decimal("30"))
        history = self.client.get(reverse("bank_account_detail", args=[account.pk]))
        self.assertEqual(history.status_code, 200)
        self.assertEqual(history.context["account"].balance, Decimal("1100"))
        self.assertEqual(
            [entry["balance_after"] for entry in history.context["entries"]],
            [Decimal("1100"), Decimal("1070"), Decimal("1100")],
        )
        self.assertContains(history, "Phí ngân hàng")

    def test_account_edit_cannot_change_opening_balance_without_reconciliation(self):
        account = BankAccount.objects.create(
            user=self.user, name="Tài khoản", bank_name="Ngân hàng A", opening_balance=1000
        )

        response = self.client.post(
            reverse("bank_account_edit", args=[account.pk]),
            {
                "name": "Tài khoản mới",
                "bank_name": "Ngân hàng B",
                "account_number": "",
                "opening_balance": "9000",
            },
        )

        self.assertEqual(response.status_code, 302)
        account.refresh_from_db()
        self.assertEqual(account.name, "Tài khoản mới")
        self.assertEqual(account.opening_balance, Decimal("1000"))
        self.assertFalse(BankReconciliation.objects.exists())

    def test_reconciliation_requires_a_reason(self):
        account = BankAccount.objects.create(
            user=self.user, name="Tài khoản", bank_name="Ngân hàng A", opening_balance=1000
        )

        response = self.client.post(
            reverse("bank_accounts"),
            {
                "action": "reconcile",
                "bank_account": account.pk,
                "statement_balance": "1100",
                "date": timezone.localdate().isoformat(),
                "note": "",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(BankReconciliation.objects.exists())
        self.assertContains(response, "Ghi rõ lý do chênh lệch")

    def test_bank_operations_cannot_use_another_users_accounts_or_transfer_to_same_account(self):
        own_account = BankAccount.objects.create(user=self.user, name="Của tôi", bank_name="Ngân hàng A")
        other_user = User.objects.create_user(username="minh", password="test-password-123")
        other_account = BankAccount.objects.create(user=other_user, name="Riêng tư", bank_name="Ngân hàng B")

        response = self.client.post(
            reverse("bank_accounts"),
            {
                "action": "transfer",
                "source_account": own_account.pk,
                "destination_account": other_account.pk,
                "amount": "100",
                "date": timezone.localdate().isoformat(),
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(BankTransfer.objects.exists())

        response = self.client.post(
            reverse("bank_accounts"),
            {
                "action": "transfer",
                "source_account": own_account.pk,
                "destination_account": own_account.pk,
                "amount": "100",
                "date": timezone.localdate().isoformat(),
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Tài khoản nhận phải khác tài khoản chuyển")

        response = self.client.post(
            reverse("bank_accounts"),
            {
                "action": "reconcile",
                "bank_account": other_account.pk,
                "statement_balance": "100",
                "date": timezone.localdate().isoformat(),
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(BankReconciliation.objects.exists())

    def test_bank_account_history_is_private(self):
        other_user = User.objects.create_user(username="minh", password="test-password-123")
        other_account = BankAccount.objects.create(
            user=other_user, name="Riêng tư", bank_name="Ngân hàng B"
        )

        response = self.client.get(reverse("bank_account_detail", args=[other_account.pk]))

        self.assertEqual(response.status_code, 404)

    def test_transaction_form_only_allows_the_users_bank_accounts(self):
        other_user = User.objects.create_user(username="minh", password="test-password-123")
        other_account = BankAccount.objects.create(
            user=other_user,
            name="Riêng tư",
            bank_name="Ngân hàng B",
        )
        response = self.client.get(reverse("bank_accounts"))
        self.assertNotContains(response, "Riêng tư")
        self.assertEqual(
            self.client.get(reverse("bank_account_edit", args=[other_account.pk])).status_code,
            404,
        )

        response = self.client.post(
            reverse("transaction_create"),
            {
                "type": Transaction.Type.EXPENSE,
                "title": "Giao dịch",
                "category": "",
                "bank_account": other_account.pk,
                "amount": "1000",
                "date": timezone.localdate().isoformat(),
                "note": "",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Transaction.objects.exists())

    def test_deleting_bank_account_preserves_transactions(self):
        account = BankAccount.objects.create(
            user=self.user,
            name="Tài khoản",
            bank_name="Ngân hàng A",
        )
        transaction = Transaction.objects.create(
            user=self.user,
            bank_account=account,
            type=Transaction.Type.EXPENSE,
            title="Giao dịch cũ",
            amount=Decimal("500"),
            date=timezone.localdate(),
        )

        response = self.client.post(reverse("bank_account_delete", args=[account.pk]))

        self.assertEqual(response.status_code, 302)
        transaction.refresh_from_db()
        self.assertIsNone(transaction.bank_account)

    def test_user_cannot_edit_another_users_transaction(self):
        other_user = User.objects.create_user(username="minh", password="test-password-123")
        transaction = Transaction.objects.create(
            user=other_user,
            type=Transaction.Type.EXPENSE,
            title="Riêng tư",
            amount=Decimal("100"),
            date=timezone.localdate(),
        )

        response = self.client.get(reverse("transaction_edit", args=[transaction.pk]))

        self.assertEqual(response.status_code, 404)

    def test_report_shows_income_minus_expense(self):
        today = timezone.localdate()
        Transaction.objects.create(
            user=self.user,
            type=Transaction.Type.INCOME,
            title="Thu",
            amount=Decimal("1000"),
            date=today,
        )
        Transaction.objects.create(
            user=self.user,
            type=Transaction.Type.EXPENSE,
            title="Chi",
            amount=Decimal("400"),
            date=today,
        )

        response = self.client.get(reverse("reports"), {"year": today.year})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["balance"], Decimal("600"))

    def test_reports_include_weekly_breakdown(self):
        today = timezone.localdate()
        Transaction.objects.create(
            user=self.user,
            type=Transaction.Type.INCOME,
            title="Thu",
            amount=Decimal("250"),
            date=today,
        )
        Transaction.objects.create(
            user=self.user,
            type=Transaction.Type.EXPENSE,
            title="Chi",
            amount=Decimal("75"),
            date=today - timedelta(days=2),
        )

        response = self.client.get(reverse("reports"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["weekly_total_income"], Decimal("250"))
        self.assertEqual(response.context["weekly_total_expense"], Decimal("75"))
        self.assertContains(response, "Chi tiết 7 ngày gần nhất")
        self.assertContains(response, "Giao dịch trong tuần")
        self.assertContains(response, "Chi")

    def test_reports_default_to_latest_day_and_show_month_transactions(self):
        today = timezone.localdate()
        latest_date = today - timedelta(days=1)
        Transaction.objects.create(
            user=self.user,
            type=Transaction.Type.INCOME,
            title="Giao dịch mới nhất",
            amount=Decimal("1000"),
            date=latest_date,
        )
        Transaction.objects.create(
            user=self.user,
            type=Transaction.Type.EXPENSE,
            title="Giao dịch cùng tháng",
            amount=Decimal("200"),
            date=latest_date,
        )

        response = self.client.get(
            reverse("reports"), {"year": latest_date.year, "month": latest_date.month}
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["selected_day"], latest_date)
        self.assertEqual(response.context["selected_month"], latest_date.month)
        self.assertEqual(response.context["monthly_transactions"].count(), 2)
        self.assertEqual(response.context["weekly_transactions"].count(), 2)
        self.assertContains(response, "Giao dịch trong tháng")

    def test_reports_include_daily_breakdown(self):
        today = timezone.localdate()
        Transaction.objects.create(
            user=self.user,
            type=Transaction.Type.INCOME,
            title="Lương",
            amount=Decimal("500"),
            date=today,
        )
        Transaction.objects.create(
            user=self.user,
            type=Transaction.Type.EXPENSE,
            title="Ăn uống",
            amount=Decimal("120"),
            date=today,
            category="Ăn uống",
            note="Sáng",
        )

        response = self.client.get(reverse("reports"), {"day": today.isoformat()})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["daily_income"], Decimal("500"))
        self.assertEqual(response.context["daily_expense"], Decimal("120"))
        self.assertContains(response, "Chi tiết theo ngày")
        self.assertContains(response, "Lương")
        self.assertContains(response, "Ăn uống")
        self.assertContains(response, '<span class="positive">Thu nhập</span>')
        self.assertContains(response, '<span class="negative">Chi tiêu</span>')

    def test_new_management_pages_render(self):
        for page in ("categories", "settings", "transaction_search"):
            with self.subTest(page=page):
                self.assertEqual(self.client.get(reverse(page)).status_code, 200)

    def test_category_create_and_duplicate_are_handled(self):
        response = self.client.post(
            reverse("categories"),
            {"name": "Thú cưng", "type": Category.Type.EXPENSE, "icon": "🐾", "color": "#16845f"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            Category.objects.filter(user=self.user, name="Thú cưng", type=Category.Type.EXPENSE).exists()
        )

        response = self.client.post(
            reverse("categories"),
            {"name": "Thú cưng", "type": Category.Type.EXPENSE, "icon": "🐾", "color": "#16845f"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Bạn đã có danh mục cùng tên")

    def test_transaction_search_and_export_are_user_scoped(self):
        Transaction.objects.create(
            user=self.user,
            type=Transaction.Type.EXPENSE,
            title="Mua sách",
            amount=Decimal("200"),
            date=timezone.localdate(),
        )
        other_user = User.objects.create_user(username="minh", password="test-password-123")
        Transaction.objects.create(
            user=other_user,
            type=Transaction.Type.EXPENSE,
            title="Mua sách riêng",
            amount=Decimal("300"),
            date=timezone.localdate(),
        )

        response = self.client.get(reverse("transaction_search"), {"q": "sách"})
        self.assertEqual(response.context["result_count"], 1)
        self.assertContains(response, "Mua sách")
        self.assertNotContains(response, "Mua sách riêng")

        response = self.client.get(reverse("transaction_export"), {"type": "expense"})
        self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn("Mua sách", response.content.decode("utf-8-sig"))
        self.assertNotIn("Mua sách riêng", response.content.decode("utf-8-sig"))

    def test_transaction_delete_requires_post_and_csv_guards_spreadsheet_formulas(self):
        transaction = Transaction.objects.create(
            user=self.user,
            type=Transaction.Type.EXPENSE,
            title="=1+1",
            amount=Decimal("200"),
            date=timezone.localdate(),
        )

        response = self.client.get(reverse("transaction_delete", args=[transaction.pk]))
        self.assertEqual(response.status_code, 405)
        self.assertTrue(Transaction.objects.filter(pk=transaction.pk).exists())

        response = self.client.get(reverse("transaction_export"))
        self.assertIn("'=1+1", response.content.decode("utf-8-sig"))

    def test_budget_is_upserted_and_goal_can_be_updated(self):
        today = timezone.localdate()
        budget_data = {
            "category": "Ăn uống",
            "amount": "1000000",
            "month": today.month,
            "year": today.year,
        }
        self.client.post(reverse("budget"), budget_data)
        budget_data["amount"] = "1500000"
        self.client.post(reverse("budget"), budget_data)
        self.assertEqual(Budget.objects.filter(user=self.user).count(), 1)
        self.assertEqual(Budget.objects.get(user=self.user).amount, Decimal("1500000"))

        goal = SavingsGoal.objects.create(
            user=self.user, name="Du lịch", target_amount=Decimal("5000"), saved_amount=Decimal("1000")
        )
        response = self.client.post(
            reverse("savings_edit", args=[goal.pk]),
            {
                "name": "Du lịch Đà Nẵng",
                "target_amount": "5000",
                "saved_amount": "2500",
                "target_date": "",
            },
        )
        goal.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(goal.name, "Du lịch Đà Nẵng")
        self.assertEqual(goal.saved_amount, Decimal("2500"))

    def test_profile_update_and_password_change(self):
        response = self.client.post(
            reverse("settings"),
            {"form_type": "profile", "first_name": "Lan", "last_name": "Nguyễn", "email": "lan@example.com"},
        )
        self.assertEqual(response.status_code, 302)
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, "Lan")

        response = self.client.post(
            reverse("settings"),
            {
                "form_type": "password",
                "old_password": "test-password-123",
                "new_password1": "Another-strong-password-123",
                "new_password2": "Another-strong-password-123",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("Another-strong-password-123"))
