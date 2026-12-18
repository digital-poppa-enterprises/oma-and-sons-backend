# Generated manually to match the project's existing migration style.
# Adds ProductVariant.drive_image (Google Drive-backed ImageField).
# This is purely additive — no existing fields, data, or API fields are
# removed or altered. Existing `image` CharField values are untouched.

import gdrive_storage.storage
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('products', '0002_remove_product_is_hot_deal_delete_productreview'),
    ]

    operations = [
        migrations.AddField(
            model_name='productvariant',
            name='drive_image',
            field=models.ImageField(
                blank=True,
                null=True,
                storage=gdrive_storage.storage.GoogleDriveStorage(),
                upload_to='products/',
            ),
        ),
    ]
