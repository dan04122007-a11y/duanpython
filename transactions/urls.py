from django.contrib.auth import views as auth_views
from django.urls import path

from . import views


urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("tro-ly/chatbot/", views.chatbot, name="chatbot"),
    path("dang-ky/", views.register_view, name="register"),
    path("dang-nhap/", auth_views.LoginView.as_view(template_name="login.html"), name="login"),
    path("dang-xuat/", auth_views.LogoutView.as_view(), name="logout"),
    path("thu-nhap/", views.transaction_list, {"transaction_type": "income"}, name="income_list"),
    path("chi-tieu/", views.transaction_list, {"transaction_type": "expense"}, name="expense_list"),
    path("giao-dich/them/", views.transaction_create, name="transaction_create"),
    path("ngan-hang/", views.bank_accounts, name="bank_accounts"),
    path("ngan-hang/<int:pk>/", views.bank_account_detail, name="bank_account_detail"),
    path("ngan-hang/<int:pk>/sua/", views.bank_account_edit, name="bank_account_edit"),
    path("ngan-hang/<int:pk>/xoa/", views.bank_account_delete, name="bank_account_delete"),
    path("giao-dich/tim-kiem/", views.transaction_search, name="transaction_search"),
    path("giao-dich/xuat-csv/", views.transaction_export, name="transaction_export"),
    path("giao-dich/<int:pk>/sua/", views.transaction_edit, name="transaction_edit"),
    path("giao-dich/<int:pk>/xoa/", views.transaction_delete, name="transaction_delete"),
    path("bao-cao/", views.reports, name="reports"),
    path("ngan-sach/", views.budget_view, name="budget"),
    path("ngan-sach/<int:pk>/xoa/", views.budget_delete, name="budget_delete"),
    path("tiet-kiem/", views.savings_view, name="savings"),
    path("tiet-kiem/<int:pk>/sua/", views.savings_edit, name="savings_edit"),
    path("tiet-kiem/<int:pk>/xoa/", views.savings_delete, name="savings_delete"),
    path("danh-muc/", views.categories, name="categories"),
    path("danh-muc/<int:pk>/xoa/", views.category_delete, name="category_delete"),
    path("cai-dat/", views.settings_view, name="settings"),
]
