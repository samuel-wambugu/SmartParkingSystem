from django.conf import settings
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed


class DeviceAPIKeyAuthentication(BaseAuthentication):
    """Authenticate trusted camera/device requests with the device API key only."""

    def authenticate(self, request):
        supplied_key = request.headers.get('X-API-KEY')
        if not supplied_key:
            return None
        expected_key = getattr(settings, 'API_KEY', '')
        if not expected_key or supplied_key != expected_key:
            raise AuthenticationFailed('Invalid device API key.')
        return None, supplied_key

    def authenticate_header(self, request):
        return 'X-API-KEY'
