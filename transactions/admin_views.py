from datetime import date

from django.conf import settings
from django.contrib import admin
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth import get_user_model
from django.db import connection
from django.db.models import Q, Sum
from django.shortcuts import render
from django.utils import timezone

from .models import BankAccount, Budget, Transaction


@staff_member_required
def reports(request):
    today = timezone.localdate()
    transactions = Transaction.objects.all()
    this_month = transactions.filter(date__year=today.year, date__month=today.month)
    totals = this_month.aggregate(
        income=Sum("amount", filter=Q(type=Transaction.Type.INCOME)),
        expense=Sum("amount", filter=Q(type=Transaction.Type.EXPENSE)),
    )
    grouped_months = {
        row["date__month"]: row
        for row in transactions.filter(date__year=today.year)
        .values("date__month")
        .annotate(
            income=Sum("amount", filter=Q(type=Transaction.Type.INCOME)),
            expense=Sum("amount", filter=Q(type=Transaction.Type.EXPENSE)),
        )
    }
    monthly_rows = []
    for month in range(1, 13):
        values = grouped_months.get(month, {})
        income = values.get("income") or 0
        expense = values.get("expense") or 0
        monthly_rows.append(
            {"month": month, "income": income, "expense": expense, "balance": income - expense}
        )

    context = {
        **admin.site.each_context(request),
        "title": "Báo cáo thống kê",
        "today": today,
        "month_income": totals["income"] or 0,
        "month_expense": totals["expense"] or 0,
        "user_count": get_user_model().objects.count(),
        "transaction_count": transactions.count(),
        "account_count": BankAccount.objects.count(),
        "budget_count": Budget.objects.count(),
        "monthly_rows": monthly_rows,
    }
    return render(request, "admin/reports.html", context)


@staff_member_required
def system_settings(request):
    context = {
        **admin.site.each_context(request),
        "title": "Cài đặt hệ thống",
        "settings_rows": (
            ("Môi trường", "Phát triển" if settings.DEBUG else "Sản phẩm"),
            ("Ngôn ngữ", settings.LANGUAGE_CODE),
            ("Múi giờ", settings.TIME_ZONE),
            ("Cơ sở dữ liệu", connection.vendor),
            ("Đường dẫn tệp tĩnh", settings.STATIC_URL),
            ("Ngày hệ thống", date.today().strftime("%d/%m/%Y")),
        ),
    }
    return render(request, "admin/system_settings.html", context)
