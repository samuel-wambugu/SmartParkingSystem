from django.contrib import admin

from .models import PaymentTransaction


@admin.register(PaymentTransaction)
class PaymentTransactionAdmin(admin.ModelAdmin):
	list_display = ('transaction_id', 'provider', 'parking_session', 'amount', 'phone_number', 'status', 'created_at')
	list_filter = ('provider', 'status', 'created_at')
	search_fields = ('transaction_id', 'provider_reference', 'mpesa_receipt_number', 'checkout_request_id', 'phone_number')
