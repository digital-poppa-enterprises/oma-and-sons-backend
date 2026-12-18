"""
Tests for GoogleDriveStorage and its connection to ProductVariant.drive_image.

All Google API calls are mocked — these tests never contact Google's servers.
They verify the storage class's own logic (URL construction, error handling,
credential checks) and its integration with the ProductVariant model.

A small number of tests are marked SKIPPED because they require live Google
Cloud credentials and cannot be run here. See the README for how to run
them manually against a real Drive folder.
"""

import os
from decimal import Decimal
from unittest import skipUnless
from unittest.mock import patch, MagicMock

from django.test import TestCase, override_settings

from gdrive_storage.storage import GoogleDriveStorage, _direct_url
from products.models import Category, Product, ProductVariant


class GoogleDriveStorageUnitTests(TestCase):
    """Tests that do not touch the database or the real Google API."""

    def test_url_returns_direct_view_link(self):
        storage = GoogleDriveStorage()
        self.assertEqual(
            storage.url('ABC123'),
            'https://drive.google.com/uc?export=view&id=ABC123'
        )

    def test_url_returns_empty_string_for_no_name(self):
        storage = GoogleDriveStorage()
        self.assertEqual(storage.url(''), '')
        self.assertEqual(storage.url(None), '')

    def test_url_passes_through_already_absolute_urls(self):
        storage = GoogleDriveStorage()
        legacy_url = 'https://example.com/some/legacy/image.jpg'
        self.assertEqual(storage.url(legacy_url), legacy_url)

    def test_direct_url_helper_matches_storage_url(self):
        self.assertEqual(_direct_url('XYZ'), GoogleDriveStorage().url('XYZ'))

    @patch.dict(os.environ, {}, clear=True)
    def test_missing_credentials_raises_clear_error(self):
        storage = GoogleDriveStorage()
        with self.assertRaises(RuntimeError) as ctx:
            storage._save('test.jpg', MagicMock())
        self.assertIn('GDRIVE_SERVICE_ACCOUNT_JSON', str(ctx.exception))

    @patch.dict(os.environ, {'GDRIVE_SERVICE_ACCOUNT_JSON': 'not-valid-json'})
    def test_invalid_json_credentials_raises_clear_error(self):
        storage = GoogleDriveStorage()
        with self.assertRaises(RuntimeError) as ctx:
            storage._save('test.jpg', MagicMock())
        self.assertIn('not valid JSON', str(ctx.exception))


class GoogleDriveStorageMockedUploadTests(TestCase):
    """
    Tests the upload flow with the Google API client fully mocked.
    No real network calls are made.
    """

    def _mock_drive_service(self):
        """
        Build a MagicMock that mimics the googleapiclient Drive service.

        Configuring return_value on service.permissions().create() invokes
        create() once during setup, which would otherwise be mistaken for a
        real call by the code under test.  reset_mock() clears that recorded
        call so assert_called / assert_not_called reflect only what _save()
        itself does.
        """
        service = MagicMock()
        service.files().create().execute.return_value = {'id': 'MOCKED_FILE_ID'}
        service.permissions().create().execute.return_value = {}
        service.reset_mock()
        return service

    @patch.dict(os.environ, {
        'GDRIVE_SERVICE_ACCOUNT_JSON': '{"type": "service_account"}',
        'GDRIVE_FOLDER_ID': 'FOLDER123',
        'GDRIVE_PUBLIC_SHARE': 'true',
    })
    @patch('gdrive_storage.storage._build_service')
    def test_save_returns_mocked_file_id(self, mock_build_service):
        mock_build_service.return_value = self._mock_drive_service()

        storage   = GoogleDriveStorage()
        from django.core.files.base import ContentFile
        content   = ContentFile(b'fake image bytes', name='shoe.jpg')
        file_id   = storage._save('shoe.jpg', content)

        self.assertEqual(file_id, 'MOCKED_FILE_ID')

    @patch.dict(os.environ, {
        'GDRIVE_SERVICE_ACCOUNT_JSON': '{"type": "service_account"}',
        'GDRIVE_PUBLIC_SHARE': 'true',
    })
    @patch('gdrive_storage.storage._build_service')
    def test_save_calls_make_public_when_enabled(self, mock_build_service):
        service = self._mock_drive_service()
        mock_build_service.return_value = service

        storage = GoogleDriveStorage()
        from django.core.files.base import ContentFile
        content = ContentFile(b'fake bytes', name='shoe.jpg')
        storage._save('shoe.jpg', content)

        service.permissions().create.assert_called()

    @patch.dict(os.environ, {
        'GDRIVE_SERVICE_ACCOUNT_JSON': '{"type": "service_account"}',
        'GDRIVE_PUBLIC_SHARE': 'false',
    })
    @patch('gdrive_storage.storage._build_service')
    def test_save_skips_make_public_when_disabled(self, mock_build_service):
        service = self._mock_drive_service()
        mock_build_service.return_value = service

        storage = GoogleDriveStorage()
        from django.core.files.base import ContentFile
        content = ContentFile(b'fake bytes', name='shoe.jpg')
        storage._save('shoe.jpg', content)

        service.permissions().create.assert_not_called()


