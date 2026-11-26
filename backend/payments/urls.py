from django.urls import path
from . import views

urlpatterns = [
    path('api/payments/initiate/', views.initiate_legacy_payment_request, name='initiate_payment_request'),
    path('api/v1/payments/stk-push/', views.initiate_payment_request, name='stk_push'),
    path('api/payments/notify/', views.notify_payment, name='notify_payment'),
    path('api/payments/public/<str:txid>/', views.public_payment_status, name='public_payment_status'),
    path('api/v1/payments/<str:txid>/status/', views.public_payment_status, name='payment_status'),
    path('api/payments/<str:txid>/', views.get_transaction, name='get_transaction'),
    path('api/payments/', views.list_transactions, name='list_transactions'),
    path('api/payments/<str:txid>/refund/', views.refund_payment, name='refund_payment'),
]
 