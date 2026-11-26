"""Parking allocation and settlement rules.

All multi-row writes go through ``transaction.atomic`` and lock the facility (or
slot) row so two motorists cannot take the last space at the same time.
"""
import re
import uuid
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from interface.models import AuditLog, Notification, User

from .models import (AttendantAssignment, AuthorityAlert, EnforcementFine,
                     ParkingLocation, ParkingSession, ParkingSlot,
                     ParkingTariff, Vehicle)

PLATE_PATTERN = re.compile(r'^[A-Z0-9]{4,12}$')


class SessionError(Exception):
    """A refusal that maps directly to an API error response."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


def normalize_plate(value):
    plate = re.sub(r'[\s\-]', '', str(value or '')).upper()
    if not PLATE_PATTERN.match(plate) or not any(character.isdigit() for character in plate):
        raise SessionError('Enter a valid vehicle registration, for example KDA 123A', 422)
    return plate


def active_sessions_for(location):
    return ParkingSession.objects.filter(status__in=ParkingSession.ACTIVE_STATUSES).filter(
        Q(location=location) | Q(parking_slot__location=location)
    ).distinct()


def facility_availability(location):
    capacity = location.effective_capacity
    occupied = active_sessions_for(location).count()
    return {
        'capacity': capacity,
        'occupied': occupied,
        'available': max(0, capacity - occupied),
        'is_open': location.is_open_now(),
    }


def resolve_rate(location):
    if location is not None and location.hourly_rate is not None:
        return location.hourly_rate
    tariff = ParkingTariff.objects.filter(active=True).first()
    return tariff.hourly_rate if tariff else Decimal('0.00')


def _notify(user, kind, title, body='', data=None):
    if user is None or not user.is_active:
        return
    Notification.objects.create(
        recipient=user, kind=kind, title=title, body=body, data=data or {},
    )


def notify_facility(location, kind, title, body='', data=None, include_admins=True):
    """In-app notification fan-out for a facility's attendants and administrators."""
    recipients = []
    if location is not None:
        recipients = list(
            User.objects.filter(
                facility_assignments__location=location,
                facility_assignments__is_active=True,
                is_active=True,
            ).distinct()
        )
    if include_admins:
        recipients += list(User.objects.filter(role__in=[User.Role.ADMIN, User.Role.COUNTY_ADMIN], is_active=True))
    seen = set()
    for user in recipients:
        if user.pk in seen:
            continue
        seen.add(user.pk)
        _notify(user, kind, title, body, data)


def serialize_session(session):
    from payments.services import amount_breakdown

    location = session.facility
    breakdown = amount_breakdown(session) if session.exit_time is None else None
    return {
        'session_id': session.session_id,
        'plate_number': session.plate_number,
        'status': session.status,
        'entry_time': session.entry_time.isoformat(),
        'exit_time': session.exit_time.isoformat() if session.exit_time else None,
        'duration_minutes': int(((session.exit_time or timezone.now()) - session.entry_time).total_seconds() / 60),
        'facility': {
            'id': location.id,
            'name': location.name,
            'category': location.category_label,
            'town': location.town,
            'address': location.address,
        } if location else None,
        'slot_id': session.parking_slot.slot_id if session.parking_slot else None,
        'hourly_rate': str(session.rate_snapshot if session.rate_snapshot is not None else resolve_rate(location)),
        'amount_due': (breakdown or {}).get('amount_due', '0.00'),
        'hours_charged': (breakdown or {}).get('hours_charged', 0),
        'paid': session.status in {'PAID', 'COMPLETED'} or session.exit_cleared,
        'exit_cleared': session.exit_cleared,
    }


def _free_slot(session):
    slot = session.parking_slot
    if slot is not None:
        slot.is_occupied = False
        if slot.status != 'OUT_OF_SERVICE':
            slot.status = 'AVAILABLE'
        slot.save(update_fields=['is_occupied', 'status'])
    if session.vehicle:
        session.vehicle.is_inside_yard = False
        session.vehicle.save(update_fields=['is_inside_yard'])


