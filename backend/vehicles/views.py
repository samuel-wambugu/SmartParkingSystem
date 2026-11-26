import json
import uuid
import math
from decimal import Decimal
from django.http import JsonResponse, HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from rest_framework.permissions import AllowAny
from django.utils import timezone
from interface.permissions import (
	permission_classes, IsAdmin, IsAdminOrAttendant, IsAdminOrEnforcement,
	IsAdminOrOwner, IsOperatorOwner, IsParkingUser, owner_queryset,
)
from interface.models import AuditLog
from interface.security import audit
from .models import Vehicle, ParkingLocation, ParkingSlot, ParkingSession, ParkingTariff, EnforcementFine, AuthorityAlert
from .pricing import calculate_charge
from payments.services import initiate_payment
from SmartParkingSystem.auth_utils import require_roles
 
def _bad_request(message):
	return HttpResponse(json.dumps({'error': message}), status=400, content_type='application/json')


def _not_found(message):
	return HttpResponse(json.dumps({'error': message}), status=404, content_type='application/json')


def _get_json(request):
	try:
		return json.loads(request.body.decode() or '{}')
	except Exception:
		return None


def _format_decimal(value):
	return str(value.quantize(Decimal('0.01')))


def _create_enforcement_case(session, amount_due, reason):
	fine = EnforcementFine.objects.create(
		fine_id=uuid.uuid4().hex[:20],
		parking_session=session,
		vehicle=session.vehicle,
		amount=amount_due,
		reason=reason,
		status='ESCALATED',
		authority_notified_at=timezone.now(),
	)
	AuthorityAlert.objects.create(
		alert_id=uuid.uuid4().hex[:20],
		fine=fine,
		message=f'Unpaid parking detected for plate {session.plate_number} in slot {session.parking_slot.slot_id}',
		status='SENT',
		sent_at=timezone.now(),
	)
	session.status = 'ENFORCEMENT_ALERTED'
	session.save(update_fields=['status'])
	return fine


def _serialize_alert(alert):
	return {
		'alert_id': alert.alert_id,
		'fine_id': alert.fine_id,
		'message': alert.message,
		'channel': alert.channel,
		'status': alert.status,
		'created_at': alert.created_at.isoformat(),
		'sent_at': alert.sent_at.isoformat() if alert.sent_at else None,
		'acknowledged_at': alert.acknowledged_at.isoformat() if alert.acknowledged_at else None,
	}


def _location_rate(location):
	if location and location.hourly_rate is not None:
		return location.hourly_rate
	tariff = ParkingTariff.objects.filter(active=True).first()
	return tariff.hourly_rate if tariff else Decimal('0.00')


@require_http_methods(['GET'])
@permission_classes([IsParkingUser])
def list_parking_locations(request):
	locations = ParkingLocation.objects.filter(is_active=True).prefetch_related('slots')
	locations = owner_queryset(locations, request.user)
	town = (request.GET.get('town') or '').strip()
	if town:
		locations = locations.filter(town__icontains=town)
	try:
		latitude = float(request.GET['latitude']) if request.GET.get('latitude') else None
		longitude = float(request.GET['longitude']) if request.GET.get('longitude') else None
		radius_km = max(0.1, min(float(request.GET.get('radius_km', '10')), 100))
	except ValueError:
		return _bad_request('latitude, longitude and radius_km must be numbers')
	results = []
	for location in locations:
		if latitude is not None and longitude is not None:
			lat_delta = (float(location.latitude) - latitude) * 111
			lon_delta = (float(location.longitude) - longitude) * 111
			distance_km = math.sqrt(lat_delta ** 2 + lon_delta ** 2)
			if distance_km > radius_km:
				continue
		else:
			distance_km = None
		slots = list(location.slots.all())
		available = sum(1 for slot in slots if slot.status == 'AVAILABLE' and not slot.is_occupied)
		results.append({
			'id': location.id,
			'name': location.name,
			'owner_type': location.owner_type,
			'town': location.town,
			'address': location.address,
			'latitude': str(location.latitude),
			'longitude': str(location.longitude),
			'directions_url': location.directions_url,
			'hourly_rate': str(_location_rate(location)),
			'total_slots': len(slots),
			'available_slots': available,
			'slots': [
				{'slot_id': slot.slot_id, 'status': slot.status}
				for slot in slots
				if slot.status == 'AVAILABLE' and not slot.is_occupied
			],
			'distance_km': round(distance_km, 2) if distance_km is not None else None,
		})
	results.sort(key=lambda item: item['distance_km'] if item['distance_km'] is not None else item['hourly_rate'])
	return JsonResponse({'locations': results}, safe=False)


