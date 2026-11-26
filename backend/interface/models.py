import uuid

from django.contrib.auth.models import AbstractUser
from django.db import models


def generate_api_token():
    return uuid.uuid4().hex + uuid.uuid4().hex[:32]


class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = 'ADMIN', 'System administrator'
        COUNTY_ADMIN = 'COUNTY_ADMIN', 'County administrator'
        REVENUE_OFFICER = 'REVENUE_OFFICER', 'Revenue officer'
        ENFORCEMENT = 'ENFORCEMENT', 'Enforcement officer'
        ATTENDANT = 'ATTENDANT', 'Parking attendant'
        OPERATOR_OWNER = 'OPERATOR_OWNER', 'Operator owner'
        MOTORIST = 'MOTORIST', 'Motorist'

    role = models.CharField(max_length=20, choices=Role.choices, default=Role.ATTENDANT)
    is_access_enabled = models.BooleanField(default=True)
    failed_login_attempts = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    totp_secret = models.CharField(max_length=32, blank=True)
    totp_enabled = models.BooleanField(default=False)


class UserProfile(models.Model):
    ROLE_CHOICES = [
        (role.value, role.label) for role in User.Role
    ]

    user = models.OneToOneField('interface.User', on_delete=models.CASCADE, related_name='profile')
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default=User.Role.ATTENDANT)
    phone_number = models.CharField(max_length=15, unique=True)
    default_plate_number = models.CharField(max_length=12, blank=True, null=True)
    is_access_enabled = models.BooleanField(default=True)
    history = models.CharField(blank=True, null=True, max_length = 20000)

    def __str__(self):
        return f'{self.user.username} - {self.role}'

    def save(self, *args, **kwargs):
        self.user.role = self.role
        self.user.save(update_fields=['role'])
        super().save(*args, **kwargs)


class AuditLog(models.Model):
    class Action(models.TextChoices):
        LOGIN = 'LOGIN', 'Login'
        LOGOUT = 'LOGOUT', 'Logout'
        FAILED_LOGIN = 'FAILED_LOGIN', 'Failed login'
        FINE_WAIVED = 'FINE_WAIVED', 'Fine waived'
        REFUND = 'REFUND', 'Refund'
        ROLE_CHANGED = 'ROLE_CHANGED', 'Role changed'
        FACILITY_CHANGED = 'FACILITY_CHANGED', 'Facility created or changed'
        SESSION_STARTED = 'SESSION_STARTED', 'Parking session started'
        SESSION_CLOSED = 'SESSION_CLOSED', 'Parking session closed'
        CASH_PAYMENT = 'CASH_PAYMENT', 'Cash payment recorded'
        ATTENDANT_ASSIGNED = 'ATTENDANT_ASSIGNED', 'Attendant assigned to facility'

    user = models.ForeignKey('interface.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='audit_events')
    action = models.CharField(max_length=30, choices=Action.choices)
    detail = models.CharField(max_length=255, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-timestamp',)


class Notification(models.Model):
    class Kind(models.TextChoices):
        SESSION_STARTED = 'SESSION_STARTED', 'Session started'
        PAYMENT_SUCCESS = 'PAYMENT_SUCCESS', 'Payment successful'
        PAYMENT_FAILED = 'PAYMENT_FAILED', 'Payment failed'
        SESSION_CLOSED = 'SESSION_CLOSED', 'Session closed'
        CAPACITY_REACHED = 'CAPACITY_REACHED', 'Facility at capacity'
        SYSTEM = 'SYSTEM', 'System notice'

    recipient = models.ForeignKey('interface.User', on_delete=models.CASCADE, related_name='notifications')
    kind = models.CharField(max_length=30, choices=Kind.choices, default=Kind.SYSTEM)
    title = models.CharField(max_length=150)
    body = models.CharField(max_length=500, blank=True)
    data = models.JSONField(default=dict, blank=True)
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-created_at',)
        indexes = [models.Index(fields=['recipient', '-created_at'])]

    def __str__(self):
        return f'{self.kind} → {self.recipient_id}'