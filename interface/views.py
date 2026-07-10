import json
from datetime import timedelta
from django.shortcuts import render
from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.db.models import Sum, Q
from django.http import JsonResponse, HttpResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from SmartParkingSystem.auth_utils import require_token, require_roles
from payments.models import PaymentTransaction
from vehicles.models import Vehicle, ParkingSession, ParkingSlot, EnforcementFine, AuthorityAlert

from .models import UserProfile, ApiToken


def _json_error(message, status=400):
	return HttpResponse(json.dumps({'error': message}), status=status, content_type='application/json')


def _parse_json(request):
	try:
		return json.loads(request.body.decode() or '{}')
	except Exception:
		return None


def _serialize_profile(profile):
	return {
		'username': profile.user.username,
		'email': profile.user.email,
		'first_name': profile.user.first_name,
		'last_name': profile.user.last_name,
		'role': profile.role,
		'phone_number': profile.phone_number,
		'default_plate_number': profile.default_plate_number,
		'is_access_enabled': profile.is_access_enabled,
	}


def _serialize_token(token):
	return {
		'token': token.token,
		'expires_at': token.expires_at.isoformat() if token.expires_at else None,
		'revoked_at': token.revoked_at.isoformat() if token.revoked_at else None,
	}


@csrf_exempt
@require_http_methods(['POST'])
def register_account(request):
	data = _parse_json(request)
	if data is None:
		return _json_error('invalid json')
	username = data.get('username')
	password = data.get('password')
	phone_number = data.get('phone_number')
	if not username:
		return _json_error('username is required')
	if not password:
		return _json_error('password is required')
	if not phone_number:
		return _json_error('phone_number is required')
	if User.objects.filter(username=username).exists():
		return _json_error('username already exists', status=409)
	if UserProfile.objects.filter(phone_number=phone_number).exists():
		return _json_error('phone_number already exists', status=409)
	user = User.objects.create_user(
		username=username,
		email=data.get('email', ''),
		password=password,
		first_name=data.get('first_name', ''),
		last_name=data.get('last_name', ''),
	)
	profile = UserProfile.objects.create(
		user=user,
		role='DRIVER',
		phone_number=phone_number,
		default_plate_number=data.get('default_plate_number'),
		is_access_enabled=True,
	)
	token = ApiToken.objects.create(user=user)
	return JsonResponse({'profile': _serialize_profile(profile), 'auth': _serialize_token(token)})


@csrf_exempt
@require_http_methods(['POST'])
def login_account(request):
	data = _parse_json(request)
	if data is None:
		return _json_error('invalid json')
	username = data.get('username')
	password = data.get('password')
	if not username or not password:
		return _json_error('username and password are required')
	user = authenticate(username=username, password=password)
	if user is None:
		return _json_error('invalid credentials', status=401)
	profile = UserProfile.objects.filter(user=user).first()
	if profile and not profile.is_access_enabled:
		return _json_error('access disabled', status=403)
	# Revoke older tokens for a single active session.
	ApiToken.objects.filter(user=user, revoked_at__isnull=True).update(revoked_at=timezone.now())
	token = ApiToken.objects.create(user=user)
	return JsonResponse({'profile': _serialize_profile(profile), 'auth': _serialize_token(token)})


@csrf_exempt
@require_http_methods(['POST'])
@require_token
def logout_account(request):
	request.auth_token.revoked_at = timezone.now()
	request.auth_token.save(update_fields=['revoked_at'])
	return JsonResponse({'message': 'logged out'})


@require_http_methods(['GET'])
@require_token
def me(request):
	return JsonResponse({'profile': _serialize_profile(request.auth_profile), 'auth': _serialize_token(request.auth_token)})


