import csv
import json
import urllib.error
import urllib.request
from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth import update_session_auth_hash
from django.core.paginator import Paginator
from django.conf import settings
from django.db import transaction as db_transaction
from django.db.models import Q, Sum
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from django.utils import timezone

from .forms import (
    AccountPasswordChangeForm,
    BankAccountForm,
    BankReconciliationForm,
    BankTransferForm,
    BudgetForm,
    CategoryForm,
    ProfileForm,
    RegisterForm,
    SavingsGoalForm,
    TransactionForm,
)
from .models import (
    BankAccount,
    BankReconciliation,
    BankTransfer,
    Budget,
    Category,
    SavingsGoal,
    Transaction,
)


def sum_transaction_amount(queryset, transaction_type=None):
    filtered_queryset = queryset if transaction_type is None else queryset.filter(type=transaction_type)
    return filtered_queryset.aggregate(total=Sum("amount"))["total"] or 0


def format_chat_money(amount):
    return f"{int(amount or 0):,}".replace(",", ".") + " đ"


def ask_gemini(message, financial_context):
    api_key = getattr(settings, "GEMINI_API_KEY", "")
    if not api_key:
        return None

    model = getattr(settings, "GEMINI_MODEL", "gemini-2.0-flash")
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:generateContent?key={api_key}"
    )
    prompt = (
        "Bạn là trợ lý tài chính cá nhân của ứng dụng quản lý thu chi Việt Nam. "
        "Chỉ dựa vào dữ liệu được cung cấp, trả lời ngắn gọn bằng tiếng Việt, "
        "không yêu cầu người dùng gửi mật khẩu hoặc thông tin nhạy cảm.\n\n"
        f"Dữ liệu tài chính: {financial_context}\n"
        f"Câu hỏi người dùng: {message}"
    )
    payload = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.2, "maxOutputTokens": 300},
    }).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            result = json.loads(response.read().decode("utf-8"))
        candidates = result.get("candidates") or []
        if not candidates:
            return None
        parts = candidates[0].get("content", {}).get("parts") or []
        reply = "".join(part.get("text", "") for part in parts).strip()
        return reply or None
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        return None


