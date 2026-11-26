import json
import uuid
import hashlib
import hmac
from decimal import Decimal
from django.db import transaction
from django.http import JsonResponse, HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .models import PaymentTransaction , Prices
from vehicles.models import EnforcementFine, AuthorityAlert, ParkingSession
from django.utils import timezone
from django.conf import settings
from rest_framework.permissions import AllowAny
from .services import compute_amount_due, initiate_payment, finalize_payment
from SmartParkingSystem.auth_utils import require_roles
from interface.permissions import permission_classes, IsAdmin, IsAdminOrAttendant, IsAdminOrOwner, IsAdminOrRevenueOfficer, owner_queryset
from interface.models import AuditLog
from interface.security import audit



def _bad_request(message):
	return HttpResponse(json.dumps({'error': message}), status=400, content_type='application/json')


def _get_json(request):
	try:
		return json.loads(request.body.decode() or '{}')
	except Exception:
		return None

def _json_error(message, status=400):
	return HttpResponse(json.dumps({'error': message}), status=status, content_type='application/json')


def _callback_is_authentic(request):
	secret = getattr(settings, 'MPESA_CALLBACK_SECRET', '')
	signature = request.headers.get('X-MPESA-SIGNATURE', '')
	if not secret or not signature:
		return False
	expected = hmac.new(secret.encode(), request.body, hashlib.sha256).hexdigest()
	return hmac.compare_digest(signature, expected)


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
@permission_classes([AllowAny])
def initiate_payment_request(request):
	try:
		data = json.loads(request.body.decode() or '{}')
	except Exception:
		return _json_error('invalid json')
	parking_session_id = data.get('parking_session_id') or data.get('session_id')
	provider = data.get('provider', 'MPESA')
	phone_number = data.get('phone_number')
	# Any client-supplied amount is ignored: the amount is always derived here.
	number_plate = (data.get('number_plate') or data.get('plate') or '').strip().upper()
	if not parking_session_id or not phone_number:
		return _json_error('parking_session_id and phone_number are required')
	try:
		from vehicles.models import ParkingSession
		session = ParkingSession.objects.select_related('parking_slot__location').get(session_id=parking_session_id)
	except ParkingSession.DoesNotExist:
		return _json_error('parking session not found', status=404)
	number_plate = number_plate or session.plate_number.upper()
	if session.plate_number.upper() != number_plate:
		return _json_error('Number plate Does not match the parking session', status=404)
	if session.status in {'PAID', 'COMPLETED'} or session.exit_cleared:
		return _json_error('parking session is already settled', status=409)
	amount = compute_amount_due(session)
	if amount <= 0:
		return _json_error('no payment is due for this parking session', status=422)
	try:
		payment = initiate_payment(session, amount, phone_number, provider=provider)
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
@permission_classes([IsAdminOrAttendant])
def initiate_legacy_payment_request(request):
	return initiate_payment_request(request)


