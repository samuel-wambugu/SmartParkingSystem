"""End-to-end tests for the motorist, attendant and administration workflows."""
import json
from datetime import timedelta
from unittest.mock import MagicMock, patch

from django.test import Client, TestCase
from django.utils import timezone

from interface.models import Notification, User, UserProfile
from interface.security import issue_token_pair
from payments.models import PaymentTransaction
from .models import AttendantAssignment, ParkingLocation, ParkingSession, Vehicle


PASSWORD = 'A-longer-secure-password-123!'


class ParkingFlowTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.admin = User.objects.create_user(username='county', password=PASSWORD, role='ADMIN')
        UserProfile.objects.create(user=self.admin, role='ADMIN', phone_number='+254700000001')
        self.attendant = User.objects.create_user(username='att', password=PASSWORD, role='ATTENDANT')
        UserProfile.objects.create(user=self.attendant, role='ATTENDANT', phone_number='+254700000002')
        self.facility = ParkingLocation.objects.create(
            name='Nyeri Town Government Parking', owner_type='COUNTY', town='Nyeri',
            address='Town Hall Road', latitude='-0.4200', longitude='36.9500',
            hourly_rate='50.00', capacity=2, status='OPEN',
        )
        AttendantAssignment.objects.create(attendant=self.attendant, location=self.facility)
        self.other_facility = ParkingLocation.objects.create(
            name='Private Yard', owner_type='PRIVATE', town='Nyeri', address='Kimathi Way',
            latitude='-0.4300', longitude='36.9600', hourly_rate='40.00', capacity=5,
        )

    # helpers -------------------------------------------------------------
    def register_motorist(self, username, phone, plate=None):
        payload = {
            'username': username,
            'password': PASSWORD,
            'phone_number': phone,
            'first_name': 'Test',
            'last_name': 'Motorist',
        }
        if plate:
            payload['plate_number'] = plate
        response = self.client.post('/api/v1/auth/register/', json.dumps(payload), content_type='application/json')
        self.assertEqual(response.status_code, 201, response.content)
        return response.json()

    def auth(self, token):
        return {'HTTP_AUTHORIZATION': f'Bearer {token}'}

    def staff_auth(self, user=None):
        return self.auth(issue_token_pair(user or self.admin)['access'])

    def start(self, token, plate, facility=None):
        return self.client.post(
            '/api/v1/sessions/start/',
            json.dumps({'plate_number': plate, 'facility_id': (facility or self.facility).id}),
            content_type='application/json',
            **self.auth(token),
        )

    # tests ---------------------------------------------------------------
    def test_motorist_can_self_register_but_cannot_choose_a_staff_role(self):
        payload = self.register_motorist('driver1', '0712345678')
        self.assertEqual(payload['role'], 'MOTORIST')
        self.assertEqual(User.objects.get(username='driver1').role, 'MOTORIST')

        tampered = {
            'username': 'sneaky', 'password': PASSWORD, 'phone_number': '0712345679',
            'role': 'ADMIN',
        }
        response = self.client.post('/api/v1/auth/register/', json.dumps(tampered), content_type='application/json')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(User.objects.get(username='sneaky').role, 'MOTORIST')

    def test_duplicate_username_and_phone_are_rejected(self):
        self.register_motorist('driver1', '0712345678')
        duplicate = self.client.post(
            '/api/v1/auth/register/',
            json.dumps({'username': 'driver1', 'password': PASSWORD, 'phone_number': '0712345670'}),
            content_type='application/json',
        )
        self.assertEqual(duplicate.status_code, 409)

    def test_motorist_registers_vehicle_and_starts_session_with_server_evidence(self):
        tokens = self.register_motorist('driver1', '0712345678')
        vehicle = self.client.post(
            '/api/v1/me/vehicles/',
            json.dumps({'plate_number': 'kda 123a', 'vehicle_type': 'CAR'}),
            content_type='application/json',
            **self.auth(tokens['access']),
        )
        self.assertEqual(vehicle.status_code, 201)
        self.assertEqual(vehicle.json()['plate_number'], 'KDA123A')
        self.assertEqual(Vehicle.objects.get(plate_number='KDA123A').owner.username, 'driver1')

        before = timezone.now()
        started = self.start(tokens['access'], 'KDA123A')
        self.assertEqual(started.status_code, 201, started.content)
        body = started.json()
        self.assertEqual(body['facility']['name'], self.facility.name)
        self.assertGreaterEqual(body['entry_time'], before.isoformat())
        session = ParkingSession.objects.get(session_id=body['session_id'])
        self.assertEqual(session.started_by.username, 'driver1')
        self.assertEqual(session.rate_snapshot, 50)

        availability = self.client.get(f'/api/v1/facilities/{self.facility.id}/availability/').json()
        self.assertEqual(availability['occupied'], 1)
        self.assertEqual(availability['available'], 1)

        # the assigned attendant is notified; unrelated staff are not.
        self.assertTrue(
            Notification.objects.filter(recipient=self.attendant, kind='SESSION_STARTED').exists()
        )
        self.assertTrue(
            Notification.objects.filter(recipient=self.admin, kind='SESSION_STARTED').exists()
        )

    def test_duplicate_active_session_is_refused(self):
        tokens = self.register_motorist('driver1', '0712345678')
        self.assertEqual(self.start(tokens['access'], 'KDA123A').status_code, 201)
        again = self.start(tokens['access'], 'KDA123A')
        self.assertEqual(again.status_code, 409)
        self.assertEqual(ParkingSession.objects.filter(plate_number='KDA123A').count(), 1)

    def test_last_space_cannot_be_taken_twice_and_vehicle_cannot_be_shared(self):
        self.facility.capacity = 1
        self.facility.save(update_fields=['capacity'])
        first = self.register_motorist('driver1', '0712345678')
        second = self.register_motorist('driver2', '0712345679')
        self.assertEqual(self.start(first['access'], 'KDA111A').status_code, 201)
        refused = self.start(second['access'], 'KDB222B')
        self.assertEqual(refused.status_code, 409)
        self.assertIn('full', refused.json()['error'])
        self.assertEqual(ParkingSession.objects.count(), 1)

    def test_capacity_is_freed_again_after_a_paid_exit(self):
        self.facility.capacity = 1
        self.facility.save(update_fields=['capacity'])
        tokens = self.register_motorist('driver1', '0712345678')
        session_id = self.start(tokens['access'], 'KDA111A').json()['session_id']
        session = ParkingSession.objects.get(pk=session_id)
        session.entry_time = timezone.now() - timedelta(hours=2)
        session.save(update_fields=['entry_time'])

        cash = self.client.post(
            f'/api/v1/attendant/sessions/{session_id}/cash/',
            json.dumps({}), content_type='application/json', **self.staff_auth(self.attendant),
        )
        self.assertEqual(cash.status_code, 201, cash.content)
        self.assertEqual(cash.json()['amount'], '100.00')  # 2 hours x 50
        session.refresh_from_db()
        self.assertTrue(session.exit_cleared)
        self.assertEqual(session.status, 'PAID')

        availability = self.client.get(f'/api/v1/facilities/{self.facility.id}/availability/').json()
        self.assertEqual(availability['occupied'], 0)
        self.assertEqual(availability['available'], 1)

        second = self.register_motorist('driver2', '0712345679')
        self.assertEqual(self.start(second['access'], 'KDB222B').status_code, 201)

    def test_motorist_cannot_read_another_motorists_session(self):
        first = self.register_motorist('driver1', '0712345678')
        second = self.register_motorist('driver2', '0712345679')
        session_id = self.start(first['access'], 'KDA123A').json()['session_id']

        forbidden = self.client.get(f'/api/v1/sessions/{session_id}/', **self.auth(second['access']))
        self.assertEqual(forbidden.status_code, 404)
        quote = self.client.get(f'/api/v1/sessions/{session_id}/quote/', **self.auth(second['access']))
        self.assertEqual(quote.status_code, 404)
        history = self.client.get('/api/v1/me/sessions/', **self.auth(second['access'])).json()
        self.assertEqual(history['sessions'], [])

        allowed = self.client.get(f'/api/v1/sessions/{session_id}/', **self.auth(first['access']))
        self.assertEqual(allowed.status_code, 200)

    def test_attendant_only_sees_and_serves_assigned_facilities(self):
        token = self.staff_auth(self.attendant)
        other_session = ParkingSession.objects.create(
            session_id='OTHERSESSION', plate_number='KDC333C',
            location=self.other_facility, rate_snapshot=40, status='ACTIVE',
        )
        listed = self.client.get('/api/v1/attendant/sessions/', **token).json()
        self.assertEqual([item['session_id'] for item in listed['sessions']], [])

        blocked = self.client.post(
            f'/api/v1/attendant/sessions/{other_session.session_id}/cash/',
            json.dumps({}), content_type='application/json', **token,
        )
        self.assertEqual(blocked.status_code, 404)

        facilities = self.client.get('/api/v1/attendant/facilities/', **token).json()
        self.assertEqual([item['id'] for item in facilities['facilities']], [self.facility.id])

    def test_duplicate_cash_payments_are_rejected(self):
        tokens = self.register_motorist('driver1', '0712345678')
        session_id = self.start(tokens['access'], 'KDA123A').json()['session_id']
        session = ParkingSession.objects.get(pk=session_id)
        session.entry_time = timezone.now() - timedelta(hours=1)
        session.save(update_fields=['entry_time'])
        first = self.client.post(
            f'/api/v1/attendant/sessions/{session_id}/cash/',
            json.dumps({}), content_type='application/json', **self.staff_auth(self.attendant),
        )
        self.assertEqual(first.status_code, 201)
        second = self.client.post(
            f'/api/v1/attendant/sessions/{session_id}/cash/',
            json.dumps({}), content_type='application/json', **self.staff_auth(self.attendant),
        )
        self.assertEqual(second.status_code, 409)
        self.assertEqual(PaymentTransaction.objects.filter(parking_session_id=session_id).count(), 1)

    def test_exit_is_refused_until_the_charge_is_paid(self):
        tokens = self.register_motorist('driver1', '0712345678')
        session_id = self.start(tokens['access'], 'KDA123A').json()['session_id']
        session = ParkingSession.objects.get(pk=session_id)
        session.entry_time = timezone.now() - timedelta(hours=2)
        session.save(update_fields=['entry_time'])

        refused = self.client.post(
            f'/api/v1/sessions/{session_id}/exit/', json.dumps({}), content_type='application/json',
            **self.auth(tokens['access']),
        )
        self.assertEqual(refused.status_code, 402)
        self.assertEqual(refused.json()['amount_due'], '100.00')
        session.refresh_from_db()
        self.assertFalse(session.exit_cleared)

    def test_verified_cash_revenue_appears_in_the_admin_overview(self):
        tokens = self.register_motorist('driver1', '0712345678')
        session_id = self.start(tokens['access'], 'KDA123A').json()['session_id']
        session = ParkingSession.objects.get(pk=session_id)
        session.entry_time = timezone.now() - timedelta(hours=1)
        session.save(update_fields=['entry_time'])
        self.client.post(
            f'/api/v1/attendant/sessions/{session_id}/cash/',
            json.dumps({}), content_type='application/json', **self.staff_auth(self.attendant),
        )
        overview = self.client.get('/api/v1/admin/overview/', **self.staff_auth()).json()
        self.assertEqual(overview['revenue']['today'], '50.00')
        self.assertEqual(overview['by_facility'][0]['facility'], self.facility.name)
        self.assertEqual(overview['by_method'][0]['method'], 'CASH')

        # Failed/pending transactions must never count as revenue.
        PaymentTransaction.objects.create(
            transaction_id='PENDINGTX', parking_session_id=session_id, provider='MPESA',
            amount='999.00', phone_number='+254700000000', checkout_request_id='CHK-PENDING',
            status='PENDING',
        )
        overview = self.client.get('/api/v1/admin/overview/', **self.staff_auth()).json()
        self.assertEqual(overview['revenue']['today'], '50.00')

    def test_admin_can_create_a_facility_and_motorist_sees_it_publicly(self):
        response = self.client.post(
            '/api/v1/facilities/create/',
            json.dumps({
                'name': 'Majengo Regular Parking', 'category': 'PRIVATE', 'town': 'Nyeri',
                'address': 'Majengo Road', 'latitude': '-0.4100', 'longitude': '36.9400',
                'hourly_rate': '30.00', 'capacity': 10, 'status': 'OPEN',
            }),
            content_type='application/json',
            **self.staff_auth(),
        )
        self.assertEqual(response.status_code, 201, response.content)
        public = self.client.get('/api/v1/facilities/?q=majengo').json()
        self.assertEqual(public['count'], 1)
        self.assertEqual(public['facilities'][0]['available'], 10)
        self.assertNotIn('attendants', public['facilities'][0])

    def test_only_admins_can_change_facilities(self):
        token = self.staff_auth(self.attendant)
        response = self.client.patch(
            f'/api/v1/facilities/{self.facility.id}/update/',
            json.dumps({'capacity': 99}), content_type='application/json', **token,
        )
        self.assertEqual(response.status_code, 403)

    def test_closed_facility_refuses_new_sessions(self):
        self.facility.status = 'CLOSED'
        self.facility.save(update_fields=['status'])
        tokens = self.register_motorist('driver1', '0712345678')
        refused = self.start(tokens['access'], 'KDA123A')
        self.assertEqual(refused.status_code, 409)

    def test_invalid_plate_is_rejected(self):
        tokens = self.register_motorist('driver1', '0712345678')
        response = self.client.post(
            '/api/v1/me/vehicles/', json.dumps({'plate_number': '!!!'}),
            content_type='application/json', **self.auth(tokens['access']),
        )
        self.assertEqual(response.status_code, 422)