class ProductVariantDriveImageIntegrationTests(TestCase):
    """
    Tests the connection between GoogleDriveStorage and the actual
    ProductVariant.drive_image field — without performing a real upload.
    """

    def setUp(self):
        self.category = Category.objects.create(name='Shoes', slug='shoes')
        self.product  = Product.objects.create(
            category=self.category,
            name='Classic Oxford Shoes',
            slug='classic-oxford-shoes',
        )

    def test_variant_without_drive_image_falls_back_to_legacy_image_field(self):
        """
        Existing products that have not been re-uploaded through Admin must
        keep working — primary_image must return the legacy string field.
        """
        variant = ProductVariant.objects.create(
            product=self.product,
            variant_name='Standard',
            price=Decimal('7500.00'),
            image='https://legacy-cdn.example.com/oxford.jpg',
        )
        self.assertEqual(self.product.primary_image, 'https://legacy-cdn.example.com/oxford.jpg')

    def test_variant_with_no_image_at_all_returns_empty_string(self):
        ProductVariant.objects.create(
            product=self.product,
            variant_name='Standard',
            price=Decimal('7500.00'),
        )
        self.assertEqual(self.product.primary_image, '')

    def test_drive_image_field_is_optional(self):
        """Creating a variant without a drive_image must not raise."""
        variant = ProductVariant.objects.create(
            product=self.product,
            variant_name='Standard',
            price=Decimal('7500.00'),
        )
        self.assertFalse(variant.drive_image)

    def test_existing_product_api_fields_unchanged(self):
        """
        The product list/detail API must continue returning the same field
        names it did before this change — only `drive_image` is new on the
        variant serializer; `image` and `primary_image` behaviour must be
        identical to before for products without a drive_image.
        """
        from products.serializers import ProductListSerializer

        ProductVariant.objects.create(
            product=self.product,
            variant_name='Standard',
            price=Decimal('7500.00'),
            image='https://legacy-cdn.example.com/oxford.jpg',
        )
        data = ProductListSerializer(self.product).data
        self.assertEqual(data['image'], 'https://legacy-cdn.example.com/oxford.jpg')
        self.assertIn('variants', data)
        self.assertEqual(data['variants'][0]['image'], 'https://legacy-cdn.example.com/oxford.jpg')
        self.assertEqual(data['variants'][0]['drive_image'], '')


@skipUnless(
    os.environ.get('GDRIVE_LIVE_TEST') == 'true',
    'Live Google Drive test skipped — set GDRIVE_LIVE_TEST=true and provide '
    'real GDRIVE_SERVICE_ACCOUNT_JSON / GDRIVE_FOLDER_ID to run this against '
    'an actual Google Drive folder. NOT executed in automated test runs.'
)
class LiveGoogleDriveIntegrationTest(TestCase):
    """
    Genuine end-to-end test against the real Google Drive API.

    This is intentionally gated behind an environment variable because it
    requires live credentials and performs a real network upload.  It is
    never executed by `python manage.py test` unless GDRIVE_LIVE_TEST=true
    is explicitly set alongside real credentials.
    """

    def test_real_upload_and_retrieval(self):
        storage = GoogleDriveStorage()
        from django.core.files.base import ContentFile
        content = ContentFile(b'test image bytes', name='live_test.jpg')
        file_id = storage._save('live_test.jpg', content)
        self.assertTrue(file_id)

        url = storage.url(file_id)
        self.assertTrue(url.startswith('https://drive.google.com/uc?export=view&id='))

        # Clean up
        storage.delete(file_id)
