from django.db import models


class PaymentTransaction(models.Model):
    PROVIDER_CHOICES = [
        ('MPESA', 'M-Pesa'),
        ('CARD', 'Card'),
        ('CASH', 'Cash (recorded by attendant)'),
    ]

    STATUS_CHOICES = [
        ('PENDING', 'Pending'),
        ('PROCESSING', 'Processing'),
        ('SUCCESS', 'Success'),
        ('FAILED', 'Failed'),
        ('CANCELED', 'Canceled'),
    ]

    transaction_id = models.CharField(max_length=50, primary_key=True)
    parking_session = models.ForeignKey('vehicles.ParkingSession', on_delete=models.PROTECT, related_name='payments')
    provider = models.CharField(max_length=20, choices=PROVIDER_CHOICES, default='MPESA')
    provider_reference = models.CharField(max_length=100, blank=True, null=True)
    mpesa_receipt_number = models.CharField(max_length=30, blank=True, null=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    phone_number = models.CharField(max_length=13)
    checkout_request_id = models.CharField(max_length=50, unique=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')
    request_payload = models.JSONField(blank=True, null=True)
    response_payload = models.JSONField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    initiated_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return self.transaction_id

class Prices(models.Model):
    hour = models.DecimalField(max_digits=10, decimal_places=2, unique=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2)



