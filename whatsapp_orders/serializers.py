from decimal import Decimal

from rest_framework import serializers

from .models import WhatsAppOrder, WhatsAppOrderItem, generate_order_ref


class WhatsAppOrderItemSerializer(serializers.Serializer):
    """
    Input shape for a single cart line item.

    Validation:
      price, quantity, and line_total are required.
      line_total is verified to equal price × quantity (±₦0.01 tolerance).
    """
    product_slug = serializers.CharField(max_length=255)
    variant_id   = serializers.IntegerField(required=False, allow_null=True)
    name         = serializers.CharField(max_length=300)
    variant      = serializers.CharField(max_length=100, default='', allow_blank=True)
    price        = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal('0.01'))
    quantity     = serializers.IntegerField(min_value=1, max_value=999)
    line_total   = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal('0.01'))

    def validate(self, data):
        """Verify line_total == price × quantity within ₦0.01 tolerance."""
        expected  = (data['price'] * data['quantity']).quantize(Decimal('0.01'))
        submitted = data['line_total'].quantize(Decimal('0.01'))

        if abs(expected - submitted) > Decimal('0.01'):
            raise serializers.ValidationError(
                f"line_total {submitted} does not match price {data['price']} "
                f"× quantity {data['quantity']} = {expected}."
            )

        # Normalise to the computed value to remove any rounding discrepancy.
        data['line_total'] = expected
        return data


class WhatsAppOrderSerializer(serializers.Serializer):
    """
    Input from the static storefront frontend.

    order_reference is optional.  The frontend generates one and sends it.
    If it is absent or already taken, a fresh one is generated here.

    total_amount is cross-checked against the sum of item line_totals plus
    the maximum possible delivery fee (₦5,000 for express).  Totals outside
    this range are rejected.

    CATALOGUE PRICE NOTE
    --------------------
    Submitted prices are not verified against ProductVariant.price here
    because the whatsapp_orders app intentionally does not import the
    products app.  Staff should cross-check the WhatsApp message against
    Django Admin before confirming and fulfilling any order.

    When catalogue validation is needed, query:
        from products.models import ProductVariant
        variant = ProductVariant.objects.get(id=item_data['variant_id'])
        # Field name on the model is 'available' (not 'is_available').
        if not variant.available:
            raise serializers.ValidationError(...)
        if Decimal(str(item_data['price'])) != variant.price:
            raise serializers.ValidationError(...)
    """

    _MAX_DELIVERY_FEE = Decimal('5000')

    order_reference = serializers.CharField(max_length=40, required=False, allow_blank=True)
    delivery_method = serializers.ChoiceField(
        choices=[WhatsAppOrder.DELIVERY_STANDARD, WhatsAppOrder.DELIVERY_EXPRESS, WhatsAppOrder.DELIVERY_PICKUP],
        default=WhatsAppOrder.DELIVERY_STANDARD,
    )
    total_amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal('0.01'))
    items        = WhatsAppOrderItemSerializer(many=True, min_length=1)

    def validate_order_reference(self, value):
        """Generate a fresh reference if the submitted one is absent or already taken."""
        if not value:
            return generate_order_ref()
        if WhatsAppOrder.objects.filter(order_reference=value).exists():
            return generate_order_ref()
        return value

    def validate(self, data):
        """
        Cross-check total_amount against the sum of validated line_totals.
        Allows up to _MAX_DELIVERY_FEE on top of the item sum.
        """
        item_sum = sum(item['line_total'] for item in data.get('items', []))
        claimed  = data.get('total_amount', Decimal('0'))

        if claimed < item_sum - Decimal('1'):
            raise serializers.ValidationError(
                f"total_amount ({claimed}) is less than the sum of line totals ({item_sum})."
            )

        if claimed > item_sum + self._MAX_DELIVERY_FEE:
            raise serializers.ValidationError(
                f"total_amount ({claimed}) exceeds the item sum ({item_sum}) "
                f"by more than the maximum delivery fee ({self._MAX_DELIVERY_FEE})."
            )

        return data


class WhatsAppOrderItemOutputSerializer(serializers.ModelSerializer):
    class Meta:
        model  = WhatsAppOrderItem
        fields = ['name', 'variant', 'price', 'quantity', 'line_total']


class WhatsAppOrderOutputSerializer(serializers.ModelSerializer):
    items = WhatsAppOrderItemOutputSerializer(many=True, read_only=True)

    class Meta:
        model  = WhatsAppOrder
        fields = ['order_reference', 'delivery_method', 'total_amount', 'status', 'created_at', 'items']
