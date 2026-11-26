from django.urls import path
from . import facility_views, portal_views, views

urlpatterns = [
	# Public facility discovery and administration
	path('api/v1/facilities/', facility_views.public_facilities, name='public_facilities'),
	path('api/v1/facilities/<int:location_id>/', facility_views.public_facility_detail, name='public_facility_detail'),
	path('api/v1/facilities/<int:location_id>/availability/', facility_views.public_facility_availability, name='public_facility_availability'),
	path('api/v1/facilities/manage/', facility_views.manage_facilities, name='manage_facilities'),
	path('api/v1/facilities/create/', facility_views.create_facility, name='create_facility'),
	path('api/v1/facilities/<int:location_id>/update/', facility_views.update_facility, name='update_facility'),
	path('api/v1/facilities/<int:location_id>/attendants/', facility_views.facility_attendants, name='facility_attendants'),
	# Motorist portal
	path('api/v1/me/vehicles/', portal_views.my_vehicles, name='my_vehicles'),
	path('api/v1/me/vehicles/<str:plate_number>/', portal_views.delete_my_vehicle, name='delete_my_vehicle'),
	path('api/v1/me/sessions/', portal_views.my_sessions, name='my_sessions'),
	path('api/v1/me/payments/', portal_views.my_payments, name='my_payments'),
	path('api/v1/sessions/start/', portal_views.start_session_view, name='v1_start_session'),
	path('api/v1/sessions/<str:session_id>/', portal_views.session_detail, name='v1_session_detail'),
	path('api/v1/sessions/<str:session_id>/quote/', portal_views.session_quote, name='v1_session_quote'),
	path('api/v1/sessions/<str:session_id>/exit/', portal_views.session_exit, name='v1_session_exit'),
	# Attendant console
	path('api/v1/attendant/facilities/', portal_views.attendant_facilities, name='attendant_facilities'),
	path('api/v1/attendant/sessions/', portal_views.attendant_sessions, name='attendant_sessions'),
	path('api/v1/attendant/sessions/<str:session_id>/cash/', portal_views.record_cash, name='attendant_cash'),
	path('api/v1/attendant/collections/', portal_views.cash_collections, name='attendant_collections'),
	path('api/parking/locations/', views.list_parking_locations, name='list_parking_locations'),
	path('api/v1/sessions/lookup/', views.lookup_session_by_plate, name='lookup_session_by_plate'),
	path('api/parking/sessions/<str:session_id>/', views.get_public_session, name='get_public_session'),
	path('api/vehicles/', views.list_vehicles, name='list_vehicles'),
	path('api/vehicles/register/', views.register_vehicle, name='register_vehicle'),
	path('api/parking/start/', views.start_parking_session, name='start_parking_session'),
	path('api/parking/end/', views.end_parking_session, name='end_parking_session'),
	path('api/parking/active/', views.list_active_sessions, name='list_active_sessions'),
	path('api/parking/availability/', views.list_available_slots, name='list_available_slots'),
	path('api/enforcement/fines/', views.list_fines, name='list_fines'),
	path('api/enforcement/alerts/', views.list_authority_alerts, name='list_authority_alerts'),
	path('api/enforcement/alerts/<str:alert_id>/acknowledge/', views.acknowledge_authority_alert, name='acknowledge_authority_alert'),
	path('api/enforcement/alerts/<str:alert_id>/resend/', views.resend_authority_alert, name='resend_authority_alert'),
	path('api/enforcement/fines/<str:fine_id>/waive/', views.waive_fine, name='waive_fine'),
]