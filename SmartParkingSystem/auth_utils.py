from functools import wraps
import json

from django.conf import settings
from django.http import HttpResponse
from django.utils import timezone

from interface.models import ApiToken, UserProfile


def json_error(message, status=400):
	return HttpResponse(json.dumps({'error': message}), status=status, content_type='application/json')


def _request_token(request):
	authorization = request.headers.get('Authorization', '')
	if authorization.startswith('Token '):
		return authorization.split(' ', 1)[1].strip()
	return request.headers.get('X-API-TOKEN') or request.GET.get('token')


def require_api_key(func):
	@wraps(func)
	def wrapped(request, *args, **kwargs):
		key = request.headers.get('X-API-KEY') or request.GET.get('api_key')
		if key != getattr(settings, 'API_KEY', None):
			return json_error('invalid api key', status=401)
		return func(request, *args, **kwargs)
	return wrapped


def require_token(func):
	@wraps(func)
	def wrapped(request, *args, **kwargs):
		token_value = _request_token(request)
		if not token_value:
			return json_error('authentication token required', status=401)
		try:
			token = ApiToken.objects.select_related('user').get(token=token_value)
		except ApiToken.DoesNotExist:
			return json_error('invalid token', status=401)
		if token.revoked_at:
			return json_error('token revoked', status=401)
		if token.expires_at and token.expires_at <= timezone.now():
			return json_error('token expired', status=401)
		request.auth_user = token.user
		request.auth_token = token
		request.auth_profile = UserProfile.objects.filter(user=token.user).first()
		return func(request, *args, **kwargs)
	return wrapped


def require_roles(*roles):
	def decorator(func):
		@wraps(func)
		def wrapped(request, *args, **kwargs):
			profile = getattr(request, 'auth_profile', None)
			if not profile:
				return json_error('profile required', status=403)
			if profile.role not in roles:
				return json_error('forbidden', status=403)
			return func(request, *args, **kwargs)
		return wrapped
	return decorator
