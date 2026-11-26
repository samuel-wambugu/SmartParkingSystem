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
	"""Server-side amount owed for a session, never taken from the client."""
	from vehicles.models import ParkingTariff
	from vehicles.pricing import calculate_charge

	exit_time = parking_session.exit_time or until or timezone.now()
	tariff = ParkingTariff.objects.filter(active=True).first()
	if tariff:
		_, _, amount, _ = calculate_charge(parking_session.entry_time, exit_time, tariff)
		return amount
	location = getattr(parking_session.parking_slot, 'location', None)
	if location and location.hourly_rate is not None:
		minutes = max(0, int((exit_time - parking_session.entry_time).total_seconds() / 60))
		hours_charged = math.ceil(minutes / 60) if minutes else 0
		return (location.hourly_rate * Decimal(hours_charged)).quantize(Decimal('0.01'))
	return Decimal('0.00')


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
