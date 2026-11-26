import json
from datetime import datetime, timedelta
from django.contrib.auth import authenticate
from .models import User
from django.db.models import Sum, Q
from django.http import JsonResponse, HttpResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework_simplejwt.exceptions import AuthenticationFailed
from rest_framework_simplejwt.tokens import RefreshToken

from SmartParkingSystem.auth_utils import require_roles
from payments.models import PaymentTransaction
from vehicles.models import Vehicle, ParkingSession, ParkingSlot, EnforcementFine, AuthorityAlert

from .models import UserProfile
from .models import AuditLog
from .security import audit, authenticate_with_lockout, issue_token_pair, validate_new_password
from .permissions import (
	permission_classes, IsAdmin, IsAdminOrAttendant, IsAdminOrEnforcement,
	IsAdminOrOwner, IsAdminOrRevenueOfficer,
)


def _json_error(message, status=400):
	return HttpResponse(json.dumps({'error': message}), status=status, content_type='application/json')


def _parse_json(request):
	try:
		return json.loads(request.body.decode() or '{}')
	except Exception:
		return None


def _serialize_profile(profile):
	if profile is None:
		return None
	return {
		'username': profile.user.username,
		'email': profile.user.email,
		'first_name': profile.user.first_name,
		'last_name': profile.user.last_name,
		'role': profile.user.role,
		'phone_number': profile.phone_number,
		'default_plate_number': profile.default_plate_number,
		'is_access_enabled': profile.user.is_access_enabled,
	}


def _serialize_token(token):
	return {
		'token': token.token,
		'expires_at': token.expires_at.isoformat() if token.expires_at else None,
		'revoked_at': token.revoked_at.isoformat() if token.revoked_at else None,
	}


@csrf_exempt
@require_http_methods(['POST'])
@permission_classes([AllowAny])
def login_account(request):
	data = _parse_json(request)
	if data is None:
		return _json_error('invalid json')
	username = (data.get('username') or '').strip()
	password = data.get('password') or ''
	if not username or not password:
		return _json_error('username and password are required')
	try:
		user = authenticate_with_lockout(request, username, password, data.get('otp'))
	except AuthenticationFailed as exc:
		return _json_error(str(exc.detail), status=401)
	profile = UserProfile.objects.filter(user=user).first()
	tokens = issue_token_pair(user)
	profile_payload = _serialize_profile(profile) or {
		'username': user.username,
		'email': user.email,
		'role': user.role,
		'is_access_enabled': user.is_access_enabled,
	}
	return JsonResponse({
		'profile': profile_payload,
		'role': user.role,
		'access': tokens['access'],
		'refresh': tokens['refresh'],
	})


@csrf_exempt
@require_http_methods(['POST'])
@permission_classes([IsAuthenticated])
def logout_account(request):
	data = _parse_json(request) or {}
	refresh = data.get('refresh')
	if refresh:
		try:
			RefreshToken(refresh).blacklist()
		except Exception:
			return _json_error('invalid refresh token', status=400)
	audit(request, AuditLog.Action.LOGOUT, request.user)
	return JsonResponse({'message': 'logged out'})


@csrf_exempt
@require_http_methods(['POST'])
@permission_classes([AllowAny])
def refresh_token(request):
	data = _parse_json(request) or {}
	try:
		refresh = RefreshToken(data['refresh'])
		refresh.blacklist()
		user = User.objects.get(id=refresh['user_id'], is_active=True, is_access_enabled=True)
		tokens = issue_token_pair(user)
		return JsonResponse(tokens)
	except Exception:
		return _json_error('invalid refresh token', status=401)


@require_http_methods(['GET'])
@permission_classes([IsAuthenticated])
def me(request):
	profile = UserProfile.objects.filter(user=request.user).first()
	return JsonResponse({'profile': _serialize_profile(profile), 'role': request.user.role})


