"""Consultation des ventes par le support. Rien n'y est modifiable à la main."""
from django.contrib import admin

from payments.admin import ReadOnlyAdmin, ReadOnlyInline

from .models import Ledger, Notification, Order, OrderTicket


class OrderTicketInline(ReadOnlyInline):
    model = OrderTicket
    fields = ("ticket", "created_at", "released_at")
    readonly_fields = fields


@admin.register(Order)
class OrderAdmin(ReadOnlyAdmin):
    list_display = ("public_ref", "zone_name", "plan_name", "price", "currency", "network", "customer_phone", "status", "created_at")
    list_filter = ("status", "network", "country_code")
    search_fields = ("public_ref", "customer_phone", "owner_email", "zone_name")
    date_hierarchy = "created_at"
    inlines = [OrderTicketInline]


@admin.register(Ledger)
class LedgerAdmin(ReadOnlyAdmin):
    list_display = ("order_ref", "owner_email", "zone_name", "price", "platform_share", "owner_share", "currency", "network", "created_at")
    list_filter = ("currency", "network", "country_code")
    search_fields = ("order_ref", "owner_email", "payment_ref", "code")
    date_hierarchy = "created_at"


@admin.register(Notification)
class NotificationAdmin(ReadOnlyAdmin):
    list_display = ("owner", "type", "is_read", "created_at")
    list_filter = ("type", "is_read")
    search_fields = ("owner__email", "message")
