from django.contrib import admin

from .models import AccountBalance, DepotPosition, FinanceEntry


@admin.register(FinanceEntry)
class FinanceEntryAdmin(admin.ModelAdmin):
    list_display = ("user", "timestamp", "name", "tag", "account", "category", "amount")
    list_filter = ("user", "account", "category")


@admin.register(AccountBalance)
class AccountBalanceAdmin(admin.ModelAdmin):
    list_display = ("user", "account", "name", "number", "balance", "balance_at")
    list_filter = ("user", "account")


@admin.register(DepotPosition)
class DepotPositionAdmin(admin.ModelAdmin):
    list_display = ("user", "wkn", "name", "quantity", "price", "price_at")
    list_filter = ("user",)
