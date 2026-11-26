from django.conf import settings


class CorsMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        origin = request.headers.get('Origin')
        allowed = set(getattr(settings, 'CORS_ALLOWED_ORIGINS', []))

        response = self.get_response(request)

        if origin and origin in allowed:
            response['Access-Control-Allow-Origin'] = origin
            response['Access-Control-Allow-Credentials'] = 'true'
            response['Access-Control-Allow-Methods'] = 'GET, POST, PUT, PATCH, DELETE, OPTIONS'
            response['Access-Control-Allow-Headers'] = 'Authorization, Content-Type, X-API-KEY, Accept'

        if request.method == 'OPTIONS':
            response.status_code = 200
            response['Access-Control-Max-Age'] = '86400'
            return response

        return response
