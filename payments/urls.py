from django.urls import path
from . import views

urlpatterns = [
    path('api/payments/initiate/', views.initiate_payment_request, name='initiate_payment_request'),
    path('api/payments/notify/', views.notify_payment, name='notify_payment'),
    path('api/payments/<str:txid>/', views.get_transaction, name='get_transaction'),
    path('api/payments/', views.list_transactions, name='list_transactions'),
]
 