from django.db import migrations, models
import django.db.models.deletion
import whatsapp_orders.models


class Migration(migrations.Migration):

    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name='WhatsAppOrder',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('order_reference', models.CharField(default=whatsapp_orders.models.generate_order_ref, max_length=40, unique=True)),
                ('delivery_method', models.CharField(
                    choices=[
                        ('standard', 'Lagos State (1–2 Days)'),
                        ('express',  'Express Delivery'),
                        ('pickup',   'Store Pickup'),
                    ],
                    default='standard',
                    max_length=20,
                )),
                ('total_amount', models.DecimalField(decimal_places=2, max_digits=12)),
                ('status', models.CharField(
                    choices=[
                        ('PENDING',   'Pending — awaiting WhatsApp payment'),
                        ('PAID',      'Paid — payment confirmed by staff'),
                        ('CANCELLED', 'Cancelled'),
                    ],
                    default='PENDING',
                    max_length=20,
                )),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'verbose_name': 'WhatsApp Order',
                'verbose_name_plural': 'WhatsApp Orders',
                'ordering': ['-created_at'],
            },
        ),
        migrations.CreateModel(
            name='WhatsAppOrderItem',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('order', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='items',
                    to='whatsapp_orders.whatsapporder',
                )),
                ('product_slug', models.CharField(max_length=255)),
                ('variant_id',   models.IntegerField(blank=True, null=True)),
                ('name',         models.CharField(max_length=300)),
                ('variant',      models.CharField(blank=True, default='', max_length=100)),
                ('price',        models.DecimalField(decimal_places=2, max_digits=12)),
                ('quantity',     models.PositiveSmallIntegerField(default=1)),
                ('line_total',   models.DecimalField(decimal_places=2, max_digits=12)),
            ],
            options={
                'verbose_name': 'Order Item',
                'verbose_name_plural': 'Order Items',
            },
        ),
    ]
