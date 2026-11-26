import json
from functools import wraps

from django.http import HttpResponse


def json_error(message, status=400):
    return HttpResponse(json.dumps({'error': message}), status=status, content_type='application/json')


def require_roles(*roles):
    def decorator(view_func):
        @wraps(view_func)
        def wrapped(request, *args, **kwargs):
            role = getattr(getattr(request, 'user', None), 'role', None)
            if role not in roles:
                return json_error('forbidden', status=403)
            return view_func(request, *args, **kwargs)
        return wrapped
    return decorator
