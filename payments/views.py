import json
import uuid
from django.http import JsonResponse, HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .models import PaymentTransaction
from vehicles.models import EnforcementFine, AuthorityAlert
from django.utils import timezone
from .services import initiate_payment, finalize_payment
from SmartParkingSystem.auth_utils import require_api_key, require_token, require_roles


def _json_error(message, status=400):
	return HttpResponse(json.dumps({'error': message}), status=status, content_type='application/json')


def _escalate_to_fine(tx, reason):
	session = tx.parking_session
	fine, created = EnforcementFine.objects.get_or_create(
		parking_session=session,
		defaults={
			'fine_id': uuid.uuid4().hex[:20],
			'vehicle': session.vehicle,
			'amount': tx.amount,
			'reason': reason,
			'status': 'ESCALATED',
			'authority_notified_at': timezone.now(),
		},
	)
	if not created:
		fine.status = 'ESCALATED'
		fine.authority_notified_at = timezone.now()
		fine.save(update_fields=['status', 'authority_notified_at'])
	AuthorityAlert.objects.get_or_create(
		fine=fine,
		defaults={
			'alert_id': uuid.uuid4().hex[:20],
			'message': f'Unpaid parking payment for session {session.session_id} was {tx.status.lower()}',
			'channel': 'enforcement_app',
			'status': 'SENT',
			'sent_at': timezone.now(),
		},
	)
	session.status = 'ENFORCEMENT_ALERTED'
	session.save(update_fields=['status'])
	return fine


@csrf_exempt
@require_http_methods(['POST'])
@require_api_key
def initiate_payment_request(request):
	try:
		data = json.loads(request.body.decode() or '{}')
	except Exception:
		return _json_error('invalid json')
	parking_session_id = data.get('parking_session_id')
	provider = data.get('provider', 'MPESA')
	phone_number = data.get('phone_number')
	amount = data.get('amount')
	number_plate = data.get('number_plate')
	if not parking_session_id or not phone_number or not amount or number_plate is None:
		return _json_error('parking_session_id, phone_number, amount and number plate  are required')
	try:
		from vehicles.models import ParkingSession
		session = ParkingSession.objects.get(session_id=parking_session_id)
	except ParkingSession.DoesNotExist:
		return _json_error('parking session not found', status=404)
	if session.vehicle.plate_number != number_plate:
		return _json_error('Number plate Does not match the parking session', status=404)
	try:
		payment = initiate_payment(session, amount, phone_number,number_plate ,provider=provider)
	except ValueError as exc:
		return _json_error(str(exc), status=422)
	return JsonResponse({
		'transaction_id': payment.transaction_id,
		'provider': payment.provider,
		'provider_reference': payment.provider_reference,
		'status': payment.status,
		'checkout_request_id': payment.checkout_request_id,
		'request_payload': payment.request_payload,
	})


@csrf_exempt
@require_http_methods(['POST'])
@require_api_key
def notify_payment(request):
	try:
		data = json.loads(request.body.decode() or '{}')
	except Exception:
		return _json_error('invalid json')
	txid = data.get('transaction_id')
	status = data.get('status')
	if not txid or not status:
		return _json_error('transaction_id and status are required')
	try:
		tx = PaymentTransaction.objects.get(transaction_id=txid)
	except PaymentTransaction.DoesNotExist:
		return _json_error('transaction not found', status=404)
	if status not in dict(PaymentTransaction.STATUS_CHOICES):
		return _json_error('invalid status', status=422)
	response_payload = data.get('response_payload')
	provider_reference = data.get('provider_reference') or data.get('mpesa_receipt_number')
	finalize_payment(tx, status, provider_reference=provider_reference, response_payload=response_payload)

	# if success, mark parking session as PAID
	if status == 'SUCCESS':
		sess = tx.parking_session
		sess.status = 'PAID'
		sess.save()
	elif status in {'FAILED', 'CANCELED'}:
		_escalate_to_fine(tx, f'payment {status.lower()}')

	return JsonResponse({'transaction_id': tx.transaction_id, 'status': tx.status})


@require_http_methods(['GET'])
@require_token
@require_roles('ADMIN')
def get_transaction(request, txid):
	try:
		tx = PaymentTransaction.objects.get(transaction_id=txid)
	except PaymentTransaction.DoesNotExist:
		return _json_error('transaction not found', status=404)
	return JsonResponse({
		'transaction_id': tx.transaction_id,
		'provider': tx.provider,
		'provider_reference': tx.provider_reference,
		'amount': str(tx.amount),
		'status': tx.status,
		'phone_number': tx.phone_number,
		'parking_session': tx.parking_session.session_id,
	})


@require_http_methods(['GET'])
@require_token
@require_roles('ADMIN')
def list_transactions(request):
	qs = PaymentTransaction.objects.values('transaction_id', 'provider', 'provider_reference', 'amount', 'phone_number', 'status', 'created_at')
	return JsonResponse(list(qs), safe=False)