@login_required
@require_POST
def chatbot(request):
    message = ""
    if request.content_type and "json" in request.content_type:
        try:
            message = json.loads(request.body.decode("utf-8")).get("message", "")
        except (json.JSONDecodeError, UnicodeDecodeError):
            message = ""
    else:
        message = request.POST.get("message", "")

    message = str(message).strip()
    if not message:
        return JsonResponse({"reply": "Bạn hãy nhập câu hỏi về tài chính của mình nhé."})

    today = timezone.localdate()
    normalized = message.lower()
    transactions = Transaction.objects.filter(user=request.user)
    month_transactions = transactions.filter(date__year=today.year, date__month=today.month)
    income = sum_transaction_amount(month_transactions, Transaction.Type.INCOME)
    expense = sum_transaction_amount(month_transactions, Transaction.Type.EXPENSE)

    if any(word in normalized for word in ("xin chào", "chào", "hello", "hi")):
        reply = "Xin chào! Tôi có thể giúp bạn xem thu nhập, chi tiêu, ngân sách, tiết kiệm và các giao dịch gần đây."
    elif any(word in normalized for word in ("thu nhập", "thu")):
        reply = f"Trong tháng {today.month}/{today.year}, tổng thu nhập của bạn là {format_chat_money(income)}."
    elif any(word in normalized for word in ("chi tiêu", "đã chi", "chi")):
        reply = f"Trong tháng {today.month}/{today.year}, bạn đã chi {format_chat_money(expense)}."
    elif any(word in normalized for word in ("ngân sách", "vượt ngân", "budget")):
        budgets = Budget.objects.filter(user=request.user, month=today.month, year=today.year)
        if not budgets.exists():
            reply = "Bạn chưa thiết lập ngân sách cho tháng này."
        else:
            parts = []
            month_spending = {
                row["category"]: row["total"]
                for row in month_transactions.filter(type=Transaction.Type.EXPENSE)
                .values("category").annotate(total=Sum("amount"))
            }
            for budget in budgets:
                spent = month_spending.get(budget.category, 0) or 0
                status = "vượt ngân sách" if spent > budget.amount else "còn trong ngân sách"
                parts.append(f"{budget.category}: {format_chat_money(spent)} / {format_chat_money(budget.amount)} ({status})")
            reply = "Tình hình ngân sách tháng này:\n" + "\n".join(parts)
    elif any(word in normalized for word in ("tiết kiệm", "mục tiêu")):
        goals = SavingsGoal.objects.filter(user=request.user)
        if not goals.exists():
            reply = "Bạn chưa có mục tiêu tiết kiệm nào."
        else:
            goal = goals.first()
            reply = (
                f"Mục tiêu “{goal.name}”: đã tiết kiệm {format_chat_money(goal.saved_amount)} "
                f"/ {format_chat_money(goal.target_amount)} ({goal.progress_percent}%)."
            )
    elif any(word in normalized for word in ("giao dịch", "mới nhất", "gần đây")):
        recent = transactions.select_related("bank_account")[:5]
        if not recent:
            reply = "Bạn chưa có giao dịch nào."
        else:
            lines = []
            for item in recent:
                kind = "Thu" if item.type == Transaction.Type.INCOME else "Chi"
                lines.append(
                    f"{item.date.strftime('%d/%m')}: {kind} {item.title} – {format_chat_money(item.amount)}"
                )
            reply = "5 giao dịch gần đây:\n" + "\n".join(lines)
    elif any(word in normalized for word in ("số dư", "còn lại", "tổng kết", "tình hình")):
        accounts, bank_total = add_bank_account_balances(
            BankAccount.objects.filter(user=request.user),
            request.user,
        )
        balance = income - expense
        reply = (
            f"Trong tháng {today.month}/{today.year}: thu {format_chat_money(income)}, "
            f"chi {format_chat_money(expense)}, còn chênh lệch {format_chat_money(balance)}. "
            f"Tổng số dư các tài khoản ngân hàng là {format_chat_money(bank_total)}."
        )
    elif any(word in normalized for word in ("giúp", "hướng dẫn", "trợ giúp")):
        reply = "Bạn có thể hỏi: “Số dư?”, “Thu nhập tháng này?”, “Chi tiêu?”, “Ngân sách?”, “Tiết kiệm?” hoặc “Giao dịch gần đây?”"
    else:
        _, bank_total = add_bank_account_balances(
            BankAccount.objects.filter(user=request.user),
            request.user,
        )
        recent = list(transactions.select_related("bank_account").values(
            "date", "title", "category", "amount", "type"
        )[:5])
        goals = list(SavingsGoal.objects.filter(user=request.user).values(
            "name", "target_amount", "saved_amount"
        )[:3])
        budgets = list(Budget.objects.filter(
            user=request.user,
            month=today.month,
            year=today.year,
        ).values("category", "amount")[:10])
        financial_context = json.dumps({
            "month": f"{today.month}/{today.year}",
            "income": str(income),
            "expense": str(expense),
            "bank_total": str(bank_total),
            "recent_transactions": [
                {
                    "date": str(item["date"]),
                    "title": item["title"],
                    "category": item["category"],
                    "amount": str(item["amount"]),
                    "type": item["type"],
                }
                for item in recent
            ],
            "savings_goals": [
                {
                    "name": item["name"],
                    "target_amount": str(item["target_amount"]),
                    "saved_amount": str(item["saved_amount"]),
                }
                for item in goals
            ],
            "budgets": [
                {"category": item["category"], "amount": str(item["amount"])}
                for item in budgets
            ],
        }, ensure_ascii=False)
        reply = ask_gemini(message, financial_context)
        if not reply:
            reply = "Mình chưa hiểu câu hỏi này. Hãy thử hỏi về thu nhập, chi tiêu, số dư, ngân sách, tiết kiệm hoặc giao dịch gần đây."

    return JsonResponse({"reply": reply})


