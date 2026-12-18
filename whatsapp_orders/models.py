import uuid

from django.db import models


def generate_order_ref():
    """Return a unique reference in the format WA-XXXXXXXX (8 uppercase hex chars)."""
    return 'WA-' + uuid.uuid4().hex[:8].upper()


class WhatsAppOrder(models.Model):
    """
    A pending WhatsApp order.

    Created in the background after the customer is redirected to WhatsApp.
    This is NOT a confirmed sale.  The business reviews these records in
    Django Admin and manually updates the status after payment is received.

    The order reference is included in the WhatsApp message so the business
    can match the conversation to this record.
    """

    # Mirrors the tuple-based choices pattern used by the existing orders app.
    STATUS_PENDING   = 'PENDING'
    STATUS_PAID      = 'PAID'
    STATUS_CANCELLED = 'CANCELLED'

    STATUS_CHOICES = [
        (STATUS_PENDING,   'Pending — awaiting WhatsApp payment'),
        (STATUS_PAID,      'Paid — payment confirmed by staff'),
        (STATUS_CANCELLED, 'Cancelled'),
    ]

    DELIVERY_STANDARD = 'standard'
    DELIVERY_EXPRESS  = 'express'
    DELIVERY_PICKUP   = 'pickup'

    DELIVERY_CHOICES = [
        (DELIVERY_STANDARD, 'Lagos State (1–2 Days)'),
        (DELIVERY_EXPRESS,  'Express Delivery'),
        (DELIVERY_PICKUP,   'Store Pickup'),
    ]

    order_reference = models.CharField(
        max_length=40,
        unique=True,
        default=generate_order_ref,
    )
    delivery_method = models.CharField(
        max_length=20,
        choices=DELIVERY_CHOICES,
        default=DELIVERY_STANDARD,
    )
    total_amount = models.DecimalField(max_digits=12, decimal_places=2)
    status       = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_PENDING,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering            = ['-created_at']
        verbose_name        = 'WhatsApp Order'
        verbose_name_plural = 'WhatsApp Orders'

    def __str__(self):
        return f'{self.order_reference} — {self.get_status_display()}'


class WhatsAppOrderItem(models.Model):
    """One line item inside a WhatsAppOrder."""

    order        = models.ForeignKey(WhatsAppOrder, on_delete=models.CASCADE, related_name='items')
    product_slug = models.CharField(max_length=255)
    variant_id   = models.IntegerField(null=True, blank=True)
    name         = models.CharField(max_length=300)
    variant      = models.CharField(max_length=100, blank=True, default='')
    price        = models.DecimalField(max_digits=12, decimal_places=2)
    quantity     = models.PositiveSmallIntegerField(default=1)
    line_total   = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        verbose_name        = 'Order Item'
        verbose_name_plural = 'Order Items'

    def __str__(self):
        return f'{self.name} × {self.quantity}'
