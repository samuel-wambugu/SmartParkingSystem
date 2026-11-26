import uuid

from django.contrib.auth.models import AbstractUser
from django.db import models


def generate_api_token():
    return uuid.uuid4().hex + uuid.uuid4().hex[:32]


class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = 'ADMIN', 'Administrator'
        REVENUE_OFFICER = 'REVENUE_OFFICER', 'Revenue officer'
        ENFORCEMENT = 'ENFORCEMENT', 'Enforcement officer'
        ATTENDANT = 'ATTENDANT', 'Parking attendant'
        OPERATOR_OWNER = 'OPERATOR_OWNER', 'Operator owner'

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

    user = models.ForeignKey('interface.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='audit_events')
    action = models.CharField(max_length=30, choices=Action.choices)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-timestamp',)