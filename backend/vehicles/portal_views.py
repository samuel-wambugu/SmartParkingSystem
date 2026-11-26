"""Motorist portal and attendant console endpoints."""
import json

from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from interface.models import Notification, User
from interface.permissions import (IsAdminOrAttendant, IsMotorist, IsParkingUser,
                                   permission_classes)
from payments.models import PaymentTransaction
from payments.services import amount_breakdown, compute_amount_due, record_cash_payment

from .models import ParkingLocation, ParkingSession, Vehicle
from .services import (SessionError, attendant_facility_ids, close_unpaid_session,
                       facility_availability, normalize_plate, request_exit,
                       serialize_session, settle_session, start_session)


def _error(message, status=400):
    return JsonResponse({'error': message}, status=status)


def _payload(request):
    try:
        return json.loads(request.body.decode() or '{}')
    except Exception:
        return None


def _motorist_owns(user, session):
    if session.started_by_id == user.id:
        return True
    if session.vehicle is not None and session.vehicle.owner_id == user.id:
        return True
    return Vehicle.objects.filter(owner=user, plate_number=session.plate_number).exists()


def _staff_scope(user):
    """Return a queryset of sessions the staff user may read, or None for all."""
    if user.role in {User.Role.ADMIN, User.Role.COUNTY_ADMIN, User.Role.REVENUE_OFFICER, User.Role.ENFORCEMENT}:
        return ParkingSession.objects.all()
    if user.role == User.Role.ATTENDANT:
        ids = attendant_facility_ids(user)
        return ParkingSession.objects.filter(Q(location_id__in=ids) | Q(parking_slot__location_id__in=ids))
    if user.role == User.Role.OPERATOR_OWNER:
        return ParkingSession.objects.filter(
            Q(location__owner=user) | Q(location__isnull=True, parking_slot__location__owner=user)
        )
    return ParkingSession.objects.none()


@csrf_exempt
@require_http_methods(['GET', 'POST'])
@permission_classes([IsMotorist])
def my_vehicles(request):
    if request.method == 'GET':
        records = []
        for vehicle in Vehicle.objects.filter(owner=request.user).order_by('plate_number'):
            active = vehicle.sessions.filter(status__in=ParkingSession.ACTIVE_STATUSES).first()
            records.append({
                'plate_number': vehicle.plate_number,
                'vehicle_type': vehicle.vehicle_type,
                'active_session': serialize_session(active) if active else None,
            })
        return JsonResponse({'vehicles': records})

    data = _payload(request)
    if data is None:
        return _error('invalid json')
    try:
        plate = normalize_plate(data.get('plate_number'))
    except SessionError as exc:
        return _error(exc.message, exc.status)
    vehicle = Vehicle.objects.filter(plate_number=plate).first()
    if vehicle is not None and vehicle.owner_id not in (None, request.user.id):
        return _error('that vehicle is registered to another account', status=409)
    if vehicle is None:
        vehicle = Vehicle.objects.create(
            plate_number=plate,
            owner=request.user,
            vehicle_type=(data.get('vehicle_type') or 'CAR').upper(),
            owner_name=request.user.get_full_name(),
            owner_phone=getattr(getattr(request.user, 'profile', None), 'phone_number', ''),
        )
    else:
        vehicle.owner = request.user
        vehicle.save(update_fields=['owner'])
    return JsonResponse({'plate_number': vehicle.plate_number, 'vehicle_type': vehicle.vehicle_type}, status=201)


@csrf_exempt
@require_http_methods(['DELETE'])
@permission_classes([IsMotorist])
def delete_my_vehicle(request, plate_number):
    try:
        plate = normalize_plate(plate_number)
    except SessionError as exc:
        return _error(exc.message, exc.status)
    vehicle = Vehicle.objects.filter(plate_number=plate, owner=request.user).first()
    if vehicle is None:
        return _error('vehicle not found', status=404)
    if vehicle.sessions.filter(status__in=ParkingSession.ACTIVE_STATUSES).exists():
        return _error('this vehicle has an active parking session', status=409)
    vehicle.delete()
    return JsonResponse({'deleted': plate})


@csrf_exempt
@require_http_methods(['POST'])
@permission_classes([IsParkingUser, IsMotorist])
def start_session_view(request):
    data = _payload(request)
    if data is None:
        return _error('invalid json')
    location_id = data.get('facility_id') or data.get('location_id')
    plate = data.get('plate_number')
    if not location_id:
        return _error('facility_id is required')
    if not plate:
        return _error('plate_number is required')
    location = ParkingLocation.objects.filter(pk=location_id).first()
    if location is None:
        return _error('parking facility not found', status=404)
    try:
        session = start_session(request.user, plate, location=location)
    except SessionError as exc:
        return _error(exc.message, exc.status)
    return JsonResponse(serialize_session(session), status=201)