@csrf_exempt
@require_http_methods(['POST'])
@permission_classes([IsAdmin])
@require_roles('ADMIN')
def upsert_account(request):
	data = _parse_json(request)
	if data is None:
		return _json_error('invalid json')
	username = data.get('username')
	phone_number = data.get('phone_number')
	password = data.get('password')
	role = data.get('role', User.Role.ATTENDANT)
	if not username:
		return _json_error('username is required')
	if not phone_number:
		return _json_error('phone_number is required')
	if role not in {choice.value for choice in User.Role}:
		return _json_error('invalid role')
	if not password and not User.objects.filter(username=username).exists():
		return _json_error('password is required for a new account')
	if password:
		password_error = validate_new_password(password)
		if password_error:
			return _json_error(password_error, status=400)
	user, _ = User.objects.get_or_create(username=username, defaults={
		'email': data.get('email', ''),
		'first_name': data.get('first_name', ''),
		'last_name': data.get('last_name', ''),
	})
	if password:
		user.set_password(password)
	if data.get('email') is not None:
		user.email = data.get('email', '')
	if data.get('first_name') is not None:
		user.first_name = data.get('first_name', '')
	if data.get('last_name') is not None:
		user.last_name = data.get('last_name', '')
	user.save()
	profile, _ = UserProfile.objects.get_or_create(user=user, defaults={
		'role': role,
		'phone_number': phone_number,
		'default_plate_number': data.get('default_plate_number'),
		'is_access_enabled': data.get('is_access_enabled', True),
	})
	user.role = role
	user.is_access_enabled = bool(data.get('is_access_enabled', user.is_access_enabled))
	user.save(update_fields=['role', 'is_access_enabled'])
	profile.role = role
	profile.phone_number = phone_number
	profile.default_plate_number = data.get('default_plate_number')
	if data.get('is_access_enabled') is not None:
		profile.is_access_enabled = bool(data.get('is_access_enabled'))
	profile.save()
	return JsonResponse(_serialize_profile(profile))


@require_http_methods(['GET'])
@permission_classes([IsAdmin])
@require_roles('ADMIN')
def list_accounts(request):
	profiles = UserProfile.objects.select_related('user').all()
	return JsonResponse([_serialize_profile(profile) for profile in profiles], safe=False)


@require_http_methods(['GET'])
@permission_classes([IsAuthenticated])
@require_roles('ADMIN', 'REVENUE_OFFICER', 'ENFORCEMENT', 'ATTENDANT', 'OPERATOR_OWNER')
def get_account(request, username):
	profile = UserProfile.objects.select_related('user').filter(user__username=username).first()
	if not profile:
		return _json_error('account not found', status=404)
	if request.user.role != 'ADMIN' and request.user.username != username:
		return _json_error('forbidden', status=403)
	return JsonResponse(_serialize_profile(profile))


@require_http_methods(['GET'])
@permission_classes([IsAdminOrRevenueOfficer])
@require_roles('ADMIN', 'REVENUE_OFFICER')
def report_summary(request):
	period = request.GET.get('period', 'all').lower()
	now = timezone.now()
	start = None
	if period == 'day':
		start = timezone.make_aware(datetime.combine(timezone.localdate(), datetime.min.time()))
	elif period == 'month':
		start = timezone.make_aware(datetime.combine(timezone.localdate().replace(day=1), datetime.min.time()))
	elif period == 'year':
		start = timezone.make_aware(datetime.combine(timezone.localdate().replace(month=1, day=1), datetime.min.time()))
	elif period != 'all':
		return _json_error('period must be day, month, year or all')
	vehicles = Vehicle.objects.count()
	sessions = ParkingSession.objects.count()
	active_sessions = ParkingSession.objects.filter(status='ACTIVE').count()
	available_slots = ParkingSlot.objects.filter(status='AVAILABLE', is_occupied=False).count()
	payments = PaymentTransaction.objects.filter(status='SUCCESS')
	if start:
		payments = payments.filter(completed_at__gte=start, completed_at__lt=now)
	paid_amount = payments.aggregate(total=Sum('amount'))['total'] or 0
	outstanding_fines = EnforcementFine.objects.exclude(status__in=['PAID', 'WAIVED']).count()
	alerts = AuthorityAlert.objects.count()
	return JsonResponse({
		'period': period,
		'vehicles': vehicles,
		'sessions': sessions,
		'active_sessions': active_sessions,
		'available_slots': available_slots,
		'revenue_collected': str(paid_amount),
		'outstanding_fines': outstanding_fines,
		'authority_alerts': alerts,
	})


@require_http_methods(['GET'])
@permission_classes([IsAdminOrRevenueOfficer])
@require_roles('ADMIN', 'REVENUE_OFFICER')
def report_payments(request):
	records = PaymentTransaction.objects.values('transaction_id', 'provider', 'provider_reference', 'status', 'amount', 'phone_number', 'created_at', 'checkout_request_id')
	return JsonResponse(list(records), safe=False)