def add_bank_account_balances(accounts, user):
    accounts = list(accounts)
    if not accounts:
        return accounts, 0

    account_ids = [account.pk for account in accounts]
    transactions = {
        row["bank_account_id"]: row
        for row in Transaction.objects.filter(user=user, bank_account_id__in=account_ids)
        .values("bank_account_id")
        .annotate(
            income=Sum("amount", filter=Q(type=Transaction.Type.INCOME)),
            expense=Sum("amount", filter=Q(type=Transaction.Type.EXPENSE)),
        )
    }
    transfers_out = {
        row["source_account_id"]: row["total"]
        for row in BankTransfer.objects.filter(user=user, source_account_id__in=account_ids)
        .values("source_account_id")
        .annotate(total=Sum("amount"))
    }
    transfers_in = {
        row["destination_account_id"]: row["total"]
        for row in BankTransfer.objects.filter(user=user, destination_account_id__in=account_ids)
        .values("destination_account_id")
        .annotate(total=Sum("amount"))
    }
    reconciliations = {
        row["bank_account_id"]: row["total"]
        for row in BankReconciliation.objects.filter(user=user, bank_account_id__in=account_ids)
        .values("bank_account_id")
        .annotate(total=Sum("difference"))
    }

    total_balance = 0
    for account in accounts:
        transaction_totals = transactions.get(account.pk, {})
        account.income_total = transaction_totals.get("income") or 0
        account.expense_total = transaction_totals.get("expense") or 0
        account.transfer_out_total = transfers_out.get(account.pk) or 0
        account.transfer_in_total = transfers_in.get(account.pk) or 0
        account.adjustment_total = reconciliations.get(account.pk) or 0
        account.balance = (
            account.opening_balance
            + account.income_total
            - account.expense_total
            - account.transfer_out_total
            + account.transfer_in_total
            + account.adjustment_total
        )
        total_balance += account.balance
    return accounts, total_balance


DEFAULT_CATEGORIES = {
    Category.Type.INCOME: [("Lương", "💼"), ("Thưởng", "🎁"), ("Đầu tư", "📈"), ("Khác", "💰")],
    Category.Type.EXPENSE: [
        ("Ăn uống", "🍜"), ("Tiền nhà", "🏠"), ("Đi lại", "🚗"),
        ("Mua sắm", "🛍️"), ("Giải trí", "🎮"), ("Y tế", "💊"),
        ("Học tập", "📚"), ("Hóa đơn", "🧾"), ("Khác", "📦"),
    ],
}


def ensure_default_categories(user):
    if Category.objects.filter(user=user).exists():
        return
    Category.objects.bulk_create(
        [
            Category(user=user, name=name, type=category_type, icon=icon)
            for category_type, categories in DEFAULT_CATEGORIES.items()
            for name, icon in categories
        ],
        ignore_conflicts=True,
    )


def parse_filter_date(request, key):
    value = request.GET.get(key, "").strip()
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        messages.error(request, f"Ngày lọc '{value}' không hợp lệ.")
        return None