@require_http_methods(['GET'])
@permission_classes([AllowAny])
def lookup_session_by_plate(request):
	plate = (request.GET.get('plate') or '').strip().upper()
	if not plate:
		return _bad_request('plate is required')
	try:
		session = ParkingSession.objects.select_related('parking_slot', 'parking_slot__location').get(
			plate_number=plate,
			status__in=['ACTIVE', 'PENDING_PAYMENT', 'ENFORCEMENT_ALERTED'],
		)
	except ParkingSession.DoesNotExist:
		return _not_found('active parking session not found')
	now = session.exit_time or timezone.now()
	minutes = max(0, int((now - session.entry_time).total_seconds() / 60))
	rate = _location_rate(session.parking_slot.location)
	amount = (rate * Decimal(math.ceil(minutes / 60))).quantize(Decimal('0.01')) if minutes else Decimal('0.00')
	return JsonResponse({
		'session_id': session.session_id,
		'plate_number': session.plate_number,
		'zone': session.parking_slot.location.name if session.parking_slot.location else session.parking_slot.location_name,
		'entry_time': session.entry_time.isoformat(),
		'rate': str(rate),
		'total': str(amount),
		'paid': session.status == 'PAID' or session.exit_cleared,
		'status': session.status,
	})


@require_http_methods(['GET'])
@permission_classes([IsAdminOrAttendant])
def list_vehicles(request):
	qs = Vehicle.objects.all().values('plate_number', 'owner_name', 'owner_phone', 'is_inside_yard', 'created_at')
	return JsonResponse(list(qs), safe=False)


@csrf_exempt
@require_http_methods(['POST'])
@permission_classes([IsAdminOrAttendant])
def register_vehicle(request):
	data = _get_json(request)
	if data is None:
		return _bad_request('invalid json')
	plate = data.get('plate_number')
	if not plate:
		return _bad_request('plate_number is required')
	vehicle, created = Vehicle.objects.get_or_create(plate_number=plate, defaults={
		'owner_name': data.get('owner_name'),
		'owner_phone': data.get('owner_phone'),
	})
	payload = {
		'plate_number': vehicle.plate_number,
		'owner_name': vehicle.owner_name,
		'owner_phone': vehicle.owner_phone,
		'is_inside_yard': vehicle.is_inside_yard,
		'created': created,
	}
	return JsonResponse(payload)


@csrf_exempt
@require_http_methods(['POST'])
@permission_classes([IsAdminOrAttendant])
def start_parking_session(request):
	data = _get_json(request)
	if data is None:
		return _bad_request('invalid json')
	plate = data.get('plate_number')
	slot_id = data.get('slot_id')
	if not plate:
		return _bad_request('plate_number is required')

	vehicle, _ = Vehicle.objects.get_or_create(plate_number=plate)

	# choose slot
	slot = None
	if slot_id:
		try:
			slot = ParkingSlot.objects.get(slot_id=slot_id)
		except ParkingSlot.DoesNotExist:
			return _bad_request('slot not found')
		if slot.is_occupied or slot.status != 'AVAILABLE':
			return _bad_request('slot not available')
	else:
		slot = ParkingSlot.objects.filter(status='AVAILABLE', is_occupied=False).first()
		if not slot:
			return _bad_request('no available slots')

	session_id = uuid.uuid4().hex[:12]
	session = ParkingSession.objects.create(
		session_id=session_id,
		vehicle=vehicle,
		plate_number=plate,
		parking_slot=slot,
		entry_time=timezone.now(),
		status='ACTIVE',
	)
	slot.is_occupied = True
	slot.status = 'OCCUPIED'
	slot.save()
	vehicle.is_inside_yard = True
	vehicle.save()

	return JsonResponse({
		'session_id': session.session_id,
		'access_token': session.access_token,
		'slot_id': slot.slot_id,
		'location_id': slot.location_id,
		'entry_time': session.entry_time.isoformat(),
	})