@require_http_methods(['GET'])
@permission_classes([IsAdminOrEnforcement])
@require_roles('ADMIN', 'ENFORCEMENT')
def report_alerts(request):
	records = AuthorityAlert.objects.values('alert_id', 'fine_id', 'message', 'channel', 'status', 'created_at', 'sent_at', 'acknowledged_at')
	return JsonResponse(list(records), safe=False)


@require_http_methods(['GET'])
@permission_classes([IsAdminOrRevenueOfficer])
@require_roles('ADMIN', 'REVENUE_OFFICER')
def report_occupancy_trends(request):
	days = int(request.GET.get('days', '7'))
	days = max(1, min(days, 30))
	total_slots = ParkingSlot.objects.count()
	results = []
	today = timezone.localdate()
	for offset in range(days - 1, -1, -1):
		day = today - timedelta(days=offset)
		started = ParkingSession.objects.filter(entry_time__date=day).count()
		closed = ParkingSession.objects.filter(exit_time__date=day).count()
		active_at_end = ParkingSession.objects.filter(entry_time__date__lte=day).filter(Q(exit_time__date__gt=day) | Q(exit_time__isnull=True)).count()
		occupied_rate = (active_at_end / total_slots) if total_slots else 0
		results.append({
			'date': day.isoformat(),
			'sessions_started': started,
			'sessions_closed': closed,
			'occupied_slots': active_at_end,
			'occupancy_rate': round(occupied_rate, 4),
		})
	return JsonResponse({'days': days, 'total_slots': total_slots, 'trends': results})


@require_http_methods(['GET'])
@permission_classes([IsAdminOrEnforcement])
@require_roles('ADMIN', 'ENFORCEMENT')
def report_unpaid_fines(request):
	qs = EnforcementFine.objects.select_related('vehicle', 'parking_session', 'alert').exclude(status__in=['PAID', 'WAIVED'])
	records = [
		{
			'fine_id': fine.fine_id,
			'plate_number': fine.vehicle.plate_number if fine.vehicle else None,
			'session_id': fine.parking_session.session_id if fine.parking_session else None,
			'amount': str(fine.amount),
			'reason': fine.reason,
			'status': fine.status,
			'authority_notified_at': fine.authority_notified_at.isoformat() if fine.authority_notified_at else None,
			'created_at': fine.created_at.isoformat(),
			'alert_status': fine.alert.status if hasattr(fine, 'alert') else None,
		}
		for fine in qs
	]
	total_outstanding = sum(float(item['amount']) for item in records)
	return JsonResponse({'count': len(records), 'total_outstanding': round(total_outstanding, 2), 'fines': records})

@permission_classes([AllowAny])
def Home(request):
	return JsonResponse({'service': 'smart-parking-system', 'status': 'ok'})

@csrf_exempt
@require_http_methods(['POST'])
@permission_classes([IsAdmin])
@require_roles('ADMIN')
def update_roles(request):
	if request.auth_profile.role != 'ADMIN':
		return JsonResponse({'error': 'Permission denied.'}, status=403)

	data = _parse_json(request)
	if data is None:
		return _json_error('invalid json')

	user_id = data.get('user_id')
	new_role = data.get('role') or data.get('roles')
	if not user_id:
		return _json_error('user_id is required')
	if not new_role:
		return _json_error('role is required')

	roles = [role[0] for role in UserProfile.ROLE_CHOICES]
	if new_role not in roles:
		return _json_error('there is no such role')

	try:
		user = User.objects.get(id=user_id)
	except User.DoesNotExist:
		return JsonResponse({'error': 'The User Does not exist'}, status=404)

	profile = UserProfile.objects.filter(user=user).first()
	if profile is None:
		phone_number = (data.get('phone_number') or '').strip()
		if not phone_number:
			return _json_error('phone_number is required when creating a profile')
		profile = UserProfile.objects.create(user=user, role=new_role, phone_number=phone_number)
	else:
		profile.role = new_role
		profile.save(update_fields=['role'])
	audit(request, AuditLog.Action.ROLE_CHANGED, request.user)

	return JsonResponse({
		'message': 'Role updated successfully.',
		'username': user.username,
		'role': profile.role,
	})
