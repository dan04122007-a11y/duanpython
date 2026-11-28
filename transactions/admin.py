from django.contrib import admin
from django.contrib.admin.models import LogEntry

from .models import (
    BankAccount,
    BankReconciliation,
    BankTransfer,
    Budget,
    Category,
    SavingsGoal,
    Transaction,
)


admin.site.site_header = "Sổ Thu Chi"
admin.site.site_title = "Quản trị Sổ Thu Chi"
admin.site.index_title = "Tổng quan hệ thống"
admin.site.site_url = "/"


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "user", "type", "icon")
    list_filter = ("type",)
    search_fields = ("name", "user__username")


@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
    list_display = ("title", "user", "type", "category", "bank_account", "amount", "date")
    list_filter = ("type", "date")
    search_fields = ("title", "category", "user__username")


@admin.register(Budget)
class BudgetAdmin(admin.ModelAdmin):
    list_display = ("category", "user", "amount", "month", "year")
    list_filter = ("month", "year")


@admin.register(SavingsGoal)
class SavingsGoalAdmin(admin.ModelAdmin):
    list_display = ("name", "user", "target_amount", "saved_amount", "target_date")


@admin.register(BankAccount)
class BankAccountAdmin(admin.ModelAdmin):
    list_display = ("name", "bank_name", "user", "account_number", "opening_balance")
    search_fields = ("name", "bank_name", "user__username")


@admin.register(BankTransfer)
class BankTransferAdmin(admin.ModelAdmin):
    list_display = ("date", "user", "source_account", "destination_account", "amount")
    date_hierarchy = "date"
    search_fields = (
        "user__username",
        "source_account__name",
        "destination_account__name",
        "note",
    )


@admin.register(BankReconciliation)
class BankReconciliationAdmin(admin.ModelAdmin):
    list_display = (
        "date",
        "bank_account",
        "user",
        "system_balance",
        "statement_balance",
        "difference",
    )
    date_hierarchy = "date"
    search_fields = ("bank_account__name", "user__username", "note")


@admin.register(LogEntry)
class LogEntryAdmin(admin.ModelAdmin):
    list_display = ("action_time", "user", "content_type", "object_repr", "action_flag")
    list_filter = ("action_flag", "content_type")
    search_fields = ("user__username", "object_repr", "change_message")
    readonly_fields = tuple(field.name for field in LogEntry._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
