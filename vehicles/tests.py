from decimal import Decimal
from datetime import timedelta, time
from unittest.mock import MagicMock, patch

from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase, Client
from django.utils import timezone

from payments.models import PaymentTransaction
from interface.models import ApiToken, UserProfile
from .models import ParkingSlot, Vehicle, ParkingSession, ParkingTariff, EnforcementFine, AuthorityAlert


class VehiclesAPITest(TestCase):
    def setUp(self):
        self.client = Client()
        self.api_key = settings.API_KEY
        ParkingSlot.objects.create(slot_id='SLOT_TEST', location_name='Zone A')
        admin_user = User.objects.create_user(username='admin', password='secret123')
        UserProfile.objects.create(user=admin_user, role='ADMIN', phone_number='+254700000099')
        self.admin_token = ApiToken.objects.create(user=admin_user)
        self.provider_patcher = patch('payments.services.get_payment_provider_client')
        self.mock_provider_factory = self.provider_patcher.start()
        self.mock_provider_client = MagicMock()
        self.mock_provider_client.create_payment.return_value = {
            'provider_reference': 'MPESA-TEST-REF',
            'status': 'PROCESSING',
            'response_code': '0',
        }
        self.mock_provider_factory.return_value = self.mock_provider_client

    def tearDown(self):
        self.provider_patcher.stop()

    def test_protected_endpoints_require_api_key(self):
        res = self.client.get('/api/parking/availability/')
        self.assertEqual(res.status_code, 401)

    def test_availability_endpoint_reports_empty_slots(self):
        res = self.client.get('/api/parking/availability/', HTTP_X_API_KEY=self.api_key)
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data['available_count'], 1)
        self.assertEqual(data['slots'][0]['slot_id'], 'SLOT_TEST')

    def test_peak_pricing_creates_payment_transaction(self):
        ParkingTariff.objects.create(
            name='Peak Tariff',
            hourly_rate='10.00',
            grace_period_minutes=0,
            active=True,
            peak_start_time=time(0, 0),
            peak_end_time=time(23, 59),
            peak_multiplier='1.50',
            event_multiplier='1.00',
        )
        self.client.post('/api/vehicles/register/', data='{"plate_number":"TEST1"}', content_type='application/json', HTTP_X_API_KEY=self.api_key)
        start_res = self.client.post('/api/parking/start/', data='{"plate_number":"TEST1"}', content_type='application/json', HTTP_X_API_KEY=self.api_key)
        self.assertEqual(start_res.status_code, 200)
        session_id = start_res.json()['session_id']
        session = ParkingSession.objects.get(session_id=session_id)
        session.entry_time = timezone.now() - timedelta(hours=2)
        session.save(update_fields=['entry_time'])

        end_res = self.client.post(
            '/api/parking/end/',
            data=f'{{"session_id":"{session_id}", "phone_number":"+12345678"}}',
            content_type='application/json',
            HTTP_X_API_KEY=self.api_key,
        )
        self.assertEqual(end_res.status_code, 200)
        payload = end_res.json()
        self.assertEqual(payload['amount_due'], '30.00')
        self.assertEqual(payload['rate_multiplier'], '1.50')
        self.assertIn('payment_transaction_id', payload)
        tx = PaymentTransaction.objects.get(transaction_id=payload['payment_transaction_id'])
        self.assertEqual(str(tx.amount), '30.00')
        self.assertEqual(tx.status, 'PROCESSING')

    def test_unpaid_exit_creates_fine_and_alert(self):
        ParkingTariff.objects.create(name='Default', hourly_rate='5.00', grace_period_minutes=0, active=True)
        self.client.post('/api/vehicles/register/', data='{"plate_number":"NO_PAY"}', content_type='application/json', HTTP_X_API_KEY=self.api_key)
        start_res = self.client.post('/api/parking/start/', data='{"plate_number":"NO_PAY"}', content_type='application/json', HTTP_X_API_KEY=self.api_key)
        session_id = start_res.json()['session_id']
        session = ParkingSession.objects.get(session_id=session_id)
        session.entry_time = timezone.now() - timedelta(hours=1)
        session.save(update_fields=['entry_time'])

        end_res = self.client.post(
            '/api/parking/end/',
            data=f'{{"session_id":"{session_id}"}}',
            content_type='application/json',
            HTTP_X_API_KEY=self.api_key,
        )
        self.assertEqual(end_res.status_code, 402)
        payload = end_res.json()
        self.assertTrue(payload['authority_alerted'])
        self.assertTrue(EnforcementFine.objects.filter(parking_session__session_id=session_id).exists())
        alert = AuthorityAlert.objects.get(fine__parking_session__session_id=session_id)
        self.assertEqual(alert.status, 'SENT')
        ack = self.client.patch(
            f'/api/enforcement/alerts/{alert.alert_id}/acknowledge/',
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Token {self.admin_token.token}',
        )
        self.assertEqual(ack.status_code, 200)
        self.assertEqual(ack.json()['status'], 'ACKNOWLEDGED')

    def test_admin_can_view_fines_and_alerts(self):
        self.client.post('/api/vehicles/register/', data='{"plate_number":"ADMIN1"}', content_type='application/json', HTTP_X_API_KEY=self.api_key)
        start_res = self.client.post('/api/parking/start/', data='{"plate_number":"ADMIN1"}', content_type='application/json', HTTP_X_API_KEY=self.api_key)
        session_id = start_res.json()['session_id']
        session = ParkingSession.objects.get(session_id=session_id)
        session.entry_time = timezone.now() - timedelta(hours=1)
        session.save(update_fields=['entry_time'])
        self.client.post('/api/parking/end/', data=f'{{"session_id":"{session_id}"}}', content_type='application/json', HTTP_X_API_KEY=self.api_key)

        fines = self.client.get('/api/enforcement/fines/', HTTP_AUTHORIZATION=f'Token {self.admin_token.token}')
        self.assertEqual(fines.status_code, 200)
        alerts = self.client.get('/api/enforcement/alerts/', HTTP_AUTHORIZATION=f'Token {self.admin_token.token}')
        self.assertEqual(alerts.status_code, 200)