def register_view(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        messages.success(request, "Tạo tài khoản thành công. Chào mừng bạn!")
        return redirect("dashboard")
    return render(request, "register.html", {"form": form})


@login_required
def dashboard(request):
    today = timezone.localdate()
    ensure_default_categories(request.user)
    periods = {
        "7": ("7 ngày", today - timedelta(days=6), today),
        "30": ("30 ngày", today - timedelta(days=29), today),
        "month": ("Tháng này", today.replace(day=1), today),
        "year": ("Năm nay", today.replace(month=1, day=1), today),
    }
    selected_period = request.GET.get("period", "month")
    if selected_period not in periods:
        selected_period = "month"
    period_label, start_date, end_date = periods[selected_period]
    period_transactions = Transaction.objects.filter(
        user=request.user, date__range=(start_date, end_date)
    )
    income = sum_transaction_amount(period_transactions, Transaction.Type.INCOME)
    expense = sum_transaction_amount(period_transactions, Transaction.Type.EXPENSE)
    chart = {"labels": [], "income": [], "expense": []}
    if selected_period == "year":
        monthly_totals = {
            row["date__month"]: row
            for row in period_transactions.values("date__month").annotate(
                income=Sum("amount", filter=Q(type=Transaction.Type.INCOME)),
                expense=Sum("amount", filter=Q(type=Transaction.Type.EXPENSE)),
            )
        }
        for month in range(1, 13):
            totals = monthly_totals.get(month, {})
            chart["labels"].append(f"T{month}")
            chart["income"].append(float(totals.get("income") or 0))
            chart["expense"].append(float(totals.get("expense") or 0))
    else:
        daily_totals = {
            row["date"]: row
            for row in period_transactions.values("date")
            .annotate(
                income=Sum("amount", filter=Q(type=Transaction.Type.INCOME)),
                expense=Sum("amount", filter=Q(type=Transaction.Type.EXPENSE)),
            )
        }
        current_date = start_date
        while current_date <= end_date:
            totals = daily_totals.get(current_date, {})
            chart["labels"].append(current_date.strftime("%d/%m"))
            chart["income"].append(float(totals.get("income") or 0))
            chart["expense"].append(float(totals.get("expense") or 0))
            current_date += timedelta(days=1)
    category_rows = list(
        period_transactions.filter(type=Transaction.Type.EXPENSE)
        .values("category")
        .annotate(total=Sum("amount"))
        .order_by("-total")[:8]
    )
    category_colors = list(
        Category.objects.filter(user=request.user, type=Category.Type.EXPENSE)
        .values("name", "color")
    )
    category_color_map = {item["name"]: item["color"] for item in category_colors}
    category_chart = {
        "labels": [row["category"] or "Chưa phân loại" for row in category_rows],
        "values": [float(row["total"]) for row in category_rows],
        "colors": [category_color_map.get(row["category"]) for row in category_rows],
    }
    month_budgets = Budget.objects.filter(user=request.user, month=today.month, year=today.year)
    month_spending = {
        row["category"]: row["total"]
        for row in Transaction.objects.filter(
            user=request.user,
            type=Transaction.Type.EXPENSE,
            date__year=today.year,
            date__month=today.month,
        ).values("category").annotate(total=Sum("amount"))
    }
    budget_summaries = []
    for budget in month_budgets:
        spent = month_spending.get(budget.category, 0) or 0
        budget_summaries.append(
            {
                "category": budget.category,
                "amount": budget.amount,
                "spent": spent,
                "percent": min(100, int(spent * 100 / budget.amount)),
                "over": spent > budget.amount,
            }
        )
    savings_goal = SavingsGoal.objects.filter(user=request.user).first()
    alerts = [item for item in budget_summaries if item["over"]]
    budget_limit = sum((item["amount"] for item in budget_summaries), 0)
    budget_spent = sum((item["spent"] for item in budget_summaries), 0)
    budget_percent = min(100, int(budget_spent * 100 / budget_limit)) if budget_limit else 0
    bank_accounts, bank_total_balance = add_bank_account_balances(
        BankAccount.objects.filter(user=request.user),
        request.user,
    )
    return render(
        request,
        "dashboard.html",
        {
            "income": income,
            "expense": expense,
            "balance": income - expense,
            "bank_total_balance": bank_total_balance,
            "bank_account_count": len(bank_accounts),
            "period": selected_period,
            "period_label": period_label,
            "chart": chart,
            "category_chart": category_chart,
            "category_total": sum(category_chart["values"]),
            "budget_summaries": budget_summaries,
            "budget_limit": budget_limit,
            "budget_percent": budget_percent,
            "savings_goal": savings_goal,
            "alerts": alerts,
            "recent_transactions": Transaction.objects.filter(user=request.user)
            .select_related("bank_account")[:8],
            "month_name": today.strftime("%m/%Y"),
        },
    )


@login_required
def transaction_list(request, transaction_type):
    if transaction_type not in (Transaction.Type.INCOME, Transaction.Type.EXPENSE):
        return redirect("dashboard")
    ensure_default_categories(request.user)
    transactions = Transaction.objects.filter(
        user=request.user, type=transaction_type
    ).select_related("bank_account")
    query = request.GET.get("q", "").strip()
    if query:
        transactions = transactions.filter(
            Q(title__icontains=query) | Q(category__icontains=query) | Q(note__icontains=query)
        )
    start_date = parse_filter_date(request, "from")
    end_date = parse_filter_date(request, "to")
    invalid_start = bool(request.GET.get("from", "").strip()) and start_date is None
    invalid_end = bool(request.GET.get("to", "").strip()) and end_date is None
    if invalid_start or invalid_end:
        transactions = transactions.none()
    if start_date:
        transactions = transactions.filter(date__gte=start_date)
    if end_date:
        transactions = transactions.filter(date__lte=end_date)
    if start_date and end_date and start_date > end_date:
        messages.error(request, "Ngày bắt đầu không được sau ngày kết thúc.")
        transactions = transactions.none()
    category = request.GET.get("category", "").strip()
    if category:
        transactions = transactions.filter(category=category)
    paginator = Paginator(transactions, 20)
    page_obj = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "income_list.html" if transaction_type == Transaction.Type.INCOME else "expense_list.html",
        {
            "transactions": page_obj.object_list,
            "page_obj": page_obj,
            "transaction_type": transaction_type,
            "total": transactions.aggregate(total=Sum("amount"))["total"] or 0,
            "query": query,
            "start_date": request.GET.get("from", ""),
            "end_date": request.GET.get("to", ""),
            "selected_category": category,
            "categories": Category.objects.filter(
                user=request.user, type__in=[transaction_type, Category.Type.BOTH]
            ),
            "transaction_count": paginator.count,
        },
    )


