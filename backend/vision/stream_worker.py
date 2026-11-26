"""Send sampled livestream frames to an external vision model.

The model endpoint should return: {"detections": [{...}]} using the same
payload accepted by POST /api/vision/detections/.
"""

import json
import os
import time
import urllib.request
import uuid


class VisionInferenceClient:
    def __init__(self, endpoint, api_key, timeout=10):
        self.endpoint = endpoint
        self.api_key = api_key
        self.timeout = timeout

    def detect(self, frame):
        import cv2

        encoded, buffer = cv2.imencode('.jpg', frame)
        if not encoded:
            raise RuntimeError('could not encode video frame')
        request = urllib.request.Request(
            self.endpoint,
            data=buffer.tobytes(),
            headers={
                'Content-Type': 'image/jpeg',
                'X-Camera-ID': os.environ.get('SP_VISION_CAMERA_ID', 'camera-1'),
                'X-Model-API-KEY': self.api_key,
            },
            method='POST',
        )
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            return json.loads(response.read().decode())


def run_stream(stream_url, inference_client, ingest_url, ingest_api_key, sample_every=5):
    import cv2

    capture = cv2.VideoCapture(stream_url)
    if not capture.isOpened():
        raise RuntimeError(f'could not open livestream: {stream_url}')

    frame_number = 0
    try:
        while True:
            ok, frame = capture.read()
            if not ok:
                break
            frame_number += 1
            if frame_number % sample_every:
                continue

            result = inference_client.detect(frame)
            payload = {
                'camera_id': os.environ.get('SP_VISION_CAMERA_ID', 'camera-1'),
                'frame_id': f'{uuid.uuid4().hex[:12]}-{frame_number}',
                'detections': result.get('detections', []),
            }
            request = urllib.request.Request(
                ingest_url,
                data=json.dumps(payload).encode(),
                headers={'Content-Type': 'application/json', 'X-API-KEY': ingest_api_key},
                method='POST',
            )
            with urllib.request.urlopen(request, timeout=10):
                pass
    finally:
        capture.release()


if __name__ == '__main__':
    run_stream(
        os.environ['SP_VISION_STREAM_URL'],
        VisionInferenceClient(os.environ['SP_VISION_MODEL_URL'], os.environ['SP_VISION_MODEL_API_KEY']),
        os.environ.get('SP_VISION_INGEST_URL', 'http://127.0.0.1:8000/api/vision/detections/'),
        os.environ.get('SP_API_KEY', 'dev_insecure_key'),
        sample_every=int(os.environ.get('SP_VISION_SAMPLE_EVERY', '5')),
    )
