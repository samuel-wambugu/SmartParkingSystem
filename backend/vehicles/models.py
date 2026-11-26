import secrets

from django.db import models
from django.conf import settings


def generate_access_token():
    return secrets.token_urlsafe(32)


class ParkingLocation(models.Model):
    OWNER_CHOICES = [
        ('PRIVATE', 'Regular / private parking'),
        ('COUNTY', 'Government parking'),
    ]
    STATUS_CHOICES = [
        ('OPEN', 'Open'),
        ('CLOSED', 'Closed'),
        ('MAINTENANCE', 'Under maintenance'),
    ]

    name = models.CharField(max_length=150)
    owner_type = models.CharField(max_length=20, choices=OWNER_CHOICES)
    town = models.CharField(max_length=100)
    address = models.CharField(max_length=255)
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    directions_url = models.URLField(blank=True)
    hourly_rate = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    capacity = models.PositiveIntegerField(null=True, blank=True, help_text='Spaces available for parking. When empty, tracked parking slots are counted instead.')
    opens_at = models.TimeField(null=True, blank=True)
    closes_at = models.TimeField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='OPEN')
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='parking_zones')
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('name',)
        indexes = [models.Index(fields=['town', 'owner_type'])]

    def __str__(self):
        return self.name

    @property
    def effective_capacity(self):
        if self.capacity is not None:
            return self.capacity
        return self.slots.exclude(status='OUT_OF_SERVICE').count()

    @property
    def category_label(self):
        return 'Government' if self.owner_type == 'COUNTY' else 'Regular'

    def is_open_now(self, at=None):
        from django.utils import timezone as tz
        if not self.is_active or self.status != 'OPEN':
            return False
        if not self.opens_at or not self.closes_at:
            return True
        current = tz.localtime(at or tz.now()).time()
        if self.opens_at <= self.closes_at:
            return self.opens_at <= current <= self.closes_at
        return current >= self.opens_at or current <= self.closes_at


class AttendantAssignment(models.Model):
    attendant = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='facility_assignments')
    location = models.ForeignKey(ParkingLocation, on_delete=models.CASCADE, related_name='attendant_assignments')
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('attendant', 'location')
        ordering = ('location__name',)

    def __str__(self):
        return f'{self.attendant_id} @ {self.location_id}'


class Vehicle(models.Model):
    TYPE_CHOICES = [
        ('CAR', 'Car'),
        ('MOTORCYCLE', 'Motorcycle'),
        ('TRUCK', 'Truck'),
        ('BUS', 'Bus / matatu'),
        ('OTHER', 'Other'),
    ]

    plate_number = models.CharField(max_length=12, unique=True)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='vehicles')
    vehicle_type = models.CharField(max_length=20, choices=TYPE_CHOICES, default='CAR')
    owner_name = models.CharField(max_length=100, blank=True, null=True)
    owner_phone = models.CharField(max_length=15, blank=True, null=True)
    is_inside_yard = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('plate_number',)

    def __str__(self):
        return self.plate_number


class ParkingSlot(models.Model):
    STATUS_CHOICES = [
        ('AVAILABLE', 'Available'),
        ('OCCUPIED', 'Occupied'),
        ('OUT_OF_SERVICE', 'Out of service'),
    ]

    slot_id = models.CharField(unique=True, max_length=12)
    location_name = models.CharField(max_length=100, blank=True, null=True)
    location = models.ForeignKey(ParkingLocation, on_delete=models.PROTECT, related_name='slots', null=True, blank=True)
    is_occupied = models.BooleanField(default=False)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='AVAILABLE')

    def __str__(self):
        return self.slot_id


