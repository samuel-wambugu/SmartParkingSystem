import json
import uuid
import math
from decimal import Decimal
from django.http import JsonResponse, HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from django.utils import timezone
from .models import Vehicle, ParkingSlot, ParkingSession, ParkingTariff, EnforcementFine, AuthorityAlert
from payments.services import initiate_payment
from SmartParkingSystem.auth_utils import require_api_key, require_token, require_roles
from interface.models import UserProfile
from django.contrib import messages
from django.utils import timezone
 
def _bad_request(message):
	return HttpResponse(json.dumps({'error': message}), status=400, content_type='application/json')


def _not_found(message):
	return HttpResponse(json.dumps({'error': message}), status=404, content_type='application/json')


def _unauthorized(message):
	return HttpResponse(json.dumps({'error': message}), status=401, content_type='application/json')


def _get_json(request):
	try:
		return json.loads(request.body.decode() or '{}')
	except Exception:
		return None


def _session_overlaps_window(entry_time, exit_time, start_time, end_time):
	if not start_time or not end_time:
		return False
	entry = entry_time.time()
	exit = exit_time.time()
	if start_time <= end_time:
		return entry <= end_time and exit >= start_time
	return entry >= start_time or exit <= end_time


def _calculate_parking_charge(session, tariff):
	minutes = int((session.exit_time - session.entry_time).total_seconds() / 60)
	hours_charged = 0
	amount = Decimal('0.00')
	multiplier = Decimal('1.00')
	if tariff:
		grace = int(tariff.grace_period_minutes or 0)
		chargeable_minutes = max(0, minutes - grace)
		if chargeable_minutes > 0:
			hours_charged = math.ceil(chargeable_minutes / 60)
			if _session_overlaps_window(session.entry_time, session.exit_time, tariff.peak_start_time, tariff.peak_end_time):
				multiplier *= Decimal(str(tariff.peak_multiplier or 1))
			if tariff.event_start_at and tariff.event_end_at and session.entry_time <= tariff.event_end_at and session.exit_time >= tariff.event_start_at:
				multiplier *= Decimal(str(tariff.event_multiplier or 1))
			amount = (tariff.hourly_rate * Decimal(hours_charged) * multiplier).quantize(Decimal('0.01'))
	return minutes, hours_charged, amount, multiplier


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


@require_http_methods(['GET'])
@require_api_key
def list_vehicles(request):
	qs = Vehicle.objects.all().values('plate_number', 'owner_name', 'owner_phone', 'is_inside_yard', 'created_at')
	return JsonResponse(list(qs), safe=False)


@csrf_exempt
@require_http_methods(['POST'])
@require_api_key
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
@require_api_key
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

	return JsonResponse({'session_id': session.session_id, 'slot_id': slot.slot_id, 'entry_time': session.entry_time.isoformat()})


@csrf_exempt
@require_http_methods(['POST'])
@require_api_key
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
	if session.exit_time:
		return _bad_request('session already closed')
	session.exit_time = timezone.now()
	# compute pricing
	tariff = ParkingTariff.objects.filter(active=True).first()
	minutes, hours_charged, amount, multiplier = _calculate_parking_charge(session, tariff)

	slot = session.parking_slot
	slot.is_occupied = False
	slot.status = 'AVAILABLE'
	slot.save()

	if session.vehicle:
		session.vehicle.is_inside_yard = False
		session.vehicle.save()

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
		session.save(update_fields=['status', 'exit_time'])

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
@require_api_key
def list_active_sessions(request):
	qs = ParkingSession.objects.filter(status='ACTIVE').values('session_id', 'plate_number', 'parking_slot__slot_id', 'entry_time')
	return JsonResponse(list(qs), safe=False)


@require_http_methods(['GET'])
@require_api_key
def list_available_slots(request):
	qs = ParkingSlot.objects.filter(status='AVAILABLE', is_occupied=False).values('slot_id', 'location_name', 'status')
	return JsonResponse({'available_count': qs.count(), 'slots': list(qs)})


@require_http_methods(['GET'])
@require_token
@require_roles('ADMIN', 'ATTENDANT')
def list_fines(request):
	qs = EnforcementFine.objects.select_related('parking_session', 'vehicle').all().values('fine_id', 'vehicle__plate_number', 'parking_session__session_id', 'amount', 'reason', 'status', 'authority_notified_at', 'created_at')
	return JsonResponse(list(qs), safe=False)


@require_http_methods(['GET'])
@require_token
@require_roles('ADMIN', 'ATTENDANT')
def list_authority_alerts(request):
	qs = AuthorityAlert.objects.select_related('fine').all().values('alert_id', 'fine_id', 'message', 'channel', 'status', 'created_at', 'sent_at', 'acknowledged_at')
	return JsonResponse(list(qs), safe=False)


@csrf_exempt
@require_http_methods(['PATCH'])
@require_token
@require_roles('ADMIN', 'ATTENDANT')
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
@require_token
@require_roles('ADMIN', 'ATTENDANT')
def resend_authority_alert(request, alert_id):
	try:
		alert = AuthorityAlert.objects.select_related('fine').get(alert_id=alert_id)
	except AuthorityAlert.DoesNotExist:
		return _not_found('alert not found')
	alert.status = 'SENT'
	alert.sent_at = timezone.now()
	alert.save(update_fields=['status', 'sent_at'])
	return JsonResponse(_serialize_alert(alert))



