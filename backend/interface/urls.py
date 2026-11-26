from django.urls import path
from . import views

urlpatterns = [
    path('api/auth/home/', views.Home, name='home'),
	path('api/v1/auth/register/', views.register_motorist, name='register_motorist'),
	path('api/v1/notifications/', views.list_notifications, name='list_notifications'),
	path('api/v1/notifications/read-all/', views.mark_all_notifications_read, name='read_all_notifications'),
	path('api/v1/notifications/<int:notification_id>/read/', views.mark_notification_read, name='mark_notification_read'),
	path('api/v1/admin/overview/', views.admin_overview, name='admin_overview'),
	path('api/v1/auth/token/', views.login_account, name='token_login'),
	path('api/v1/auth/token/refresh/', views.refresh_token, name='token_refresh'),
	path('api/auth/logout/', views.logout_account, name='logout_account'),
	path('api/auth/me/', views.me, name='me'),
	path('api/accounts/', views.list_accounts, name='list_accounts'),
	path('api/accounts/upsert/', views.upsert_account, name='upsert_account'),
	path('api/accounts/<str:username>/', views.get_account, name='get_account'),
	path('api/reports/summary/', views.report_summary, name='report_summary'),
	path('api/reports/payments/', views.report_payments, name='report_payments'),
	path('api/reports/alerts/', views.report_alerts, name='report_alerts'),
	path('api/reports/occupancy/', views.report_occupancy_trends, name='report_occupancy_trends'),
	path('api/reports/fines/unpaid/', views.report_unpaid_fines, name='report_unpaid_fines'),
    path('api/auth/update_profile/', views.update_roles , name='update_roles'),
]