import logging

from django.db import IntegrityError, transaction
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from .models import WhatsAppOrder, WhatsAppOrderItem, generate_order_ref
from .serializers import WhatsAppOrderSerializer, WhatsAppOrderOutputSerializer

logger = logging.getLogger(__name__)


class WhatsAppOrderThrottle(AnonRateThrottle):
    """
    Limits unauthenticated order submissions to 20 per hour per IP address.

    The rate is configured in settings.REST_FRAMEWORK['DEFAULT_THROTTLE_RATES']:
        'whatsapp_order': '20/hour'

    Adjust there to change the limit without touching this file.
    """
    scope = 'whatsapp_order'


class RecordWhatsAppOrderView(APIView):
    """
    POST /api/whatsapp-orders/

    Records a pending WhatsApp order after the customer has been redirected
    to WhatsApp.  This endpoint is called in the background by the static
    storefront's tryRecordOrder() function — the customer is already in
    WhatsApp before this request is sent.

    The endpoint is intentionally unauthenticated so guest customers
    can submit without logging in.

    The order is saved with status PENDING.  Staff must manually review and
    update the status in Django Admin after payment is received.

    This endpoint must NOT be interpreted as confirming payment or delivery.

    Request body:
        {
            "order_reference": "WA-20261113",   // optional — generated if absent
            "delivery_method": "standard",
            "total_amount":    "17500.00",
            "items": [
                {
                    "product_slug": "classic-oxford-shoes",
                    "variant_id":   7,
                    "name":         "Classic Oxford Shoes",
                    "variant":      "Size 42",
                    "price":        "7500.00",
                    "quantity":     1,
                    "line_total":   "7500.00"
                }
            ]
        }

    Response 201:
        { "order_reference": "...", "status": "PENDING", "items": [...], ... }

    Response 400: validation error details.
    Response 429: rate limit exceeded.
    Response 500: safe generic message — no internal details exposed.
    """

    authentication_classes = []
    permission_classes     = [AllowAny]
    throttle_classes       = [WhatsAppOrderThrottle]

    def post(self, request):
        serializer = WhatsAppOrderSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        order = self._create_order(serializer.validated_data)
        if order is None:
            return Response(
                {'error': 'Could not record your order. Please try again.'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        output = WhatsAppOrderOutputSerializer(order)
        return Response(output.data, status=status.HTTP_201_CREATED)

    def _create_order(self, validated_data):
        """
        Create the order and all items in one atomic transaction.

        Retries exactly once if a unique-constraint collision occurs on
        order_reference.  Any other IntegrityError is logged and returns None
        without retrying, to avoid masking real data problems.

        Returns the saved WhatsAppOrder on success, or None on failure.
        """
        try:
            return self._save(validated_data)
        except IntegrityError as exc:
            if not _is_ref_collision(exc):
                logger.error(
                    'Non-ref IntegrityError saving WhatsApp order: %s', exc
                )
                return None
            logger.warning(
                "Duplicate order_reference '%s' — retrying with a new one.",
                validated_data.get('order_reference', '?'),
            )

        # Retry with a freshly generated reference.
        # Build a new dict rather than mutating validated_data.
        retry_data = {**validated_data, 'order_reference': generate_order_ref()}
        try:
            return self._save(retry_data)
        except IntegrityError as exc:
            logger.error(
                "IntegrityError on WhatsApp order retry (ref '%s'): %s",
                retry_data.get('order_reference', '?'), exc,
            )
            return None

    @staticmethod
    def _save(data):
        """
        Insert the order header and all line items in one atomic block.

        data is never mutated — items are read with data['items'], not pop().
        If bulk_create() raises for any reason, transaction.atomic() rolls
        back the header row so no orphan records are left.

        Raises IntegrityError — propagated to _create_order for classification.
        """
        items_data    = data['items']
        header_fields = {k: v for k, v in data.items() if k != 'items'}

        with transaction.atomic():
            order = WhatsAppOrder.objects.create(**header_fields)
            WhatsAppOrderItem.objects.bulk_create([
                WhatsAppOrderItem(order=order, **item)
                for item in items_data
            ])

        return order


def _is_ref_collision(exc):
    """
    Return True only when exc is a uniqueness violation on order_reference.

    Checks the exception string for 'order_reference' to distinguish this
    from other integrity errors (item constraints, FK violations, etc.).
    The column name is stable — it is set by our own migration.
    """
    return 'order_reference' in str(exc)
