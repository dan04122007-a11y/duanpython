from django import forms
from django.contrib.auth.forms import PasswordChangeForm, UserCreationForm
from django.contrib.auth.models import User
from django.core.validators import RegexValidator

from .models import (
    BankAccount,
    BankReconciliation,
    BankTransfer,
    Budget,
    Category,
    SavingsGoal,
    Transaction,
)


class RegisterForm(UserCreationForm):
    email = forms.EmailField(label="Email", required=False)

    class Meta:
        model = User
        fields = ("username", "email", "password1", "password2")
        labels = {"username": "Tên đăng nhập"}


class TransactionForm(forms.ModelForm):
    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["bank_account"].queryset = (
            BankAccount.objects.filter(user=user) if user is not None else BankAccount.objects.none()
        )
        self.fields["bank_account"].required = False
        self.fields["bank_account"].empty_label = "Không liên kết tài khoản"
        self.fields["bank_account"].help_text = "Số dư tài khoản được tính lại theo các giao dịch đã liên kết."
        existing_category = self.instance.category if self.instance.pk else ""
        choices = [("", "Chọn danh mục")]
        if user is not None:
            categories = Category.objects.filter(user=user)
            choices.extend((category.name, f"{category.icon}  {category.name}") for category in categories)
        if existing_category and existing_category not in [value for value, _ in choices]:
            choices.append((existing_category, existing_category))
        self.fields["category"].choices = choices
        self.fields["category"].required = False

    class Meta:
        model = Transaction
        fields = ("type", "title", "category", "bank_account", "amount", "date", "note")
        widgets = {
            "date": forms.DateInput(attrs={"type": "date"}),
            "note": forms.Textarea(attrs={"rows": 3}),
        }


class BankAccountForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields.pop("opening_balance")

    class Meta:
        model = BankAccount
        fields = ("name", "bank_name", "account_number", "opening_balance")
        labels = {
            "name": "Tên tài khoản",
            "bank_name": "Ngân hàng",
            "account_number": "Số tài khoản (không bắt buộc)",
            "opening_balance": "Số dư ban đầu",
        }
        help_texts = {
            "account_number": "Chỉ hiển thị 4 số cuối. Không nhập mã PIN hoặc mật khẩu ngân hàng.",
            "opening_balance": "Số dư tại thời điểm bắt đầu theo dõi. Mọi điều chỉnh sau đó cần được đối soát.",
        }


class BankTransferForm(forms.ModelForm):
    class Meta:
        model = BankTransfer
        fields = ("source_account", "destination_account", "amount", "date", "note")
        labels = {
            "source_account": "Tài khoản chuyển",
            "destination_account": "Tài khoản nhận",
            "amount": "Số tiền chuyển",
            "date": "Ngày chuyển",
            "note": "Ghi chú",
        }
        widgets = {
            "date": forms.DateInput(attrs={"type": "date"}),
            "note": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        accounts = BankAccount.objects.filter(user=user) if user is not None else BankAccount.objects.none()
        self.fields["source_account"].queryset = accounts
        self.fields["destination_account"].queryset = accounts

    def clean(self):
        cleaned_data = super().clean()
        source = cleaned_data.get("source_account")
        destination = cleaned_data.get("destination_account")
        if source and destination and source.pk == destination.pk:
            self.add_error("destination_account", "Tài khoản nhận phải khác tài khoản chuyển.")
        return cleaned_data


class BankReconciliationForm(forms.ModelForm):
    class Meta:
        model = BankReconciliation
        fields = ("bank_account", "statement_balance", "date", "note")
        labels = {
            "bank_account": "Tài khoản ngân hàng",
            "statement_balance": "Số dư theo sao kê",
            "date": "Ngày đối soát",
            "note": "Lý do chênh lệch",
        }
        widgets = {
            "date": forms.DateInput(attrs={"type": "date"}),
            "note": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["bank_account"].queryset = (
            BankAccount.objects.filter(user=user) if user is not None else BankAccount.objects.none()
        )
        self.fields["note"].required = True
        self.fields["note"].help_text = "Ghi rõ lý do chênh lệch để lưu lại lịch sử đối soát."


class CategoryForm(forms.ModelForm):
    color = forms.CharField(
        label="Màu sắc",
        validators=[RegexValidator(r"^#[0-9a-fA-F]{6}$", "Nhập mã màu dạng #RRGGBB.")],
        widget=forms.TextInput(attrs={"type": "color"}),
    )

    class Meta:
        model = Category
        fields = ("name", "type", "icon", "color")
        labels = {"name": "Tên danh mục", "type": "Áp dụng cho", "icon": "Biểu tượng"}
        widgets = {"icon": forms.TextInput(attrs={"maxlength": 8, "placeholder": "🍜"})}

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned_data = super().clean()
        name = cleaned_data.get("name")
        category_type = cleaned_data.get("type")
        if self.user is not None and name and category_type:
            existing = Category.objects.filter(
                user=self.user, name__iexact=name, type=category_type
            )
            if self.instance.pk:
                existing = existing.exclude(pk=self.instance.pk)
            if existing.exists():
                self.add_error("name", "Bạn đã có danh mục cùng tên cho loại này.")
        return cleaned_data


class BudgetForm(forms.ModelForm):
    class Meta:
        model = Budget
        fields = ("category", "amount", "month", "year")
        widgets = {
            "month": forms.NumberInput(attrs={"min": 1, "max": 12}),
            "year": forms.NumberInput(attrs={"min": 2000, "max": 2100}),
        }


class SavingsGoalForm(forms.ModelForm):
    class Meta:
        model = SavingsGoal
        fields = ("name", "target_amount", "saved_amount", "target_date")
        widgets = {"target_date": forms.DateInput(attrs={"type": "date"})}


class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ("first_name", "last_name", "email")
        labels = {"first_name": "Tên", "last_name": "Họ", "email": "Email"}


class AccountPasswordChangeForm(PasswordChangeForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["old_password"].label = "Mật khẩu hiện tại"
        self.fields["new_password1"].label = "Mật khẩu mới"
        self.fields["new_password2"].label = "Nhập lại mật khẩu mới"
