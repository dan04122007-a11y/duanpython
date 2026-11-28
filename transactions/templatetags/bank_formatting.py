from decimal import Decimal

from django import template


register = template.Library()


@register.filter
def vnd(value):
    return f"{Decimal(value):,.0f}".replace(",", ".")
