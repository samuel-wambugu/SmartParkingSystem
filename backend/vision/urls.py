from django.urls import path

from . import views

urlpatterns = [
    path('api/vision/detections/', views.ingest_detections, name='ingest_vision_detections'),
    path('api/vision/status/', views.vision_status, name='vision_status'),
]