@require_http_methods(['GET'])
@permission_classes([IsAdminOrOwner])
def get_public_session(request, session_id):
	access_token = request.GET.get('access_token')
	if not access_token:
		return _bad_request('access_token is required')
	try:
		session = ParkingSession.objects.select_related('parking_slot', 'parking_slot__location').get(
			session_id=session_id,
			access_token=access_token,
		)
	except ParkingSession.DoesNotExist:
		return _not_found('session not found')
	if request.user.role == 'OPERATOR_OWNER' and session.parking_slot.location.owner_id != request.user.id:
		return _not_found('session not found')
	now = session.exit_time or timezone.now()
	minutes = max(0, int((now - session.entry_time).total_seconds() / 60))
	tariff = ParkingTariff.objects.filter(active=True).first()
	rate = _location_rate(session.parking_slot.location)
	grace = int(tariff.grace_period_minutes or 0) if tariff else 0
	chargeable = max(0, minutes - grace)
	amount = (rate * Decimal(math.ceil(chargeable / 60))).quantize(Decimal('0.01')) if chargeable else Decimal('0.00')
	return JsonResponse({
		'session_id': session.session_id,
		'plate_number': session.plate_number,
		'slot_id': session.parking_slot.slot_id,
		'location_name': session.parking_slot.location.name if session.parking_slot.location else session.parking_slot.location_name,
		'entry_time': session.entry_time.isoformat(),
		'exit_time': session.exit_time.isoformat() if session.exit_time else None,
		'duration_minutes': minutes,
		'amount_due_estimate': str(amount),
		'status': session.status,
		'exit_cleared': session.exit_cleared,
	})


@csrf_exempt
@require_http_methods(['POST'])
@permission_classes([IsAdminOrAttendant])
def end_parking_session(request):
	data = _get_json(request)
	if data is None:
		return _bad_request('invalid json')
	session_id = data.get('session_id')
	if not session_id:
		return _bad_request('session_id is required')
	try:
		session = ParkingSession.objects.get(session_id=session_id)
	except ParkingSession.DoesNotExist:
		return _not_found('session not found')
	plate = (data.get('plate_number') or session.plate_number).strip().upper()
	if session.exit_time:
		return _bad_request('session already closed')
	if session.plate_number.upper() != plate:
		return _bad_request('plate_number does not match the parking session')
	session.exit_time = timezone.now()
	# compute pricing
	tariff = ParkingTariff.objects.filter(active=True).first()
	minutes, hours_charged, amount, multiplier = calculate_charge(session.entry_time, session.exit_time, tariff)

	# create payment transaction if needed
	payment = None
	if amount > 0:
		phone = data.get('phone_number') or (session.vehicle.owner_phone if session.vehicle else None)
		if phone:
			session.status = 'PENDING_PAYMENT'
			session.save(update_fields=['status', 'exit_time'])
			try:
				payment = initiate_payment(session, amount, phone, provider=data.get('provider', 'MPESA'))
			except ValueError as exc:
				return _bad_request(str(exc))
		else:
			slot = session.parking_slot
			slot.is_occupied = False
			slot.status = 'AVAILABLE'
			slot.save()
			if session.vehicle:
				session.vehicle.is_inside_yard = False
				session.vehicle.save(update_fields=['is_inside_yard'])
			fine = _create_enforcement_case(session, amount, 'vehicle left without payment')
			duration = (session.exit_time - session.entry_time).total_seconds()
			return JsonResponse({
				'session_id': session.session_id,
				'duration_seconds': int(duration),
				'exit_time': session.exit_time.isoformat(),
				'amount_due': str(amount),
				'hours_charged': hours_charged,
				'rate_multiplier': _format_decimal(multiplier),
				'fine_id': fine.fine_id,
				'authority_alerted': True,
			}, status=402)
	else:
		session.status = 'COMPLETED'
		session.exit_cleared = True
		session.clearance_at = timezone.now()
		session.save(update_fields=['status', 'exit_time', 'exit_cleared', 'clearance_at'])
		slot = session.parking_slot
		slot.is_occupied = False
		slot.status = 'AVAILABLE'
		slot.save(update_fields=['is_occupied', 'status'])
		if session.vehicle:
			session.vehicle.is_inside_yard = False
			session.vehicle.save(update_fields=['is_inside_yard'])

	duration = (session.exit_time - session.entry_time).total_seconds()
	resp = {
		'session_id': session.session_id,
		'duration_seconds': int(duration),
		'exit_time': session.exit_time.isoformat(),
		'amount_due': str(amount),
		'hours_charged': hours_charged,
		'rate_multiplier': _format_decimal(multiplier),
	}
	if payment:
		resp.update({'payment_transaction_id': payment.transaction_id, 'payment_status': payment.status})
	return JsonResponse(resp)


