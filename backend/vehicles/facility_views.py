"""Parking facility discovery and management endpoints."""
import json
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.utils.dateparse import parse_time
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from rest_framework.permissions import AllowAny

from interface.models import AuditLog, User
from interface.permissions import (IsAdmin, IsAdminOrOwner, permission_classes)
from interface.security import audit
from .models import AttendantAssignment, ParkingLocation
from .services import facility_availability, notify_facility


def _error(message, status=400):
    return JsonResponse({'error': message}, status=status)


def _payload(request):
    try:
        return json.loads(request.body.decode() or '{}')
    except Exception:
        return None


def serialize_facility(location, include_staff=False):
    availability = facility_availability(location)
    data = {
        'id': location.id,
        'name': location.name,
        'category': location.owner_type,
        'category_label': location.category_label,
        'town': location.town,
        'address': location.address,
        'latitude': str(location.latitude),
        'longitude': str(location.longitude),
        'directions_url': location.directions_url,
        'hourly_rate': str(location.hourly_rate) if location.hourly_rate is not None else None,
        'capacity': availability['capacity'],
        'occupied': availability['occupied'],
        'available': availability['available'],
        'status': location.status,
        'is_active': location.is_active,
        'is_open': availability['is_open'],
        'opens_at': location.opens_at.strftime('%H:%M') if location.opens_at else None,
        'closes_at': location.closes_at.strftime('%H:%M') if location.closes_at else None,
    }
    if include_staff:
        data['attendants'] = [
            {
                'username': assignment.attendant.username,
                'name': assignment.attendant.get_full_name(),
                'phone_number': getattr(getattr(assignment.attendant, 'profile', None), 'phone_number', ''),
            }
            for assignment in location.attendant_assignments.filter(is_active=True).select_related('attendant')
        ]
        data['owner'] = location.owner.username if location.owner else None
    return data


@require_http_methods(['GET'])
@permission_classes([AllowAny])
def public_facilities(request):
    """Public discovery: only active facilities, only public information."""
    locations = ParkingLocation.objects.filter(is_active=True).prefetch_related('slots')
    query = (request.GET.get('q') or '').strip()
    if query:
        from django.db.models import Q
        locations = locations.filter(
            Q(name__icontains=query) | Q(town__icontains=query) | Q(address__icontains=query)
        )
    town = (request.GET.get('town') or '').strip()
    if town:
        locations = locations.filter(town__icontains=town)
    category = (request.GET.get('category') or '').strip().upper()
    if category in {'COUNTY', 'PRIVATE'}:
        locations = locations.filter(owner_type=category)
    results = [serialize_facility(location) for location in locations]
    if request.GET.get('available_only') in {'1', 'true', 'yes'}:
        results = [item for item in results if item['is_open'] and item['available'] > 0]
    return JsonResponse({'facilities': results, 'count': len(results)})


@require_http_methods(['GET'])
@permission_classes([IsAdminOrOwner])
def manage_facilities(request):
	"""Management list, including inactive facilities and assigned staff."""
	locations = ParkingLocation.objects.all()
	if request.user.role == User.Role.OPERATOR_OWNER:
		locations = locations.filter(owner=request.user)
	return JsonResponse({
		'facilities': [serialize_facility(location, include_staff=True) for location in locations],
	})


@require_http_methods(['GET'])
@permission_classes([AllowAny])
def public_facility_detail(request, location_id):
    location = ParkingLocation.objects.filter(pk=location_id).first()
    if location is None or not location.is_active:
        return _error('parking facility not found', status=404)
    return JsonResponse(serialize_facility(location))


@require_http_methods(['GET'])
@permission_classes([AllowAny])
def public_facility_availability(request, location_id):
    location = ParkingLocation.objects.filter(pk=location_id).first()
    if location is None or not location.is_active:
        return _error('parking facility not found', status=404)
    availability = facility_availability(location)
    availability.update({'facility_id': location.id, 'name': location.name, 'as_of': timezone.now().isoformat()})
    return JsonResponse(availability)


