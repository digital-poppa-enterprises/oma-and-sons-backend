from decimal import Decimal
from unittest.mock import patch

from django.db import IntegrityError
from django.test import TestCase
from rest_framework.test import APIClient

from whatsapp_orders.models import WhatsAppOrder, WhatsAppOrderItem
from whatsapp_orders.views import RecordWhatsAppOrderView, _is_ref_collision
from whatsapp_orders.serializers import WhatsAppOrderSerializer

URL = '/api/whatsapp-orders/'


def _two_item_payload(**overrides):
    base = {
        'order_reference': 'WA-TEST0001',
        'delivery_method': 'standard',
        'total_amount': '17500.00',
        'items': [
            {
                'product_slug': 'classic-oxford-shoes',
                'variant_id': 7,
                'name': 'Classic Oxford Shoes',
                'variant': 'Size 42',
                'price': '7500.00',
                'quantity': 1,
                'line_total': '7500.00',
            },
            {
                'product_slug': 'premium-leather-tote',
                'variant_id': None,
                'name': 'Premium Leather Tote',
                'variant': '',
                'price': '10000.00',
                'quantity': 1,
                'line_total': '10000.00',
            },
        ],
    }
    base.update(overrides)
    return base


def _validated_data_for(payload):
    serializer = WhatsAppOrderSerializer(data=payload)
    if not serializer.is_valid():
        raise AssertionError(f'Serializer rejected payload: {serializer.errors}')
    return serializer.validated_data


class NormalOrderCreationTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_returns_201_with_expected_fields(self):
        response = self.client.post(URL, _two_item_payload(), format='json')
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertIn('order_reference', data)
        self.assertIn('status', data)
        self.assertIn('items', data)
        self.assertEqual(data['status'], 'PENDING')

    def test_order_header_saved_correctly(self):
        self.client.post(URL, _two_item_payload(), format='json')
        self.assertEqual(WhatsAppOrder.objects.count(), 1)
        order = WhatsAppOrder.objects.get()
        self.assertEqual(order.order_reference, 'WA-TEST0001')
        self.assertEqual(order.delivery_method, 'standard')
        self.assertEqual(order.total_amount, Decimal('17500.00'))
        self.assertEqual(order.status, 'PENDING')

    def test_all_line_items_saved_correctly(self):
        self.client.post(URL, _two_item_payload(), format='json')
        order = WhatsAppOrder.objects.get()
        items = list(order.items.order_by('product_slug'))
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0].product_slug, 'classic-oxford-shoes')
        self.assertEqual(items[0].price, Decimal('7500.00'))
        self.assertEqual(items[0].quantity, 1)
        self.assertEqual(items[0].line_total, Decimal('7500.00'))
        self.assertEqual(items[1].product_slug, 'premium-leather-tote')

    def test_order_status_is_pending_not_paid(self):
        self.client.post(URL, _two_item_payload(), format='json')
        order = WhatsAppOrder.objects.get()
        self.assertEqual(order.status, WhatsAppOrder.STATUS_PENDING)
        self.assertNotEqual(order.status, WhatsAppOrder.STATUS_PAID)

    def test_three_item_order_all_saved(self):
        payload = _two_item_payload(
            order_reference='WA-TEST0002',
            total_amount='22500.00',
            items=[
                {'product_slug': 's1', 'variant_id': 1, 'name': 'Shoe 1',
                 'variant': '40', 'price': '5000.00', 'quantity': 1, 'line_total': '5000.00'},
                {'product_slug': 's2', 'variant_id': 2, 'name': 'Shoe 2',
                 'variant': '41', 'price': '7500.00', 'quantity': 1, 'line_total': '7500.00'},
                {'product_slug': 'b1', 'variant_id': None, 'name': 'Bag 1',
                 'variant': '', 'price': '10000.00', 'quantity': 1, 'line_total': '10000.00'},
            ],
        )
        response = self.client.post(URL, payload, format='json')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(WhatsAppOrder.objects.get().items.count(), 3)