@csrf_exempt
@require_http_methods(['POST'])
@require_token
@require_roles('ADMIN')
def upsert_account(request):
	data = _parse_json(request)
	if data is None:
		return _json_error('invalid json')
	username = data.get('username')
	phone_number = data.get('phone_number')
	if not username:
		return _json_error('username is required')
	if not phone_number:
		return _json_error('phone_number is required')
	user, _ = User.objects.get_or_create(username=username, defaults={
		'email': data.get('email', ''),
		'first_name': data.get('first_name', ''),
		'last_name': data.get('last_name', ''),
	})
	if data.get('email') is not None:
		user.email = data.get('email', '')
	if data.get('first_name') is not None:
		user.first_name = data.get('first_name', '')
	if data.get('last_name') is not None:
		user.last_name = data.get('last_name', '')
	user.save()
	profile, _ = UserProfile.objects.get_or_create(user=user, defaults={
		'role': data.get('role', 'DRIVER'),
		'phone_number': phone_number,
		'default_plate_number': data.get('default_plate_number'),
		'is_access_enabled': data.get('is_access_enabled', True),
	})
	profile.role = data.get('role', profile.role)
	profile.phone_number = phone_number
	profile.default_plate_number = data.get('default_plate_number')
	if data.get('is_access_enabled') is not None:
		profile.is_access_enabled = bool(data.get('is_access_enabled'))
	profile.save()
	return JsonResponse(_serialize_profile(profile))


@require_http_methods(['GET'])
@require_token
@require_roles('ADMIN', 'ATTENDANT')
def list_accounts(request):
	profiles = UserProfile.objects.select_related('user').all()
	return JsonResponse([_serialize_profile(profile) for profile in profiles], safe=False)


@require_http_methods(['GET'])
@require_token
@require_roles('ADMIN', 'ATTENDANT', 'DRIVER')
def get_account(request, username):
	profile = UserProfile.objects.select_related('user').filter(user__username=username).first()
	if not profile:
		return _json_error('account not found', status=404)
	if request.auth_profile.role != 'ADMIN' and request.auth_profile.user.username != username:
		return _json_error('forbidden', status=403)
	return JsonResponse(_serialize_profile(profile))


@require_http_methods(['GET'])
@require_token
@require_roles('ADMIN')
def report_summary(request):
	vehicles = Vehicle.objects.count()
	sessions = ParkingSession.objects.count()
	active_sessions = ParkingSession.objects.filter(status='ACTIVE').count()
	available_slots = ParkingSlot.objects.filter(status='AVAILABLE', is_occupied=False).count()
	paid_amount = PaymentTransaction.objects.filter(status='SUCCESS').aggregate(total=Sum('amount'))['total'] or 0
	outstanding_fines = EnforcementFine.objects.exclude(status__in=['PAID', 'WAIVED']).count()
	alerts = AuthorityAlert.objects.count()
	return JsonResponse({
		'vehicles': vehicles,
		'sessions': sessions,
		'active_sessions': active_sessions,
		'available_slots': available_slots,
		'revenue_collected': str(paid_amount),
		'outstanding_fines': outstanding_fines,
		'authority_alerts': alerts,
	})


@require_http_methods(['GET'])
@require_token
@require_roles('ADMIN')
def report_payments(request):
	records = PaymentTransaction.objects.values('transaction_id', 'provider', 'provider_reference', 'status', 'amount', 'phone_number', 'created_at', 'checkout_request_id')
	return JsonResponse(list(records), safe=False)


@require_http_methods(['GET'])
@require_token
@require_roles('ADMIN')
def report_alerts(request):
	records = AuthorityAlert.objects.values('alert_id', 'fine_id', 'message', 'channel', 'status', 'created_at', 'sent_at', 'acknowledged_at')
	return JsonResponse(list(records), safe=False)


@require_http_methods(['GET'])
@require_token
@require_roles('ADMIN')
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
@require_token
@require_roles('ADMIN')
def report_unpaid_fines(request):
	qs = EnforcementFine.objects.select_related('vehicle', 'parking_session').exclude(status__in=['PAID', 'WAIVED'])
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
			'alert_status': AuthorityAlert.objects.filter(fine=fine).values_list('status', flat=True).first(),
		}
		for fine in qs
	]
	total_outstanding = sum(float(item['amount']) for item in records)
	return JsonResponse({'count': len(records), 'total_outstanding': round(total_outstanding, 2), 'fines': records})

def Home(request):
	return render(request,'interface/home.html')