@csrf_exempt
@require_http_methods(['POST'])
@permission_classes([AllowAny])
def notify_payment(request):
	# Provider callbacks must carry a valid HMAC signature. Staff JWTs are also
	# accepted for manual reconciliation (and local testing without a secret).
	if not _callback_is_authentic(request):
		caller = getattr(request, 'user', None)
		if not (getattr(caller, 'is_authenticated', False) and getattr(caller, 'role', None) in {'ADMIN', 'REVENUE_OFFICER'}):
			return _json_error('unauthorized payment callback', status=403)
	data = _get_json(request)
	if data is None:
		return _json_error('invalid json')
	txid = data.get('transaction_id')
	status = data.get('status')
	if not txid or not status:
		return _json_error('transaction_id and status are required')
	if status not in dict(PaymentTransaction.STATUS_CHOICES):
		return _json_error('invalid status', status=422)
	response_payload = data.get('response_payload')
	provider_reference = data.get('provider_reference') or data.get('mpesa_receipt_number')

	with transaction.atomic():
		try:
			tx = PaymentTransaction.objects.select_for_update().select_related('parking_session').get(transaction_id=txid)
		except PaymentTransaction.DoesNotExist:
			return _json_error('transaction not found', status=404)
		try:
			changed = finalize_payment(tx, status, provider_reference=provider_reference, response_payload=response_payload)
		except ValueError as exc:
			return _json_error(str(exc), status=409)

		if changed and status == 'SUCCESS':
			sess = ParkingSession.objects.select_for_update().get(pk=tx.parking_session_id)
			if not sess.exit_cleared:
				sess.status = 'PAID'
				sess.exit_cleared = True
				sess.clearance_at = timezone.now()
				sess.save(update_fields=['status', 'exit_cleared', 'clearance_at'])
				slot = sess.parking_slot
				slot.is_occupied = False
				slot.status = 'AVAILABLE'
				slot.save(update_fields=['is_occupied', 'status'])
				if sess.vehicle:
					sess.vehicle.is_inside_yard = False
					sess.vehicle.save(update_fields=['is_inside_yard'])
		elif changed and status in {'FAILED', 'CANCELED'}:
			_escalate_to_fine(tx, f'payment {status.lower()}')

	return JsonResponse({'transaction_id': tx.transaction_id, 'status': tx.status})


@require_http_methods(['GET'])
@permission_classes([AllowAny])
def public_payment_status(request, txid):
	try:
		tx = PaymentTransaction.objects.select_related('parking_session').get(transaction_id=txid)
	except PaymentTransaction.DoesNotExist:
		return _json_error('transaction not found', status=404)
	return JsonResponse({
		'transaction_id': tx.transaction_id,
		'status': tx.status,
		'amount': str(tx.amount),
		'exit_cleared': tx.parking_session.exit_cleared,
	})


@require_http_methods(['GET'])
@permission_classes([IsAdminOrOwner])
@require_roles('ADMIN', 'COUNTY_ADMIN', 'OPERATOR_OWNER')
def get_transaction(request, txid):
	try:
		tx = PaymentTransaction.objects.get(transaction_id=txid)
	except PaymentTransaction.DoesNotExist:
		return _json_error('transaction not found', status=404)
	if request.user.role == 'OPERATOR_OWNER' and tx.parking_session.parking_slot.location.owner_id != request.user.id:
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
@permission_classes([IsAdminOrRevenueOfficer, IsAdminOrOwner])
@require_roles('ADMIN', 'COUNTY_ADMIN', 'REVENUE_OFFICER', 'OPERATOR_OWNER')
def list_transactions(request):
	qs = owner_queryset(PaymentTransaction.objects.all(), request.user).values('transaction_id', 'provider', 'provider_reference', 'amount', 'phone_number', 'status', 'created_at')
	return JsonResponse(list(qs), safe=False)

@require_http_methods(['PUT'])
@csrf_exempt
@permission_classes([IsAdminOrRevenueOfficer])
@require_roles('ADMIN')
def setprice(request):

	try:
		data = json.loads(request.body)
	except Exception:
		return _bad_request('Invalid JSON')

	try:
		price = Prices.objects.get(hour=data["hour"])  
	except Prices.DoesNotExist:
		return _bad_request("Price not found")
	
	price.amount = data["amount"]
	price.save()

	return JsonResponse({"message": "Price updated successfully"})


@csrf_exempt
@require_http_methods(['POST'])
@permission_classes([IsAdminOrRevenueOfficer])
@require_roles('ADMIN', 'REVENUE_OFFICER')
def refund_payment(request, txid):
	try:
		tx = PaymentTransaction.objects.get(transaction_id=txid)
	except PaymentTransaction.DoesNotExist:
		return _json_error('transaction not found', status=404)
	if tx.status != 'SUCCESS':
		return _json_error('only successful payments can be refunded', status=409)
	audit(request, AuditLog.Action.REFUND, request.user)
	return JsonResponse({'transaction_id': tx.transaction_id, 'status': 'REFUND_REQUESTED'})

