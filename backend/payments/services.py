import math
import uuid
from decimal import Decimal
from django.utils import timezone
from django.contrib import messages
from .models import PaymentTransaction
from .providers import get_payment_provider_client, PaymentProviderError


def _build_checkout_request_id():
	return uuid.uuid4().hex


TERMINAL_STATUSES = {'SUCCESS', 'FAILED', 'CANCELED'}


def compute_amount_due(parking_session, until=None):
	"""Server-side amount owed for a session, never taken from the client.

	The rate snapshotted when the session started wins, then the facility rate,
	then the globally active tariff. Grace/peak/event rules come from the tariff.
	"""
	from vehicles.models import ParkingTariff
	from vehicles.pricing import calculate_charge

	exit_time = parking_session.exit_time or until or timezone.now()
	tariff = ParkingTariff.objects.filter(active=True).first()
	location = parking_session.facility
	rate = parking_session.rate_snapshot
	if rate is None and location is not None:
		rate = location.hourly_rate
	_, _, amount, _ = calculate_charge(parking_session.entry_time, exit_time, tariff=tariff, rate=rate)
	return amount


def amount_breakdown(parking_session, until=None):
	"""Quote a session: rate, hours, multiplier and total, all server-side."""
	from vehicles.models import ParkingTariff
	from vehicles.pricing import calculate_charge

	until = until or timezone.now()
	location = parking_session.facility
	tariff = ParkingTariff.objects.filter(active=True).first()
	rate = parking_session.rate_snapshot
	if rate is None and location is not None:
		rate = location.hourly_rate
	minutes, hours_charged, amount, multiplier = calculate_charge(
		parking_session.entry_time, until, tariff=tariff, rate=rate,
	)
	return {
		'minutes': minutes,
		'hours_charged': hours_charged,
		'hourly_rate': str(rate if rate is not None else Decimal('0.00')),
		'multiplier': str(multiplier),
		'amount_due': str(amount),
	}


def record_cash_payment(parking_session, amount, actor, note=''):
	"""Record a cash collection by an authorized attendant, exactly once."""
	if parking_session.status in {'PAID', 'COMPLETED'} or parking_session.exit_cleared:
		raise ValueError('parking session is already settled')
	if amount is None or Decimal(str(amount)) <= 0:
		raise ValueError('cash amount must be greater than zero')
	checkout_request_id = _build_checkout_request_id()
	return PaymentTransaction.objects.create(
		transaction_id=uuid.uuid4().hex[:20],
		parking_session=parking_session,
		provider='CASH',
		provider_reference=f'CASH-{uuid.uuid4().hex[:10].upper()}',
		amount=Decimal(str(amount)).quantize(Decimal('0.01')),
		phone_number=(parking_session.vehicle.owner_phone if parking_session.vehicle and parking_session.vehicle.owner_phone else ''),
		checkout_request_id=checkout_request_id,
		status='SUCCESS',
		request_payload={
			'provider': 'CASH',
			'parking_session': parking_session.session_id,
			'recorded_by': actor.username if actor else None,
			'note': note,
		},
		initiated_at=timezone.now(),
		completed_at=timezone.now(),
	)


def initiate_payment(parking_session, amount, phone_number,provider='MPESA'):
	provider = provider.upper()
	transaction_id = uuid.uuid4().hex[:20]
	checkout_request_id = _build_checkout_request_id()
	request_payload = {
		'provider': provider,
		'parking_session': parking_session.session_id,
		'amount': str(Decimal(amount)),
		'phone_number': phone_number,
		'checkout_request_id': checkout_request_id,
	}

	if provider == 'MPESA':
		request_payload['merchant_reference'] = f'PARK-{parking_session.session_id}'
		request_payload['account_reference'] = parking_session.plate_number
		status = 'PROCESSING'
		provider_reference = f'MPESA-{checkout_request_id[:12]}'
	elif provider == 'CARD':
		request_payload['redirect_url'] = f'https://payments.local/checkout/{transaction_id}'
		status = 'PROCESSING'
		provider_reference = f'CARD-{checkout_request_id[:12]}'
	else:
		raise ValueError('unsupported provider')

	provider_client = get_payment_provider_client(provider)
	try:
		provider_response = provider_client.create_payment(request_payload)
	except PaymentProviderError as exc:
		raise ValueError(str(exc)) from exc
	provider_reference = provider_response.get('provider_reference') or provider_response.get('transaction_reference') or provider_reference
	request_payload['provider_response'] = provider_response
	status = provider_response.get('status', status)

	return PaymentTransaction.objects.create(
		transaction_id=transaction_id,
		parking_session=parking_session,
		provider=provider,
		provider_reference=provider_reference,
		amount=amount,
		phone_number=phone_number,
		checkout_request_id=checkout_request_id,
		status=status,
		request_payload=request_payload,
		response_payload=provider_response,
		initiated_at=timezone.now(),
	)


def finalize_payment(transaction, status, provider_reference=None, response_payload=None):
	"""Apply a provider status exactly once. Returns True when state changed.

	A repeated notification for the same status is a no-op (idempotent), and a
	finalised transaction can never be moved to a different terminal status.
	"""
	if status not in dict(PaymentTransaction.STATUS_CHOICES):
		raise ValueError('invalid payment status')
	if transaction.status == status:
		return False
	if transaction.status in TERMINAL_STATUSES:
		raise ValueError(f'payment already finalised as {transaction.status}')
	transaction.status = status
	if provider_reference is not None:
		transaction.provider_reference = provider_reference
	if response_payload is not None:
		transaction.response_payload = response_payload
	if status == 'SUCCESS':
		transaction.completed_at = timezone.now()
	transaction.save(update_fields=['status', 'provider_reference', 'response_payload', 'completed_at'])
	return True