@require_http_methods(['GET'])
@permission_classes([IsMotorist])
def my_sessions(request):
    sessions = ParkingSession.objects.filter(
        Q(started_by=request.user) | Q(vehicle__owner=request.user) | Q(plate_number__in=Vehicle.objects.filter(owner=request.user).values('plate_number'))
    ).select_related('location', 'parking_slot').distinct()
    state = (request.GET.get('status') or '').lower()
    if state == 'active':
        sessions = sessions.filter(status__in=ParkingSession.ACTIVE_STATUSES)
    elif state in {'history', 'closed'}:
        sessions = sessions.exclude(status__in=ParkingSession.ACTIVE_STATUSES)
    sessions = sessions[:100]
    return JsonResponse({'sessions': [serialize_session(session) for session in sessions]})


def _readable_session(user, session_id):
    session = ParkingSession.objects.select_related('location', 'parking_slot', 'vehicle').filter(pk=session_id).first()
    if session is None:
        return None
    if user.role == User.Role.MOTORIST:
        return session if _motorist_owns(user, session) else None
    return session if _staff_scope(user).filter(pk=session.pk).exists() else None


@require_http_methods(['GET'])
@permission_classes([IsParkingUser, IsMotorist])
def session_detail(request, session_id):
    session = _readable_session(request.user, session_id)
    if session is None:
        return _error('parking session not found', status=404)
    return JsonResponse(serialize_session(session))


@require_http_methods(['GET'])
@permission_classes([IsParkingUser, IsMotorist])
def session_quote(request, session_id):
    session = _readable_session(request.user, session_id)
    if session is None:
        return _error('parking session not found', status=404)
    breakdown = amount_breakdown(session)
    breakdown.update({
        'session_id': session.session_id,
        'plate_number': session.plate_number,
        'status': session.status,
        'entry_time': session.entry_time.isoformat(),
        'paid': session.status in {'PAID', 'COMPLETED'} or session.exit_cleared,
    })
    return JsonResponse(breakdown)


@csrf_exempt
@require_http_methods(['POST'])
@permission_classes([IsMotorist])
def motorist_exit(request, session_id):
    session = _readable_session(request.user, session_id)
    if session is None:
        return _error('parking session not found', status=404)
    try:
        closed = request_exit(session, request.user)
    except SessionError as exc:
        payload = {'error': exc.message}
        if exc.status == 402:
            payload['amount_due'] = str(compute_amount_due(session))
        return JsonResponse(payload, status=exc.status)
    return JsonResponse(serialize_session(closed))


@require_http_methods(['GET'])
@permission_classes([IsMotorist])
def my_payments(request):
	"""Receipts for the signed-in motorist, verified transactions labelled honestly."""
	payments = PaymentTransaction.objects.filter(
		Q(parking_session__vehicle__owner=request.user) | Q(parking_session__started_by=request.user)
	).select_related('parking_session__location').distinct()[:100]
	records = [
		{
			'transaction_id': payment.transaction_id,
			'receipt_number': payment.provider_reference or payment.transaction_id,
			'session_id': payment.parking_session.session_id,
			'plate_number': payment.parking_session.plate_number,
			'facility': payment.parking_session.facility.name if payment.parking_session.facility else None,
			'amount': str(payment.amount),
			'method': payment.provider,
			'status': payment.status,
			'created_at': payment.created_at.isoformat(),
			'paid_at': payment.completed_at.isoformat() if payment.completed_at else None,
		}
		for payment in payments
	]
	return JsonResponse({'payments': records})


@csrf_exempt
@require_http_methods(['POST'])
@permission_classes([IsParkingUser, IsMotorist])
def session_exit(request, session_id):
	"""Single exit route: motorists release their own session, staff confirm exits."""
	if request.user.role == User.Role.MOTORIST:
		return motorist_exit(request, session_id)
	return staff_exit(request, session_id)


@require_http_methods(['GET'])
@permission_classes([IsAdminOrAttendant])
def attendant_facilities(request):
    from .facility_views import serialize_facility
    if request.user.role in {User.Role.ADMIN, User.Role.COUNTY_ADMIN}:
        locations = ParkingLocation.objects.filter(is_active=True)
    else:
        ids = attendant_facility_ids(request.user)
        locations = ParkingLocation.objects.filter(id__in=ids, is_active=True)
    return JsonResponse({'facilities': [serialize_facility(location) for location in locations]})