@login_required
def transaction_create(request):
    ensure_default_categories(request.user)
    initial_type = request.GET.get("type")
    if initial_type not in (Transaction.Type.INCOME, Transaction.Type.EXPENSE):
        initial_type = Transaction.Type.EXPENSE
    form = TransactionForm(request.POST or None, initial={"type": initial_type}, user=request.user)
    if request.method == "POST" and form.is_valid():
        transaction = form.save(commit=False)
        transaction.user = request.user
        transaction.save()
        messages.success(request, "Đã thêm giao dịch.")
        return redirect("income_list" if transaction.type == Transaction.Type.INCOME else "expense_list")
    return render(request, "transaction_form.html", {"form": form, "is_edit": False})


@login_required
def transaction_edit(request, pk):
    ensure_default_categories(request.user)
    transaction = get_object_or_404(Transaction, pk=pk, user=request.user)
    form = TransactionForm(request.POST or None, instance=transaction, user=request.user)
    if request.method == "POST" and form.is_valid():
        transaction = form.save()
        messages.success(request, "Đã cập nhật giao dịch.")
        return redirect("income_list" if transaction.type == Transaction.Type.INCOME else "expense_list")
    return render(request, "transaction_form.html", {"form": form, "is_edit": True})


@login_required
@require_POST
def transaction_delete(request, pk):
    transaction = get_object_or_404(Transaction, pk=pk, user=request.user)
    transaction_type = transaction.type
    transaction.delete()
    messages.success(request, "Đã xóa giao dịch.")
    return redirect("income_list" if transaction_type == Transaction.Type.INCOME else "expense_list")


@login_required
def transaction_export(request):
    transactions = Transaction.objects.filter(user=request.user).select_related("bank_account")
    transaction_type = request.GET.get("type")
    if transaction_type in (Transaction.Type.INCOME, Transaction.Type.EXPENSE):
        transactions = transactions.filter(type=transaction_type)
    query = request.GET.get("q", "").strip()
    if query:
        transactions = transactions.filter(
            Q(title__icontains=query) | Q(category__icontains=query) | Q(note__icontains=query)
        )
    category = request.GET.get("category", "").strip()
    if category:
        transactions = transactions.filter(category=category)
    start_date = parse_filter_date(request, "from")
    end_date = parse_filter_date(request, "to")
    if (
        (request.GET.get("from", "").strip() and start_date is None)
        or (request.GET.get("to", "").strip() and end_date is None)
        or (start_date and end_date and start_date > end_date)
    ):
        if start_date and end_date and start_date > end_date:
            messages.error(request, "Ngày bắt đầu không được sau ngày kết thúc.")
        if transaction_type == Transaction.Type.INCOME:
            return redirect("income_list")
        if transaction_type == Transaction.Type.EXPENSE:
            return redirect("expense_list")
        return redirect("transaction_search")
    if start_date:
        transactions = transactions.filter(date__gte=start_date)
    if end_date:
        transactions = transactions.filter(date__lte=end_date)
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="so-thu-chi.csv"'
    response.write("\ufeff")
    writer = csv.writer(response)
    writer.writerow(["Ngày", "Loại", "Nội dung", "Danh mục", "Tài khoản", "Số tiền", "Ghi chú"])
    for item in transactions.iterator():
        writer.writerow(
            [
                item.date.strftime("%d/%m/%Y"),
                item.get_type_display(),
                safe_csv_text(item.title),
                safe_csv_text(item.category),
                safe_csv_text(item.bank_account.name if item.bank_account else ""),
                item.amount,
                safe_csv_text(item.note),
            ]
        )
    return response


def safe_csv_text(value):
    text = str(value)
    if text.lstrip(" \t\r\n").startswith(("=", "+", "-", "@")):
        return "'" + text
    return text


@login_required
def transaction_search(request):
    query = request.GET.get("q", "").strip()
    transactions = Transaction.objects.filter(user=request.user).select_related("bank_account")
    if query:
        transactions = transactions.filter(
            Q(title__icontains=query) | Q(category__icontains=query) | Q(note__icontains=query)
        )
    paginator = Paginator(transactions, 25)
    page_obj = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "search_results.html",
        {
            "query": query,
            "transactions": page_obj.object_list,
            "page_obj": page_obj,
            "result_count": paginator.count,
        },
    )