def _clean_facility_data(data, instance=None):
    """Validate facility input and return (values, error)."""
    def text(field, max_length, required=True):
        value = data.get(field)
        if value is None:
            if required and instance is None:
                return None, f'{field} is required'
            return (getattr(instance, field) if instance else None), None
        value = str(value).strip()
        if required and not value:
            return None, f'{field} is required'
        if len(value) > max_length:
            return None, f'{field} is too long'
        return value, None

    values = {}
    for field, max_length in (('name', 150), ('town', 100), ('address', 255)):
        value, error = text(field, max_length)
        if error:
            return None, error
        if value is not None:
            values[field] = value

    owner_type = data.get('category', data.get('owner_type'))
    if owner_type is not None:
        owner_type = str(owner_type).upper()
        if owner_type not in {'COUNTY', 'PRIVATE'}:
            return None, 'category must be COUNTY or PRIVATE'
        values['owner_type'] = owner_type
    elif instance is None:
        return None, 'category is required'

    for field in ('latitude', 'longitude'):
        raw = data.get(field)
        if raw is None:
            if instance is None:
                return None, f'{field} is required'
            continue
        try:
            values[field] = Decimal(str(raw))
        except (InvalidOperation, TypeError):
            return None, f'{field} must be a number'

    if data.get('hourly_rate') not in (None, ''):
        try:
            rate = Decimal(str(data['hourly_rate']))
        except (InvalidOperation, TypeError):
            return None, 'hourly_rate must be a number'
        if rate < 0:
            return None, 'hourly_rate cannot be negative'
        values['hourly_rate'] = rate.quantize(Decimal('0.01'))
    elif instance is None:
        values['hourly_rate'] = None

    if data.get('capacity') not in (None, ''):
        try:
            capacity = int(data['capacity'])
        except (TypeError, ValueError):
            return None, 'capacity must be a whole number'
        if capacity < 0:
            return None, 'capacity cannot be negative'
        values['capacity'] = capacity

    status = data.get('status')
    if status is not None:
        status = str(status).upper()
        if status not in dict(ParkingLocation.STATUS_CHOICES):
            return None, 'status must be OPEN, CLOSED or MAINTENANCE'
        values['status'] = status

    if 'is_active' in data:
        values['is_active'] = bool(data['is_active'])

    for field in ('opens_at', 'closes_at'):
        if field in data:
            if data[field] in (None, ''):
                values[field] = None
            else:
                parsed = parse_time(str(data[field]))
                if parsed is None:
                    return None, f'{field} must be HH:MM'
                values[field] = parsed

    if data.get('directions_url') is not None:
        values['directions_url'] = str(data['directions_url']).strip()

    return values, None


@csrf_exempt
@require_http_methods(['POST'])
@permission_classes([IsAdminOrOwner])
def create_facility(request):
    data = _payload(request)
    if data is None:
        return _error('invalid json')
    values, error = _clean_facility_data(data)
    if error:
        return _error(error, status=422)
    if request.user.role == User.Role.OPERATOR_OWNER:
        values['owner'] = request.user
        values['owner_type'] = 'PRIVATE'
    with transaction.atomic():
        location = ParkingLocation.objects.create(**values)
    audit(request, AuditLog.Action.FACILITY_CHANGED, request.user)
    return JsonResponse(serialize_facility(location, include_staff=True), status=201)


@csrf_exempt
@require_http_methods(['PATCH'])
@permission_classes([IsAdminOrOwner])
def update_facility(request, location_id):
    location = ParkingLocation.objects.filter(pk=location_id).first()
    if location is None:
        return _error('parking facility not found', status=404)
    if request.user.role == User.Role.OPERATOR_OWNER and location.owner_id != request.user.id:
        return _error('parking facility not found', status=404)
    data = _payload(request)
    if data is None:
        return _error('invalid json')
    values, error = _clean_facility_data(data, instance=location)
    if error:
        return _error(error, status=422)
    if request.user.role == User.Role.OPERATOR_OWNER:
        values.pop('owner', None)
        values['owner_type'] = 'PRIVATE'
    for field, value in values.items():
        setattr(location, field, value)
    location.save()
    audit(request, AuditLog.Action.FACILITY_CHANGED, request.user)
    return JsonResponse(serialize_facility(location, include_staff=True))


@csrf_exempt
@require_http_methods(['POST', 'DELETE'])
@permission_classes([IsAdmin])
def facility_attendants(request, location_id):
    location = ParkingLocation.objects.filter(pk=location_id).first()
    if location is None:
        return _error('parking facility not found', status=404)
    data = _payload(request) or {}
    username = str(data.get('username') or request.GET.get('username') or '').strip()
    if not username:
        return _error('username is required')
    attendant = User.objects.filter(username=username, role=User.Role.ATTENDANT).first()
    if attendant is None:
        return _error('attendant account not found', status=404)
    if request.method == 'POST':
        assignment, created = AttendantAssignment.objects.get_or_create(
            attendant=attendant, location=location, defaults={'is_active': True},
        )
        if not created and not assignment.is_active:
            assignment.is_active = True
            assignment.save(update_fields=['is_active'])
        audit(request, AuditLog.Action.ATTENDANT_ASSIGNED, request.user)
        return JsonResponse({'username': attendant.username, 'facility_id': location.id, 'assigned': True})
    AttendantAssignment.objects.filter(attendant=attendant, location=location).update(is_active=False)
    audit(request, AuditLog.Action.ATTENDANT_ASSIGNED, request.user)
    return JsonResponse({'username': attendant.username, 'facility_id': location.id, 'assigned': False})
