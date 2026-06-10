from django.urls import path
from . import views

urlpatterns = [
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
]