@login_required
def reports(request):
    today = timezone.localdate()
    selected_year = today.year
    try:
        selected_year = int(request.GET.get("year", selected_year))
        if selected_year < 2000 or selected_year > 2100:
            raise ValueError
    except (TypeError, ValueError):
        messages.error(request, "Năm báo cáo không hợp lệ.")
        selected_year = today.year

    user_transactions = Transaction.objects.filter(user=request.user, date__year=selected_year)
    latest_transaction_day = user_transactions.order_by("-date").values_list("date", flat=True).first()
    selected_day_raw = request.GET.get(
        "day", (latest_transaction_day or today).isoformat()
    ).strip()
    try:
        selected_day = date.fromisoformat(selected_day_raw) if selected_day_raw else today
        if selected_day.year != selected_year and selected_day_raw:
            selected_day = today
    except ValueError:
        messages.error(request, "Ngày báo cáo không hợp lệ.")
        selected_day = today

    monthly_data = {
        row["date__month"]: row
        for row in user_transactions.values("date__month").annotate(
            income=Sum("amount", filter=Q(type=Transaction.Type.INCOME)),
            expense=Sum("amount", filter=Q(type=Transaction.Type.EXPENSE)),
        )
    }
    monthly = []
    for month in range(1, 13):
        row = monthly_data.get(month, {})
        month_income = row.get("income") or 0
        month_expense = row.get("expense") or 0
        monthly.append(
            {
                "month": month,
                "income": month_income,
                "expense": month_expense,
                "balance": month_income - month_expense,
            }
        )
    totals = user_transactions.aggregate(
        income=Sum("amount", filter=Q(type=Transaction.Type.INCOME)),
        expense=Sum("amount", filter=Q(type=Transaction.Type.EXPENSE)),
    )
    total_income = totals["income"] or 0
    total_expense = totals["expense"] or 0

    daily_transactions = user_transactions.filter(date=selected_day).order_by("type", "-amount")
    daily_income = sum_transaction_amount(daily_transactions, Transaction.Type.INCOME)
    daily_expense = sum_transaction_amount(daily_transactions, Transaction.Type.EXPENSE)

    weekly_start = today - timedelta(days=6)
    weekly_transactions = Transaction.objects.filter(
        user=request.user,
        date__gte=weekly_start,
        date__lte=today,
    ).select_related("bank_account")
    weekly_transaction_details = weekly_transactions.order_by("-date", "-created_at")
    weekly_rows = []
    weekly_totals = {"income": 0, "expense": 0}
    for offset in range(7):
        current_day = weekly_start + timedelta(days=offset)
        day_transactions = weekly_transactions.filter(date=current_day)
        income = sum_transaction_amount(day_transactions, Transaction.Type.INCOME)
        expense = sum_transaction_amount(day_transactions, Transaction.Type.EXPENSE)
        weekly_totals["income"] += income
        weekly_totals["expense"] += expense
        weekly_rows.append(
            {
                "day": current_day,
                "label": current_day.strftime("%a"),
                "date_label": current_day.strftime("%d/%m"),
                "income": income,
                "expense": expense,
                "balance": income - expense,
            }
        )

    selected_month_raw = request.GET.get("month", "").strip()
    try:
        selected_month = int(selected_month_raw) if selected_month_raw else selected_day.month
        if not 1 <= selected_month <= 12:
            raise ValueError
    except (TypeError, ValueError):
        messages.error(request, "Tháng báo cáo không hợp lệ.")
        selected_month = selected_day.month
    monthly_transactions = user_transactions.filter(
        date__month=selected_month
    ).select_related("bank_account").order_by("-date", "-created_at")

    return render(
        request,
        "reports.html",
        {
            "year": selected_year,
            "monthly": monthly,
            "total_income": total_income,
            "total_expense": total_expense,
            "balance": total_income - total_expense,
            "weekly": weekly_rows,
            "weekly_transactions": weekly_transaction_details,
            "weekly_total_income": weekly_totals["income"],
            "weekly_total_expense": weekly_totals["expense"],
            "weekly_balance": weekly_totals["income"] - weekly_totals["expense"],
            "weekly_start": weekly_start,
            "weekly_end": today,
            "selected_day": selected_day,
            "selected_month": selected_month,
            "monthly_transactions": monthly_transactions,
            "daily_transactions": daily_transactions,
            "daily_income": daily_income,
            "daily_expense": daily_expense,
            "daily_balance": daily_income - daily_expense,
        },
    )