class IntegrityErrorRetryTests(TestCase):
    """
    Exercises the ACTUAL retry path in RecordWhatsAppOrderView._create_order().

    The API path cannot reach this branch directly: WhatsAppOrderSerializer.
    validate_order_reference() swaps in a fresh reference before the view
    attempts its insert.  To test the real database collision, we call
    _save() / _create_order() directly with validated_data whose reference
    already exists, bypassing the serializer's pre-check.
    """

    def _make_validated_data(self, ref='WA-RACE0001'):
        """
        Build validated_data that STILL contains the given (already-existing)
        reference, bypassing WhatsAppOrderSerializer.validate_order_reference().

        validate_order_reference() runs during is_valid() and silently swaps
        any duplicate reference for a fresh one — that is the correct behaviour
        for the real API path.  To test the actual database collision this
        swap must be undone afterwards, forcing validated_data back to the
        colliding reference, exactly as a genuine race condition would:
        two requests pass the (now-unique) pre-check simultaneously, and the
        database itself is what rejects the second insert.
        """
        validated_data = _validated_data_for(_two_item_payload(order_reference=ref))
        validated_data['order_reference'] = ref  # force the real collision
        return validated_data

    def test_first_insert_raises_integrity_error_on_real_collision(self):
        WhatsAppOrder.objects.create(
            order_reference='WA-RACE0001',
            delivery_method='standard',
            total_amount=Decimal('100.00'),
        )
        validated_data = self._make_validated_data('WA-RACE0001')

        with self.assertRaises(IntegrityError):
            RecordWhatsAppOrderView._save(validated_data)

    def test_retry_creates_order_with_new_reference(self):
        WhatsAppOrder.objects.create(
            order_reference='WA-RACE0001',
            delivery_method='standard',
            total_amount=Decimal('100.00'),
        )
        validated_data = self._make_validated_data('WA-RACE0001')

        view  = RecordWhatsAppOrderView()
        order = view._create_order(validated_data)

        self.assertIsNotNone(order, '_create_order returned None — retry failed')
        self.assertNotEqual(order.order_reference, 'WA-RACE0001')

    def test_all_line_items_survive_the_retry(self):
        """
        Proves validated_data is not mutated: if items were consumed during
        the first failed insert, the retry would produce an order with 0 items.
        """
        WhatsAppOrder.objects.create(
            order_reference='WA-RACE0001',
            delivery_method='standard',
            total_amount=Decimal('100.00'),
        )
        validated_data = self._make_validated_data('WA-RACE0001')

        view  = RecordWhatsAppOrderView()
        order = view._create_order(validated_data)

        self.assertIsNotNone(order)
        self.assertEqual(order.items.count(), 2)

    def test_retried_order_status_is_pending(self):
        WhatsAppOrder.objects.create(
            order_reference='WA-RACE0001',
            delivery_method='standard',
            total_amount=Decimal('100.00'),
        )
        validated_data = self._make_validated_data('WA-RACE0001')

        view  = RecordWhatsAppOrderView()
        order = view._create_order(validated_data)

        self.assertIsNotNone(order)
        self.assertEqual(order.status, 'PENDING')

    def test_exactly_one_new_order_after_collision(self):
        WhatsAppOrder.objects.create(
            order_reference='WA-RACE0001',
            delivery_method='standard',
            total_amount=Decimal('100.00'),
        )
        validated_data = self._make_validated_data('WA-RACE0001')

        view = RecordWhatsAppOrderView()
        view._create_order(validated_data)

        self.assertEqual(WhatsAppOrder.objects.count(), 2)
        orders_with_items = [o for o in WhatsAppOrder.objects.all() if o.items.count() > 0]
        self.assertEqual(len(orders_with_items), 1)


class ItemCreationRollbackTests(TestCase):
    """
    Verifies the real transaction.atomic() block rolls back the order
    header when bulk_create() fails on a non-reference constraint.

    Only WhatsAppOrderItem.objects.bulk_create is patched.  WhatsAppOrder.
    objects.create() runs for real, inside the real atomic block.
    """

    def setUp(self):
        self.client = APIClient()

    def test_failed_bulk_create_rolls_back_order_header(self):
        non_ref_error = IntegrityError(
            'whatsapp_orders_whatsapporderitem.variant_id NOT NULL constraint failed'
        )

        with patch.object(
            WhatsAppOrderItem.objects.__class__,
            'bulk_create',
            side_effect=non_ref_error,
        ):
            response = self.client.post(URL, _two_item_payload(), format='json')

        self.assertEqual(response.status_code, 500)
        self.assertEqual(WhatsAppOrder.objects.count(), 0)

    def test_no_order_items_remain_after_rollback(self):
        non_ref_error = IntegrityError(
            'whatsapp_orders_whatsapporderitem.variant_id NOT NULL constraint failed'
        )

        with patch.object(
            WhatsAppOrderItem.objects.__class__,
            'bulk_create',
            side_effect=non_ref_error,
        ):
            self.client.post(URL, _two_item_payload(), format='json')

        self.assertEqual(WhatsAppOrderItem.objects.count(), 0)

    def test_rollback_response_does_not_expose_internals(self):
        non_ref_error = IntegrityError(
            'whatsapp_orders_whatsapporderitem.variant_id NOT NULL constraint failed'
        )

        with patch.object(
            WhatsAppOrderItem.objects.__class__,
            'bulk_create',
            side_effect=non_ref_error,
        ):
            response = self.client.post(URL, _two_item_payload(), format='json')

        body = response.json()
        self.assertIn('error', body)
        self.assertNotIn('constraint', str(body).lower())
        self.assertNotIn('traceback', str(body).lower())


