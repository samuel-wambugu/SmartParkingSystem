import uuid

from django.contrib.auth.models import User
from django.db import models


def generate_api_token():
    return uuid.uuid4().hex + uuid.uuid4().hex[:32]


class UserProfile(models.Model):
    ROLE_CHOICES = [
        ('DRIVER', 'Regular Driver / App User'),
        ('ATTENDANT', 'Parking Lot Attendant / Gate Security'),
        ('ADMIN', 'System Administrator / Manager'),
    ]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='DRIVER')
    phone_number = models.CharField(max_length=15, unique=True)
    default_plate_number = models.CharField(max_length=12, blank=True, null=True)
    is_access_enabled = models.BooleanField(default=True)
    history = models.CharField(blank=True, null=True, max_length = 20000)

    def __str__(self):
        return f'{self.user.username} - {self.role}'


class ApiToken(models.Model):
    token = models.CharField(max_length=64, primary_key=True, default=generate_api_token, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='api_tokens')
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f'{self.user.username}:{self.token[:8]}'