@login_required
def budget_view(request):
    today = timezone.localdate()
    try:
        month = int(request.GET.get("month", today.month))
        year = int(request.GET.get("year", today.year))
        if not 1 <= month <= 12 or not 2000 <= year <= 2100:
            raise ValueError
    except (TypeError, ValueError):
        messages.error(request, "Tháng hoặc năm ngân sách không hợp lệ.")
        month, year = today.month, today.year
    form = BudgetForm(
        request.POST or None,
        initial={"month": month, "year": year},
    )
    if request.method == "POST" and form.is_valid():
        Budget.objects.update_or_create(
            user=request.user,
            category=form.cleaned_data["category"],
            month=form.cleaned_data["month"],
            year=form.cleaned_data["year"],
            defaults={"amount": form.cleaned_data["amount"]},
        )
        messages.success(request, "Đã lưu ngân sách.")
        return redirect("budget")
    budgets = Budget.objects.filter(user=request.user, month=month, year=year)
    for budget in budgets:
        budget.spent = Transaction.objects.filter(
            user=request.user,
            type=Transaction.Type.EXPENSE,
            category__iexact=budget.category,
            date__year=year,
            date__month=month,
        ).aggregate(total=Sum("amount"))["total"] or 0
    return render(
        request, "budget.html",
        {"form": form, "budgets": budgets, "today": today, "selected_month": month, "selected_year": year},
    )


@login_required
@require_POST
def budget_delete(request, pk):
    budget = get_object_or_404(Budget, pk=pk, user=request.user)
    budget.delete()
    messages.success(request, "Đã xóa ngân sách.")
    return redirect("budget")


@login_required
def savings_view(request):
    form = SavingsGoalForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        goal = form.save(commit=False)
        goal.user = request.user
        goal.save()
        messages.success(request, "Đã lưu mục tiêu tiết kiệm.")
        return redirect("savings")
    return render(
        request,
        "savings.html",
        {"form": form, "goals": SavingsGoal.objects.filter(user=request.user)},
    )


@login_required
def savings_edit(request, pk):
    goal = get_object_or_404(SavingsGoal, pk=pk, user=request.user)
    form = SavingsGoalForm(request.POST or None, instance=goal)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Đã cập nhật mục tiêu tiết kiệm.")
        return redirect("savings")
    return render(request, "goal_form.html", {"form": form, "goal": goal})


@login_required
@require_POST
def savings_delete(request, pk):
    goal = get_object_or_404(SavingsGoal, pk=pk, user=request.user)
    goal.delete()
    messages.success(request, "Đã xóa mục tiêu.")
    return redirect("savings")