@require_http_methods(['GET'])
@permission_classes([IsAdminOrAttendant, IsOperatorOwner])
def list_active_sessions(request):
	qs = owner_queryset(ParkingSession.objects.filter(status='ACTIVE'), request.user).values('session_id', 'plate_number', 'parking_slot__slot_id', 'entry_time')
	return JsonResponse(list(qs), safe=False)


@require_http_methods(['GET'])
@permission_classes([IsAdminOrAttendant, IsOperatorOwner])
def list_available_slots(request):
	qs = owner_queryset(ParkingSlot.objects.filter(status='AVAILABLE', is_occupied=False), request.user).values('slot_id', 'location_name', 'status', 'location_id')
	return JsonResponse({'available_count': qs.count(), 'slots': list(qs)})


@require_http_methods(['GET'])
@permission_classes([IsAdminOrEnforcement])
@require_roles('ADMIN', 'COUNTY_ADMIN', 'ENFORCEMENT')
def list_fines(request):
	qs = EnforcementFine.objects.select_related('parking_session', 'vehicle').all().values('fine_id', 'vehicle__plate_number', 'parking_session__session_id', 'amount', 'reason', 'status', 'authority_notified_at', 'created_at')
	return JsonResponse(list(qs), safe=False)


@require_http_methods(['GET'])
@permission_classes([IsAdminOrEnforcement])
@require_roles('ADMIN', 'COUNTY_ADMIN', 'ENFORCEMENT')
def list_authority_alerts(request):
	qs = AuthorityAlert.objects.select_related('fine').all().values('alert_id', 'fine_id', 'message', 'channel', 'status', 'created_at', 'sent_at', 'acknowledged_at')
	return JsonResponse(list(qs), safe=False)


@csrf_exempt
@require_http_methods(['PATCH'])
@permission_classes([IsAdminOrEnforcement])
@require_roles('ADMIN', 'COUNTY_ADMIN', 'ENFORCEMENT')
def acknowledge_authority_alert(request, alert_id):
	try:
		alert = AuthorityAlert.objects.select_related('fine').get(alert_id=alert_id)
	except AuthorityAlert.DoesNotExist:
		return _not_found('alert not found')
	alert.status = 'ACKNOWLEDGED'
	alert.sent_at = alert.sent_at or timezone.now()
	alert.acknowledged_at = timezone.now()
	alert.save(update_fields=['status', 'sent_at', 'acknowledged_at'])
	alert.fine.status = 'OPEN'
	alert.fine.save(update_fields=['status'])
	return JsonResponse(_serialize_alert(alert))


@csrf_exempt
@require_http_methods(['PATCH'])
@permission_classes([IsAdminOrEnforcement])
@require_roles('ADMIN', 'COUNTY_ADMIN', 'ENFORCEMENT')
def resend_authority_alert(request, alert_id):
	try:
		alert = AuthorityAlert.objects.select_related('fine').get(alert_id=alert_id)
	except AuthorityAlert.DoesNotExist:
		return _not_found('alert not found')
	alert.status = 'SENT'
	alert.sent_at = timezone.now()
	alert.save(update_fields=['status', 'sent_at'])
	return JsonResponse(_serialize_alert(alert))


@csrf_exempt
@require_http_methods(['PATCH'])
@permission_classes([IsAdminOrEnforcement])
@require_roles('ADMIN', 'COUNTY_ADMIN', 'ENFORCEMENT')
def waive_fine(request, fine_id):
	try:
		fine = EnforcementFine.objects.get(fine_id=fine_id)
	except EnforcementFine.DoesNotExist:
		return _not_found('fine not found')
	fine.status = 'WAIVED'
	fine.save(update_fields=['status'])
	audit(request, AuditLog.Action.FINE_WAIVED, request.user)
	return JsonResponse({'fine_id': fine.fine_id, 'status': fine.status})



