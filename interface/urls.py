from django.urls import path
from . import views

urlpatterns = [
    path('api/auth/home/', views.Home, name='home'),
	path('api/auth/register/', views.register_account, name='register_account'),
	path('api/auth/login/', views.login_account, name='login_account'),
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
]