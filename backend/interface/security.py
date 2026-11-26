from datetime import timedelta

import pyotp
from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db.models import F
from django.utils import timezone
from rest_framework_simplejwt.exceptions import AuthenticationFailed
from rest_framework_simplejwt.tokens import RefreshToken
from .serializers import RoleTokenObtainPairSerializer

from .models import AuditLog, User

LOCKOUT_THRESHOLD = 5
LOCKOUT_DURATION = timedelta(minutes=15)


def client_ip(request):
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
    return forwarded.split(',')[0].strip() if forwarded else request.META.get('REMOTE_ADDR')


def audit(request, action, user=None):
    return AuditLog.objects.create(user=user, action=action, ip_address=client_ip(request))


def validate_new_password(password, user=None):
    try:
        validate_password(password, user=user)
    except ValidationError as exc:
        return '; '.join(exc.messages)
    return None


def authenticate_with_lockout(request, username, password, otp=None):
    candidate = User.objects.filter(username=username).first()
    now = timezone.now()
    if candidate and candidate.locked_until and candidate.locked_until > now:
        audit(request, AuditLog.Action.FAILED_LOGIN, candidate)
        raise AuthenticationFailed('Account temporarily locked. Try again later.')
    if candidate and candidate.locked_until and candidate.locked_until <= now:
        candidate.failed_login_attempts = 0
        candidate.locked_until = None
        candidate.save(update_fields=['failed_login_attempts', 'locked_until'])

    user = authenticate(request=request, username=username, password=password)
    if user is None or not user.is_active or not user.is_access_enabled:
        if candidate is not None:
            User.objects.filter(pk=candidate.pk).update(failed_login_attempts=F('failed_login_attempts') + 1)
            candidate.refresh_from_db(fields=['failed_login_attempts'])
            if candidate.failed_login_attempts >= LOCKOUT_THRESHOLD:
                candidate.locked_until = now + LOCKOUT_DURATION
                candidate.save(update_fields=['locked_until'])
            audit(request, AuditLog.Action.FAILED_LOGIN, candidate)
        else:
            audit(request, AuditLog.Action.FAILED_LOGIN)
        raise AuthenticationFailed('Invalid credentials.')

    if user.role == User.Role.ADMIN and (user.totp_enabled or settings.REQUIRE_ADMIN_TOTP):
        if not otp or not user.totp_secret or not pyotp.TOTP(user.totp_secret).verify(otp, valid_window=1):
            audit(request, AuditLog.Action.FAILED_LOGIN, user)
            raise AuthenticationFailed('A valid two-factor code is required.')

    user.failed_login_attempts = 0
    user.locked_until = None
    user.save(update_fields=['failed_login_attempts', 'locked_until', 'last_login'])
    audit(request, AuditLog.Action.LOGIN, user)
    return user


def issue_token_pair(user):
    refresh = RoleTokenObtainPairSerializer.get_token(user)
    return {'access': str(refresh.access_token), 'refresh': str(refresh)}