class ParkingSession(models.Model):
    STATUS_CHOICES = [
        ('ACTIVE', 'Active'),
        ('PAID', 'Paid'),
        ('COMPLETED', 'Completed'),
        ('PENDING_PAYMENT', 'Pending payment'),
        ('ENFORCEMENT_ALERTED', 'Enforcement alerted'),
    ]

    ACTIVE_STATUSES = ('ACTIVE', 'PENDING_PAYMENT', 'ENFORCEMENT_ALERTED')

    session_id = models.CharField(unique=True, max_length=12, primary_key=True)
    vehicle = models.ForeignKey(Vehicle, on_delete=models.PROTECT, related_name='sessions', null=True, blank=True)
    plate_number = models.CharField(max_length=12)
    parking_slot = models.ForeignKey(ParkingSlot, on_delete=models.PROTECT, related_name='sessions', null=True, blank=True)
    location = models.ForeignKey(ParkingLocation, on_delete=models.PROTECT, related_name='sessions', null=True, blank=True)
    started_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='parking_sessions')
    rate_snapshot = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    entry_time = models.DateTimeField(auto_now_add=True)
    exit_time = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='ACTIVE')
    checkout_request_id = models.CharField(max_length=50, null=True, blank=True)
    access_token = models.CharField(max_length=64, unique=True, default=generate_access_token, editable=False)
    exit_cleared = models.BooleanField(default=False)
    clearance_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ('-entry_time',)
        indexes = [
            models.Index(fields=['status', '-entry_time']),
            models.Index(fields=['plate_number', 'status']),
            models.Index(fields=['location', 'status']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['plate_number'],
                condition=models.Q(status__in=['ACTIVE', 'PENDING_PAYMENT', 'ENFORCEMENT_ALERTED']),
                name='one_active_session_per_plate',
            ),
            models.UniqueConstraint(
                fields=['parking_slot'],
                condition=models.Q(status__in=['ACTIVE', 'PENDING_PAYMENT', 'ENFORCEMENT_ALERTED']) & models.Q(parking_slot__isnull=False),
                name='one_active_session_per_slot',
            ),
        ]

    def __str__(self):
        return self.session_id

    @property
    def facility(self):
        return self.location or (self.parking_slot.location if self.parking_slot else None)


class ParkingTariff(models.Model):
    name = models.CharField(max_length=100)
    hourly_rate = models.DecimalField(max_digits=10, decimal_places=2)
    grace_period_minutes = models.PositiveIntegerField(default=0)
    active = models.BooleanField(default=True)
    peak_start_time = models.TimeField(null=True, blank=True)
    peak_end_time = models.TimeField(null=True, blank=True)
    peak_multiplier = models.DecimalField(max_digits=4, decimal_places=2, default=1.00)
    event_name = models.CharField(max_length=120, blank=True, null=True)
    event_start_at = models.DateTimeField(null=True, blank=True)
    event_end_at = models.DateTimeField(null=True, blank=True)
    event_multiplier = models.DecimalField(max_digits=4, decimal_places=2, default=1.00)

    def __str__(self):
        return self.name


class EnforcementFine(models.Model):
    STATUS_CHOICES = [
        ('OPEN', 'Open'),
        ('ESCALATED', 'Escalated'),
        ('PAID', 'Paid'),
        ('WAIVED', 'Waived'),
    ]

    fine_id = models.CharField(max_length=20, primary_key=True)
    parking_session = models.OneToOneField(ParkingSession, on_delete=models.PROTECT, related_name='fine')
    vehicle = models.ForeignKey(Vehicle, on_delete=models.PROTECT, related_name='fines')
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    reason = models.CharField(max_length=255)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='OPEN')
    authority_notified_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.fine_id


class AuthorityAlert(models.Model):
    STATUS_CHOICES = [
        ('PENDING', 'Pending'),
        ('SENT', 'Sent'),
        ('ACKNOWLEDGED', 'Acknowledged'),
        ('FAILED', 'Failed'),
    ]

    alert_id = models.CharField(max_length=20, primary_key=True)
    fine = models.OneToOneField(EnforcementFine, on_delete=models.PROTECT, related_name='alert')
    message = models.TextField()
    channel = models.CharField(max_length=50, default='enforcement_app')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    acknowledged_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return self.alert_id



