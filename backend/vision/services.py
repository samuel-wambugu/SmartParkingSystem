import math
import uuid
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone

from vehicles.models import AuthorityAlert, EnforcementFine, ParkingSession, ParkingSlot, ParkingTariff, Vehicle
from .models import VisionDetection


class DetectionError(ValueError):
    pass


def _text(value, field, required=False, max_length=None):
    if value is None:
        if required:
            raise DetectionError(f'{field} is required')
        return None
    value = str(value).strip()
    if required and not value:
        raise DetectionError(f'{field} is required')
    if max_length and len(value) > max_length:
        raise DetectionError(f'{field} is too long')
    return value or None


def _confidence(value):
    if value is None:
        return None
    try:
        confidence = Decimal(str(value))
    except (InvalidOperation, TypeError):
        raise DetectionError('confidence must be a number')
    if confidence < 0 or confidence > 1:
        raise DetectionError('confidence must be between 0 and 1')
    return confidence


def _observed_at(value):
    if not value:
        return timezone.now()
    parsed = timezone.datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    if timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed)
    return parsed


def apply_detection(payload):
    if not isinstance(payload, dict):
        raise DetectionError('each detection must be an object')

    camera_id = _text(payload.get('camera_id'), 'camera_id', required=True, max_length=100)
    slot_id = _text(payload.get('slot_id'), 'slot_id', max_length=12)
    plate = _text(payload.get('plate_number'), 'plate_number', max_length=12)
    plate = plate.upper() if plate else None
    object_type = _text(payload.get('object_type'), 'object_type', max_length=40) or 'vehicle'
    occupied = payload.get('occupied')
    if occupied is not None and not isinstance(occupied, bool):
        raise DetectionError('occupied must be a boolean')

    with transaction.atomic():
        detection = VisionDetection.objects.create(
            camera_id=camera_id,
            frame_id=_text(payload.get('frame_id'), 'frame_id', max_length=100) or '',
            observed_at=_observed_at(payload.get('observed_at')),
            slot_id=slot_id,
            plate_number=plate,
            object_type=object_type,
            occupied=occupied,
            confidence=_confidence(payload.get('confidence')),
            raw_payload=payload,
        )

        if slot_id and occupied is not None:
            slot = ParkingSlot.objects.filter(slot_id=slot_id).first()
            if slot:
                slot.is_occupied = occupied
                if slot.status != 'OUT_OF_SERVICE':
                    slot.status = 'OCCUPIED' if occupied else 'AVAILABLE'
                slot.save(update_fields=['is_occupied', 'status'])

        vehicle = None
        if plate and object_type == 'vehicle':
            vehicle, _ = Vehicle.objects.get_or_create(plate_number=plate)
            if occupied is not None:
                vehicle.is_inside_yard = occupied
                vehicle.save(update_fields=['is_inside_yard'])

            if slot_id and occupied is True:
                slot = ParkingSlot.objects.filter(slot_id=slot_id).first()
                active = ParkingSession.objects.filter(vehicle=vehicle, status='ACTIVE').first()
                if slot and not active:
                    active = ParkingSession.objects.create(
                        session_id=uuid.uuid4().hex[:12],
                        vehicle=vehicle,
                        plate_number=plate,
                        parking_slot=slot,
                        status='ACTIVE',
                    )
                    active.entry_time = detection.observed_at
                    active.save(update_fields=['entry_time'])

            if slot_id and occupied is False:
                active = ParkingSession.objects.filter(vehicle=vehicle, parking_slot__slot_id=slot_id, status='ACTIVE').first()
                if active:
                    active.exit_time = detection.observed_at
                    minutes = max(0, int((active.exit_time - active.entry_time).total_seconds() / 60))
                    tariff = ParkingTariff.objects.filter(active=True).first()
                    rate = active.parking_slot.location.hourly_rate if active.parking_slot.location and active.parking_slot.location.hourly_rate is not None else (tariff.hourly_rate if tariff else Decimal('0.00'))
                    grace = int(tariff.grace_period_minutes or 0) if tariff else 0
                    amount = (rate * Decimal(math.ceil(max(0, minutes - grace) / 60))).quantize(Decimal('0.01'))
                    active.status = 'ENFORCEMENT_ALERTED' if amount > 0 else 'COMPLETED'
                    active.save(update_fields=['exit_time', 'status'])
                    if amount > 0:
                        fine = EnforcementFine.objects.create(
                            fine_id=uuid.uuid4().hex[:20],
                            parking_session=active,
                            vehicle=vehicle,
                            amount=amount,
                            reason='Vehicle exited without recorded payment',
                            status='ESCALATED',
                            authority_notified_at=timezone.now(),
                        )
                        AuthorityAlert.objects.create(
                            alert_id=uuid.uuid4().hex[:20],
                            fine=fine,
                            message=f'Plate {plate} exited slot {slot_id} without payment',
                            status='SENT',
                            sent_at=timezone.now(),
                        )

    return detection, vehicle
