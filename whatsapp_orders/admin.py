from django.contrib import admin

from .models import WhatsAppOrder, WhatsAppOrderItem


class WhatsAppOrderItemInline(admin.TabularInline):
    model       = WhatsAppOrderItem
    extra       = 0
    fields      = ['name', 'variant', 'price', 'quantity', 'line_total']
    readonly_fields = ['name', 'variant', 'price', 'quantity', 'line_total']
    can_delete  = False


@admin.register(WhatsAppOrder)
class WhatsAppOrderAdmin(admin.ModelAdmin):
    list_display    = ['order_reference', 'total_amount', 'delivery_method', 'status', 'created_at']
    list_filter     = ['status', 'delivery_method', 'created_at']
    search_fields   = ['order_reference']
    readonly_fields = ['order_reference', 'created_at', 'updated_at']
    ordering        = ['-created_at']
    inlines         = [WhatsAppOrderItemInline]
