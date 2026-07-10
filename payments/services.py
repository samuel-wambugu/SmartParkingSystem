import uuid
from decimal import Decimal
from django.utils import timezone
from django.contrib import messages
from .models import PaymentTransaction
from .providers import get_payment_provider_client, PaymentProviderError


def _build_checkout_request_id():
	return uuid.uuid4().hex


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
	transaction.status = status
	if provider_reference is not None:
		transaction.provider_reference = provider_reference
	if response_payload is not None:
		transaction.response_payload = response_payload
	if status == 'SUCCESS':
		transaction.completed_at = timezone.now()
	transaction.save(update_fields=['status', 'provider_reference', 'response_payload', 'completed_at'])
	return transaction
