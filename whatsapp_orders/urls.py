from django.urls import path

from .views import RecordWhatsAppOrderView

urlpatterns = [
    path('', RecordWhatsAppOrderView.as_view(), name='whatsapp-order-record'),
]