class NonReferenceIntegrityErrorTests(TestCase):
    """
    Proves _is_ref_collision() correctly classifies errors, and that a
    non-reference IntegrityError is never retried.
    """

    def setUp(self):
        self.client = APIClient()

    def test_non_ref_error_does_not_trigger_retry(self):
        call_count    = {'n': 0}
        non_ref_error = IntegrityError('some_other_column UNIQUE constraint failed')

        def counting_save(data):
            call_count['n'] += 1
            raise non_ref_error

        with patch.object(RecordWhatsAppOrderView, '_save', staticmethod(counting_save)):
            response = self.client.post(URL, _two_item_payload(), format='json')

        self.assertEqual(response.status_code, 500)
        self.assertEqual(call_count['n'], 1)

    def test_non_ref_error_creates_no_records(self):
        non_ref_error = IntegrityError('some_other_column UNIQUE constraint failed')

        def failing_save(data):
            raise non_ref_error

        with patch.object(RecordWhatsAppOrderView, '_save', staticmethod(failing_save)):
            self.client.post(URL, _two_item_payload(), format='json')

        self.assertEqual(WhatsAppOrder.objects.count(), 0)

    def test_is_ref_collision_true_for_reference_errors(self):
        ref_error = IntegrityError(
            'UNIQUE constraint failed: whatsapp_orders_whatsapporder.order_reference'
        )
        self.assertTrue(_is_ref_collision(ref_error))

    def test_is_ref_collision_false_for_other_errors(self):
        other_error = IntegrityError('NOT NULL constraint failed: variant_id')
        self.assertFalse(_is_ref_collision(other_error))


class ValidationTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def _post(self, payload):
        return self.client.post(URL, payload, format='json')

    def test_empty_items_list_rejected(self):
        response = self._post(_two_item_payload(items=[]))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(WhatsAppOrder.objects.count(), 0)

    def test_line_total_mismatch_rejected(self):
        payload = _two_item_payload(items=[{
            'product_slug': 'shoe', 'variant_id': 1, 'name': 'Shoe',
            'variant': '42', 'price': '7500.00', 'quantity': 2,
            'line_total': '10000.00',
        }])
        response = self._post(payload)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(WhatsAppOrder.objects.count(), 0)

    def test_total_below_item_sum_rejected(self):
        response = self._post(_two_item_payload(total_amount='1.00'))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(WhatsAppOrder.objects.count(), 0)

    def test_total_above_max_delivery_fee_rejected(self):
        response = self._post(_two_item_payload(total_amount='99999.00'))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(WhatsAppOrder.objects.count(), 0)

    def test_zero_price_item_rejected(self):
        payload = _two_item_payload(total_amount='0.00', items=[{
            'product_slug': 'free-item', 'variant_id': None, 'name': 'Free',
            'variant': '', 'price': '0.00', 'quantity': 1, 'line_total': '0.00',
        }])
        response = self._post(payload)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(WhatsAppOrder.objects.count(), 0)

    def test_zero_quantity_rejected(self):
        payload = _two_item_payload(total_amount='0.00', items=[{
            'product_slug': 'shoe', 'variant_id': 1, 'name': 'Shoe',
            'variant': '42', 'price': '7500.00', 'quantity': 0,
            'line_total': '0.00',
        }])
        response = self._post(payload)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(WhatsAppOrder.objects.count(), 0)

    def test_invalid_delivery_method_rejected(self):
        response = self._post(_two_item_payload(delivery_method='teleportation'))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(WhatsAppOrder.objects.count(), 0)

    def test_sequential_requests_do_not_mutate_shared_data(self):
        payload = _two_item_payload(order_reference='')
        self.client.post(URL, payload, format='json')
        self.client.post(URL, payload, format='json')

        for order in WhatsAppOrder.objects.all():
            self.assertGreater(order.items.count(), 0)