def start_session(actor, plate, location=None, slot=None):
    """Open a session, refusing duplicates and over-capacity facilities."""
    plate = normalize_plate(plate)
    with transaction.atomic():
        if slot is not None:
            slot = ParkingSlot.objects.select_for_update().get(pk=slot.pk)
            location = slot.location or location
            if slot.is_occupied or slot.status != 'AVAILABLE':
                raise SessionError('that parking space is no longer available', 409)
        if location is not None:
            location = ParkingLocation.objects.select_for_update().get(pk=location.pk)
            if not location.is_active or location.status != 'OPEN':
                raise SessionError('this parking facility is not open', 409)
            if not location.is_open_now():
                raise SessionError('this parking facility is outside its operating hours', 409)
            capacity = location.effective_capacity
            occupied = active_sessions_for(location).count()
            if capacity <= occupied:
                raise SessionError('this parking facility is full', 409)
            if slot is None:
                slot = ParkingSlot.objects.select_for_update().filter(
                    location=location, status='AVAILABLE', is_occupied=False,
                ).first()
        else:
            raise SessionError('choose a parking facility', 422)

        if ParkingSession.objects.filter(
            plate_number=plate, status__in=ParkingSession.ACTIVE_STATUSES,
        ).exists():
            raise SessionError('this vehicle already has an active parking session', 409)

        vehicle = Vehicle.objects.filter(plate_number=plate).first()
        if vehicle is None:
            vehicle = Vehicle.objects.create(
                plate_number=plate,
                owner=actor if getattr(actor, 'role', None) == User.Role.MOTORIST else None,
                owner_name=actor.get_full_name() if actor else '',
            )
        elif vehicle.owner_id is None and getattr(actor, 'role', None) == User.Role.MOTORIST:
            vehicle.owner = actor
            vehicle.save(update_fields=['owner'])

        session = ParkingSession.objects.create(
            session_id=uuid.uuid4().hex[:12],
            vehicle=vehicle,
            plate_number=plate,
            parking_slot=slot,
            location=location,
            started_by=actor,
            rate_snapshot=resolve_rate(location),
            status='ACTIVE',
        )
        if slot is not None:
            slot.is_occupied = True
            slot.status = 'OCCUPIED'
            slot.save(update_fields=['is_occupied', 'status'])
        vehicle.is_inside_yard = True
        vehicle.save(update_fields=['is_inside_yard'])

    AuditLog.objects.create(user=actor, action=AuditLog.Action.SESSION_STARTED, detail=session.session_id)
    notify_facility(
        location, Notification.Kind.SESSION_STARTED,
        f'{plate} entered {location.name}',
        f'Session {session.session_id} started at {timezone.localtime(session.entry_time):%H:%M}.',
        {'session_id': session.session_id, 'plate_number': plate, 'facility_id': location.id},
    )
    return session


def settle_session(session, note='', actor=None):
    """Mark a session paid and released. Caller must hold the session lock."""
    if session.exit_cleared:
        raise SessionError('parking session is already settled', 409)
    now = timezone.now()
    session.exit_time = session.exit_time or now
    session.status = 'PAID'
    session.exit_cleared = True
    session.clearance_at = now
    session.save(update_fields=['exit_time', 'status', 'exit_cleared', 'clearance_at'])
    _free_slot(session)
    AuditLog.objects.create(user=actor, action=AuditLog.Action.SESSION_CLOSED, detail=session.session_id)
    notify_facility(
        session.facility, Notification.Kind.SESSION_CLOSED,
        f'{session.plate_number} exited {session.facility.name if session.facility else "parking"}',
        note or f'Session {session.session_id} was settled.',
        {'session_id': session.session_id, 'plate_number': session.plate_number},
        include_admins=False,
    )
    return session


def close_unpaid_session(session):
    """Release a space for a session that owes nothing (grace period or free)."""
    now = timezone.now()
    session.exit_time = now
    session.status = 'COMPLETED'
    session.exit_cleared = True
    session.clearance_at = now
    session.save(update_fields=['exit_time', 'status', 'exit_cleared', 'clearance_at'])
    _free_slot(session)
    return session


def request_exit(session, actor=None):
    """Motorist-initiated exit: settle free sessions, otherwise demand payment."""
    from payments.services import compute_amount_due

    if session.exit_cleared:
        raise SessionError('parking session is already settled', 409)
    amount = compute_amount_due(session)
    if amount > 0:
        raise SessionError(f'KES {amount} is still outstanding for this session', 402)
    with transaction.atomic():
        locked = ParkingSession.objects.select_for_update().get(pk=session.pk)
        if locked.exit_cleared:
            raise SessionError('parking session is already settled', 409)
        close_unpaid_session(locked)
    return locked


def attendant_facility_ids(user):
    return list(
        AttendantAssignment.objects.filter(attendant=user, is_active=True).values_list('location_id', flat=True)
    )
