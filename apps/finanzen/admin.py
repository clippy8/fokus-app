from django.contrib import admin

from .models import DepotPosition, FinanceEntry


@admin.register(FinanceEntry)
class FinanceEntryAdmin(admin.ModelAdmin):
    list_display = ("user", "timestamp", "name", "tag", "category", "amount")
    list_filter = ("user", "category")


@admin.register(DepotPosition)
class DepotPositionAdmin(admin.ModelAdmin):
    list_display = ("user", "wkn", "name", "quantity", "price", "price_at")
    list_filter = ("user",)