@require_http_methods(['GET'])
@permission_classes([IsAdminOrAttendant])
def attendant_sessions(request):
    sessions = _staff_scope(request.user).filter(status__in=ParkingSession.ACTIVE_STATUSES)
    sessions = sessions.select_related('location', 'parking_slot', 'vehicle')[:200]
    records = []
    for session in sessions:
        item = serialize_session(session)
        if session.vehicle and session.vehicle.owner:
            item['owner_username'] = session.vehicle.owner.username
        records.append(item)
    return JsonResponse({'sessions': records, 'count': len(records)})


@csrf_exempt
@require_http_methods(['POST'])
@permission_classes([IsAdminOrAttendant])
def record_cash(request, session_id):
    """Record a cash collection for a session the caller is responsible for."""
    session = _readable_session(request.user, session_id)
    if session is None:
        return _error('parking session not found', status=404)
    data = _payload(request) or {}
    with transaction.atomic():
        locked = ParkingSession.objects.select_for_update().select_related('location', 'vehicle').get(pk=session.pk)
        if locked.status in {'PAID', 'COMPLETED'} or locked.exit_cleared:
            return _error('parking session is already settled', status=409)
        amount = compute_amount_due(locked)
        if amount <= 0:
            close_unpaid_session(locked)
            return JsonResponse({'session_id': locked.session_id, 'status': locked.status, 'amount': '0.00'})
        try:
            payment = record_cash_payment(locked, amount, request.user, note=str(data.get('note') or '')[:200])
        except ValueError as exc:
            return _error(str(exc), status=409)
        settle_session(locked, note='Cash payment recorded', actor=request.user)
    return JsonResponse({
        'transaction_id': payment.transaction_id,
        'receipt_number': payment.provider_reference,
        'session_id': locked.session_id,
        'plate_number': locked.plate_number,
        'amount': str(payment.amount),
        'method': 'CASH',
        'recorded_by': request.user.username,
        'paid_at': payment.completed_at.isoformat(),
        'facility': locked.facility.name if locked.facility else None,
    }, status=201)


@csrf_exempt
@require_http_methods(['POST'])
@permission_classes([IsAdminOrAttendant])
def staff_exit(request, session_id):
    """Confirm a vehicle exit. Unpaid sessions are refused with the amount due."""
    session = _readable_session(request.user, session_id)
    if session is None:
        return _error('parking session not found', status=404)
    if session.exit_cleared:
        return JsonResponse(serialize_session(session))
    with transaction.atomic():
        locked = ParkingSession.objects.select_for_update().select_related('location', 'vehicle').get(pk=session.pk)
        if locked.exit_cleared:
            return JsonResponse(serialize_session(locked))
        amount = compute_amount_due(locked)
        if amount > 0:
            if not locked.exit_time:
                locked.exit_time = timezone.now()
                locked.status = 'PENDING_PAYMENT'
                locked.save(update_fields=['exit_time', 'status'])
            return JsonResponse({
                'error': f'KES {amount} is outstanding. Record a payment before releasing the vehicle.',
                'amount_due': str(amount),
                'session_id': locked.session_id,
            }, status=402)
        close_unpaid_session(locked)
    return JsonResponse(serialize_session(locked))


@require_http_methods(['GET'])
@permission_classes([IsAdminOrAttendant])
def cash_collections(request):
    """Today's cash collections for the caller's scope."""
    start = timezone.make_aware(timezone.datetime.combine(timezone.localdate(), timezone.datetime.min.time()))
    payments = PaymentTransaction.objects.filter(
        provider='CASH', status='SUCCESS', completed_at__gte=start,
    ).select_related('parking_session__location')
    if request.user.role == User.Role.ATTENDANT:
        ids = attendant_facility_ids(request.user)
        payments = payments.filter(
            Q(parking_session__location_id__in=ids) | Q(parking_session__parking_slot__location_id__in=ids)
        )
    records = [
        {
            'transaction_id': payment.transaction_id,
            'receipt_number': payment.provider_reference,
            'plate_number': payment.parking_session.plate_number,
            'facility': payment.parking_session.facility.name if payment.parking_session.facility else None,
            'amount': str(payment.amount),
            'paid_at': payment.completed_at.isoformat() if payment.completed_at else None,
        }
        for payment in payments[:200]
    ]
    total = sum((float(record['amount']) for record in records), 0.0)
    return JsonResponse({'date': timezone.localdate().isoformat(), 'total': round(total, 2), 'collections': records})
