from decimal import Decimal
from datetime import timedelta, time
from unittest.mock import MagicMock, patch

from django.conf import settings
from django.test import TestCase, Client
from django.utils import timezone

from payments.models import PaymentTransaction
from interface.models import User, UserProfile
from interface.security import issue_token_pair
from .models import ParkingLocation, ParkingSlot, Vehicle, ParkingSession, ParkingTariff, EnforcementFine, AuthorityAlert


class VehiclesAPITest(TestCase):
    def setUp(self):
        self.client = Client()
        self.api_key = settings.API_KEY
        ParkingSlot.objects.create(slot_id='SLOT_TEST', location_name='Zone A')
        self.admin_user = User.objects.create_user(username='admin', password='secret123', role='ADMIN')
        UserProfile.objects.create(user=self.admin_user, role='ADMIN', phone_number='+254700000099')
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

    def auth_headers(self):
        return {'HTTP_AUTHORIZATION': f"Bearer {issue_token_pair(self.admin_user)['access']}"}

    def test_protected_endpoints_require_jwt(self):
        res = self.client.get('/api/parking/availability/')
        self.assertEqual(res.status_code, 401)

    def test_availability_endpoint_reports_empty_slots(self):
        res = self.client.get('/api/parking/availability/', **self.auth_headers())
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
        self.client.post('/api/vehicles/register/', data='{"plate_number":"TEST1"}', content_type='application/json', **self.auth_headers())
        start_res = self.client.post('/api/parking/start/', data='{"plate_number":"TEST1"}', content_type='application/json', **self.auth_headers())
        self.assertEqual(start_res.status_code, 200)
        session_id = start_res.json()['session_id']
        session = ParkingSession.objects.get(session_id=session_id)
        session.entry_time = timezone.now() - timedelta(hours=2)
        session.save(update_fields=['entry_time'])

        end_res = self.client.post(
            '/api/parking/end/',
            data=f'{{"session_id":"{session_id}", "phone_number":"+12345678"}}',
            content_type='application/json',
            **self.auth_headers(),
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
        self.client.post('/api/vehicles/register/', data='{"plate_number":"NO_PAY"}', content_type='application/json', **self.auth_headers())
        start_res = self.client.post('/api/parking/start/', data='{"plate_number":"NO_PAY"}', content_type='application/json', **self.auth_headers())
        session_id = start_res.json()['session_id']
        session = ParkingSession.objects.get(session_id=session_id)
        session.entry_time = timezone.now() - timedelta(hours=1)
        session.save(update_fields=['entry_time'])

        end_res = self.client.post(
            '/api/parking/end/',
            data=f'{{"session_id":"{session_id}"}}',
            content_type='application/json',
            **self.auth_headers(),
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
            **self.auth_headers(),
        )
        self.assertEqual(ack.status_code, 200)
        self.assertEqual(ack.json()['status'], 'ACKNOWLEDGED')

    def test_admin_can_view_fines_and_alerts(self):
        self.client.post('/api/vehicles/register/', data='{"plate_number":"ADMIN1"}', content_type='application/json', **self.auth_headers())
        start_res = self.client.post('/api/parking/start/', data='{"plate_number":"ADMIN1"}', content_type='application/json', **self.auth_headers())
        session_id = start_res.json()['session_id']
        session = ParkingSession.objects.get(session_id=session_id)
        session.entry_time = timezone.now() - timedelta(hours=1)
        session.save(update_fields=['entry_time'])
        self.client.post('/api/parking/end/', data=f'{{"session_id":"{session_id}"}}', content_type='application/json', **self.auth_headers())

        fines = self.client.get('/api/enforcement/fines/', **self.auth_headers())
        self.assertEqual(fines.status_code, 200)
        alerts = self.client.get('/api/enforcement/alerts/', **self.auth_headers())
        self.assertEqual(alerts.status_code, 200)

    def test_vision_detection_updates_slot_and_vehicle(self):
        response = self.client.post(
            '/api/vision/detections/',
            data='{"camera_id":"gate-a","frame_id":"frame-1","detections":[{"slot_id":"SLOT_TEST","plate_number":"kca 123a","occupied":true,"confidence":0.97}]}',
            content_type='application/json',
            HTTP_X_API_KEY=self.api_key,
        )
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()['accepted'], 1)
        slot = ParkingSlot.objects.get(slot_id='SLOT_TEST')
        self.assertTrue(slot.is_occupied)
        self.assertEqual(slot.status, 'OCCUPIED')
        self.assertTrue(Vehicle.objects.get(plate_number='KCA 123A').is_inside_yard)

    def test_vision_detection_rejects_invalid_confidence(self):
        response = self.client.post(
            '/api/vision/detections/',
            data='{"camera_id":"gate-a","confidence":2}',
            content_type='application/json',
            HTTP_X_API_KEY=self.api_key,
        )
        self.assertEqual(response.status_code, 400)

    def test_public_location_search_returns_price_availability_and_directions(self):
        location = ParkingLocation.objects.create(
            name='Town County Parking', owner_type='COUNTY', town='Nyeri', address='Town Hall Road',
            latitude='-0.4200', longitude='36.9500', directions_url='https://maps.example/nyeri', hourly_rate='50.00',
        )
        ParkingSlot.objects.create(slot_id='COUNTY1', location=location)
        response = self.client.get('/api/parking/locations/?town=nyeri', **self.auth_headers())
        self.assertEqual(response.status_code, 200)
        payload = response.json()['locations'][0]
        self.assertEqual(payload['owner_type'], 'COUNTY')
        self.assertEqual(payload['hourly_rate'], '50.00')
        self.assertEqual(payload['available_slots'], 1)
        self.assertEqual(payload['directions_url'], 'https://maps.example/nyeri')

    def test_anonymous_session_token_reports_duration_and_estimate(self):
        location = ParkingLocation.objects.create(
            name='Private Lot', owner_type='PRIVATE', town='Nyeri', address='Main Street',
            latitude='-0.4200', longitude='36.9500', hourly_rate='50.00',
        )
        slot = ParkingSlot.objects.create(slot_id='PRIVATE1', location=location)
        response = self.client.post(
            '/api/parking/start/',
            data='{"plate_number":"KDA123A","slot_id":"PRIVATE1"}',
            content_type='application/json',
            **self.auth_headers(),
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload['access_token'])
        status = self.client.get(f"/api/parking/sessions/{payload['session_id']}/?access_token={payload['access_token']}", **self.auth_headers())
        self.assertEqual(status.status_code, 200)
        self.assertEqual(status.json()['amount_due_estimate'], '0.00')

    def test_vision_exit_creates_authority_alert_for_unpaid_vehicle(self):
        ParkingTariff.objects.create(name='Default', hourly_rate='50.00', active=True)
        observed_at = timezone.now() - timedelta(hours=1)
        entered = self.client.post(
            '/api/vision/detections/',
            data=f'{{"camera_id":"gate-a","observed_at":"{observed_at.isoformat()}","detections":[{{"slot_id":"SLOT_TEST","plate_number":"KDB456B","occupied":true}}]}}',
            content_type='application/json', HTTP_X_API_KEY=self.api_key,
        )
        self.assertEqual(entered.status_code, 202)
        exited = self.client.post(
            '/api/vision/detections/',
            data=f'{{"camera_id":"gate-a","observed_at":"{timezone.now().isoformat()}","detections":[{{"slot_id":"SLOT_TEST","plate_number":"KDB456B","occupied":false}}]}}',
            content_type='application/json', HTTP_X_API_KEY=self.api_key,
        )
        self.assertEqual(exited.status_code, 202)
        self.assertTrue(AuthorityAlert.objects.filter(message__contains='KDB456B').exists())
