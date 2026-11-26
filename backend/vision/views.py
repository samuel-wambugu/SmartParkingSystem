import json

from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from interface.permissions import device_permission_classes, IsDevice

from .models import VisionDetection
from .services import DetectionError, apply_detection


def _bad_request(message):
    return HttpResponse(json.dumps({'error': message}), status=400, content_type='application/json')


@csrf_exempt
@require_http_methods(['POST'])
@device_permission_classes([IsDevice])
def ingest_detections(request):
    try:
        body = json.loads(request.body.decode() or '{}')
    except (UnicodeDecodeError, json.JSONDecodeError):
        return _bad_request('invalid json')

    detections = body.get('detections') if isinstance(body, dict) else None
    if detections is None:
        detections = [body]
    if not isinstance(detections, list) or not detections:
        return _bad_request('detections must be a non-empty list')
    if len(detections) > 100:
        return _bad_request('a maximum of 100 detections is allowed per request')

    saved = []
    try:
        for payload in detections:
            if isinstance(body, dict) and body.get('detections') is not None:
                payload = {
                    **payload,
                    'camera_id': payload.get('camera_id', body.get('camera_id')),
                    'frame_id': payload.get('frame_id', body.get('frame_id')),
                    'observed_at': payload.get('observed_at', body.get('observed_at')),
                }
            detection, vehicle = apply_detection(payload)
            saved.append({
                'id': detection.id,
                'camera_id': detection.camera_id,
                'slot_id': detection.slot_id,
                'plate_number': detection.plate_number,
                'vehicle_inside_yard': vehicle.is_inside_yard if vehicle else None,
            })
    except DetectionError as exc:
        return _bad_request(str(exc))

    return JsonResponse({'accepted': len(saved), 'detections': saved}, status=202)


@require_http_methods(['GET'])
@device_permission_classes([IsDevice])
def vision_status(request):
    latest = VisionDetection.objects.first()
    return JsonResponse({
        'latest_detection_at': latest.observed_at.isoformat() if latest else None,
        'latest_camera_id': latest.camera_id if latest else None,
        'detections_received': VisionDetection.objects.count(),
    })