@login_required
def categories(request):
    ensure_default_categories(request.user)
    form = CategoryForm(request.POST or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        category = form.save(commit=False)
        category.user = request.user
        category.save()
        messages.success(request, "Đã thêm danh mục.")
        return redirect("categories")
    return render(
        request,
        "categories.html",
        {"form": form, "categories": Category.objects.filter(user=request.user)},
    )


@login_required
@require_POST
def category_delete(request, pk):
    category = get_object_or_404(Category, pk=pk, user=request.user)
    category.delete()
    messages.success(request, "Đã xóa danh mục. Giao dịch cũ vẫn được giữ nguyên.")
    return redirect("categories")


@login_required
def bank_accounts(request):
    action = request.POST.get("action", "account") if request.method == "POST" else ""
    account_form = BankAccountForm(request.POST if action == "account" else None)
    transfer_form = BankTransferForm(
        request.POST if action == "transfer" else None,
        user=request.user,
    )
    reconciliation_form = BankReconciliationForm(
        request.POST if action == "reconcile" else None,
        user=request.user,
    )

    if request.method == "POST":
        if action == "account" and account_form.is_valid():
            account = account_form.save(commit=False)
            account.user = request.user
            account.save()
            messages.success(request, "Đã thêm tài khoản ngân hàng.")
            return redirect("bank_accounts")
        if action == "transfer" and transfer_form.is_valid():
            transfer = transfer_form.save(commit=False)
            transfer.user = request.user
            transfer.save()
            messages.success(request, "Đã chuyển tiền giữa hai tài khoản.")
            return redirect("bank_accounts")
        if action == "reconcile" and reconciliation_form.is_valid():
            with db_transaction.atomic():
                account = get_object_or_404(
                    BankAccount.objects.select_for_update(),
                    pk=reconciliation_form.cleaned_data["bank_account"].pk,
                    user=request.user,
                )
                add_bank_account_balances([account], request.user)
                reconciliation = reconciliation_form.save(commit=False)
                reconciliation.user = request.user
                reconciliation.system_balance = account.balance
                reconciliation.difference = (
                    reconciliation.statement_balance - reconciliation.system_balance
                )
                reconciliation.save()
            messages.success(
                request,
                f"Đã đối soát. Chênh lệch ghi nhận: {reconciliation.difference:+,.0f} ₫.",
            )
            return redirect("bank_accounts")
        if action not in ("account", "transfer", "reconcile"):
            messages.error(request, "Tác vụ ngân hàng không hợp lệ.")
            return redirect("bank_accounts")

    accounts, total_balance = add_bank_account_balances(
        BankAccount.objects.filter(user=request.user),
        request.user,
    )
    return render(
        request,
        "bank_accounts.html",
        {
            "form": account_form,
            "transfer_form": transfer_form,
            "reconciliation_form": reconciliation_form,
            "accounts": accounts,
            "total_balance": total_balance,
        },
    )


@login_required
def bank_account_detail(request, pk):
    account = get_object_or_404(BankAccount, pk=pk, user=request.user)
    add_bank_account_balances([account], request.user)
    entries = []

    for item in Transaction.objects.filter(
        user=request.user, bank_account=account
    ):
        is_income = item.type == Transaction.Type.INCOME
        movement = item.amount if is_income else -item.amount
        entries.append(
            {
                "date": item.date,
                "created_at": item.created_at,
                "id": item.pk,
                "title": item.title,
                "detail": item.category or item.get_type_display(),
                "note": item.note,
                "kind": item.get_type_display(),
                "movement": movement,
            }
        )

    for item in BankTransfer.objects.filter(user=request.user).filter(
        Q(source_account=account) | Q(destination_account=account)
    ).select_related("source_account", "destination_account"):
        is_incoming = item.destination_account_id == account.pk
        other_account = item.source_account if is_incoming else item.destination_account
        movement = item.amount if is_incoming else -item.amount
        direction = "Chuyển đến từ" if is_incoming else "Chuyển sang"
        entries.append(
            {
                "date": item.date,
                "created_at": item.created_at,
                "id": item.pk,
                "title": f"{direction} {other_account.name if other_account else 'tài khoản đã xóa'}",
                "detail": "Chuyển khoản nội bộ",
                "note": item.note,
                "kind": "Chuyển khoản",
                "movement": movement,
            }
        )

    for item in BankReconciliation.objects.filter(
        user=request.user, bank_account=account
    ):
        entries.append(
            {
                "date": item.date,
                "created_at": item.created_at,
                "id": item.pk,
                "title": "Đối soát số dư",
                "detail": (
                    f"Sao kê: {item.statement_balance:,.0f} ₫ · "
                    f"Trước đối soát: {item.system_balance:,.0f} ₫"
                ),
                "note": item.note,
                "kind": "Đối soát",
                "movement": item.difference,
            }
        )

    entries.sort(
        key=lambda item: (item["date"], item["created_at"], item["id"]),
        reverse=True,
    )
    running_balance = account.balance
    for item in entries:
        item["balance_after"] = running_balance
        running_balance -= item["movement"]
        item["amount"] = abs(item["movement"])
        item["is_increase"] = item["movement"] >= 0

    return render(
        request,
        "bank_account_detail.html",
        {"account": account, "entries": entries},
    )


@login_required
def bank_account_edit(request, pk):
    account = get_object_or_404(BankAccount, pk=pk, user=request.user)
    form = BankAccountForm(request.POST or None, instance=account)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Đã cập nhật tài khoản ngân hàng.")
        return redirect("bank_accounts")
    return render(
        request,
        "bank_account_form.html",
        {"form": form, "account": account},
    )


@login_required
@require_POST
def bank_account_delete(request, pk):
    account = get_object_or_404(BankAccount, pk=pk, user=request.user)
    account.delete()
    messages.success(request, "Đã xóa tài khoản. Các giao dịch liên quan vẫn được giữ lại.")
    return redirect("bank_accounts")


@login_required
def settings_view(request):
    profile_form = ProfileForm(request.POST if request.POST.get("form_type") == "profile" else None, instance=request.user)
    password_form = AccountPasswordChangeForm(
        request.user,
        request.POST if request.POST.get("form_type") == "password" else None,
    )
    if request.method == "POST" and request.POST.get("form_type") == "profile" and profile_form.is_valid():
        profile_form.save()
        messages.success(request, "Đã cập nhật thông tin tài khoản.")
        return redirect("settings")
    if request.method == "POST" and request.POST.get("form_type") == "password" and password_form.is_valid():
        user = password_form.save()
        update_session_auth_hash(request, user)
        messages.success(request, "Đã đổi mật khẩu.")
        return redirect("settings")
    return render(
        request,
        "settings.html",
        {"profile_form": profile_form, "password_form": password_form},
    )
