from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone


class Category(models.Model):
    class Type(models.TextChoices):
        INCOME = "income", "Thu nhập"
        EXPENSE = "expense", "Chi tiêu"
        BOTH = "both", "Thu và chi"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="transaction_categories"
    )
    name = models.CharField("tên danh mục", max_length=60)
    type = models.CharField("áp dụng cho", max_length=10, choices=Type.choices, default=Type.EXPENSE)
    icon = models.CharField("biểu tượng", max_length=8, default="•")
    color = models.CharField("màu sắc", max_length=7, default="#16845f")
    created_at = models.DateTimeField("ngày tạo", auto_now_add=True)

    class Meta:
        ordering = ["type", "name"]
        constraints = [
            models.UniqueConstraint(fields=["user", "name", "type"], name="unique_category_name_type")
        ]
        verbose_name = "danh mục"
        verbose_name_plural = "danh mục"

    def __str__(self):
        return self.name


class BankAccount(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="bank_accounts"
    )
    name = models.CharField("tên tài khoản", max_length=80)
    bank_name = models.CharField("ngân hàng", max_length=80)
    account_number = models.CharField("số tài khoản", max_length=34, blank=True)
    opening_balance = models.DecimalField(
        "số dư ban đầu", max_digits=14, decimal_places=0, default=0,
        validators=[MinValueValidator(0)],
    )
    created_at = models.DateTimeField("ngày tạo", auto_now_add=True)

    class Meta:
        ordering = ["bank_name", "name"]
        verbose_name = "tài khoản ngân hàng"
        verbose_name_plural = "tài khoản ngân hàng"

    def __str__(self):
        return f"{self.name} - {self.bank_name}"


class BankTransfer(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="bank_transfers"
    )
    source_account = models.ForeignKey(
        BankAccount,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="outgoing_transfers",
        verbose_name="tài khoản chuyển",
    )
    destination_account = models.ForeignKey(
        BankAccount,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="incoming_transfers",
        verbose_name="tài khoản nhận",
    )
    amount = models.DecimalField(
        "số tiền", max_digits=14, decimal_places=0, validators=[MinValueValidator(1)]
    )
    date = models.DateField("ngày chuyển", default=timezone.localdate)
    note = models.TextField("ghi chú", blank=True)
    created_at = models.DateTimeField("ngày tạo", auto_now_add=True)

    class Meta:
        ordering = ["-date", "-created_at"]
        verbose_name = "chuyển khoản nội bộ"
        verbose_name_plural = "chuyển khoản nội bộ"

    def clean(self):
        if (
            self.source_account_id
            and self.destination_account_id
            and self.source_account_id == self.destination_account_id
        ):
            raise ValidationError({"destination_account": "Tài khoản nhận phải khác tài khoản chuyển."})

    def __str__(self):
        return f"{self.source_account} → {self.destination_account} ({self.amount:,.0f} đ)"


class BankReconciliation(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="bank_reconciliations"
    )
    bank_account = models.ForeignKey(
        BankAccount,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reconciliations",
        verbose_name="tài khoản ngân hàng",
    )
    system_balance = models.DecimalField("số dư trước đối soát", max_digits=14, decimal_places=0)
    statement_balance = models.DecimalField("số dư theo sao kê", max_digits=14, decimal_places=0)
    difference = models.DecimalField("chênh lệch", max_digits=14, decimal_places=0)
    date = models.DateField("ngày đối soát", default=timezone.localdate)
    note = models.TextField("lý do", blank=True)
    created_at = models.DateTimeField("ngày tạo", auto_now_add=True)

    class Meta:
        ordering = ["-date", "-created_at"]
        verbose_name = "đối soát tài khoản"
        verbose_name_plural = "đối soát tài khoản"

    def __str__(self):
        return f"{self.bank_account} - {self.date}"


class Transaction(models.Model):
    class Type(models.TextChoices):
        INCOME = "income", "Thu nhập"
        EXPENSE = "expense", "Chi tiêu"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="transactions"
    )
    bank_account = models.ForeignKey(
        BankAccount,
        on_delete=models.SET_NULL,
        related_name="transactions",
        null=True,
        blank=True,
        verbose_name="tài khoản ngân hàng",
    )
    type = models.CharField("loại", max_length=10, choices=Type.choices)
    title = models.CharField("nội dung", max_length=120)
    category = models.CharField("danh mục", max_length=60, blank=True)
    amount = models.DecimalField(
        "số tiền", max_digits=14, decimal_places=0, validators=[MinValueValidator(1)]
    )
    date = models.DateField("ngày giao dịch", default=timezone.localdate)
    note = models.TextField("ghi chú", blank=True)
    created_at = models.DateTimeField("ngày tạo", auto_now_add=True)

    class Meta:
        ordering = ["-date", "-created_at"]
        verbose_name = "giao dịch"
        verbose_name_plural = "giao dịch"

    def __str__(self):
        return f"{self.title} - {self.amount:,.0f} đ"


class Budget(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="budgets"
    )
    category = models.CharField("danh mục", max_length=60)
    amount = models.DecimalField(
        "ngân sách", max_digits=14, decimal_places=0, validators=[MinValueValidator(1)]
    )
    month = models.PositiveSmallIntegerField(
        "tháng", validators=[MinValueValidator(1), MaxValueValidator(12)]
    )
    year = models.PositiveSmallIntegerField(
        "năm", validators=[MinValueValidator(2000), MaxValueValidator(2100)]
    )

    class Meta:
        ordering = ["year", "month", "category"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "category", "month", "year"], name="unique_user_budget_period"
            )
        ]
        verbose_name = "ngân sách"
        verbose_name_plural = "ngân sách"

    def __str__(self):
        return f"{self.category} ({self.month}/{self.year})"


class SavingsGoal(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="savings_goals"
    )
    name = models.CharField("mục tiêu", max_length=120)
    target_amount = models.DecimalField(
        "số tiền mục tiêu", max_digits=14, decimal_places=0,
        validators=[MinValueValidator(1)],
    )
    saved_amount = models.DecimalField(
        "đã tiết kiệm", max_digits=14, decimal_places=0, default=0,
        validators=[MinValueValidator(0)],
    )
    target_date = models.DateField("ngày mục tiêu", null=True, blank=True)
    created_at = models.DateTimeField("ngày tạo", auto_now_add=True)

    class Meta:
        ordering = ["target_date", "name"]
        verbose_name = "mục tiêu tiết kiệm"
        verbose_name_plural = "mục tiêu tiết kiệm"

    @property
    def progress_percent(self):
        if not self.target_amount:
            return 0
        return min(100, int(self.saved_amount * 100 / self.target_amount))

    def __str__(self):
        return self.name
