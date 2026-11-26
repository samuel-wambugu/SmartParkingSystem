from functools import wraps

from django.http import JsonResponse
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.permissions import AllowAny, BasePermission
from rest_framework_simplejwt.authentication import JWTAuthentication

from .authentication import DeviceAPIKeyAuthentication
from .models import User


class RolePermission(BasePermission):
    allowed_roles = frozenset()

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.role in self.allowed_roles)


class IsAdmin(RolePermission):
    allowed_roles = {User.Role.ADMIN}


class IsCountyAdmin(RolePermission):
    allowed_roles = {User.Role.ADMIN, User.Role.COUNTY_ADMIN}


class IsMotorist(RolePermission):
    allowed_roles = {User.Role.MOTORIST}


class IsMotoristOrStaff(RolePermission):
    allowed_roles = {
        User.Role.MOTORIST,
        User.Role.ADMIN,
        User.Role.COUNTY_ADMIN,
        User.Role.ATTENDANT,
    }


class IsRevenueOfficer(RolePermission):
    allowed_roles = {User.Role.REVENUE_OFFICER}


class IsEnforcement(RolePermission):
    allowed_roles = {User.Role.ENFORCEMENT}


class IsAttendant(RolePermission):
    allowed_roles = {User.Role.ATTENDANT}


class IsOperatorOwner(RolePermission):
    allowed_roles = {User.Role.OPERATOR_OWNER}


class IsAdminOrRevenueOfficer(RolePermission):
    allowed_roles = {User.Role.ADMIN, User.Role.COUNTY_ADMIN, User.Role.REVENUE_OFFICER}


class IsAdminOrEnforcement(RolePermission):
    allowed_roles = {User.Role.ADMIN, User.Role.COUNTY_ADMIN, User.Role.ENFORCEMENT}


class IsAdminOrAttendant(RolePermission):
    allowed_roles = {User.Role.ADMIN, User.Role.COUNTY_ADMIN, User.Role.ATTENDANT}


class IsAdminOrOwner(RolePermission):
    allowed_roles = {User.Role.ADMIN, User.Role.COUNTY_ADMIN, User.Role.OPERATOR_OWNER}


class IsParkingUser(RolePermission):
    allowed_roles = {
        User.Role.ADMIN,
        User.Role.COUNTY_ADMIN,
        User.Role.REVENUE_OFFICER,
        User.Role.ENFORCEMENT,
        User.Role.ATTENDANT,
        User.Role.OPERATOR_OWNER,
    }


class IsDevice(BasePermission):
    def has_permission(self, request, view):
        return bool(request.auth and isinstance(request.auth, str))


class IsOwnerOfObject(BasePermission):
    """Scopes object permissions to an operator owner's owned zone."""

    def has_object_permission(self, request, view, obj):
        if request.user.role == User.Role.ADMIN:
            return True
        if request.user.role != User.Role.OPERATOR_OWNER:
            return False
        owner = getattr(obj, 'owner', None)
        if owner is None and hasattr(obj, 'parking_slot'):
            owner = getattr(getattr(obj.parking_slot, 'location', None), 'owner', None)
        if owner is None and hasattr(obj, 'parking_session'):
            slot = getattr(obj.parking_session, 'parking_slot', None)
            owner = getattr(getattr(slot, 'location', None), 'owner', None)
        return owner == request.user


def owner_queryset(queryset, user):
    """Apply the owner scope for list endpoints that do not call object permissions."""
    if user.role != User.Role.OPERATOR_OWNER:
        return queryset
    model_name = queryset.model.__name__
    if model_name == 'ParkingLocation':
        return queryset.filter(owner=user)
    if model_name == 'ParkingSlot':
        return queryset.filter(location__owner=user)
    if model_name == 'ParkingSession':
        from django.db.models import Q
        return queryset.filter(
            Q(location__owner=user) | Q(location__isnull=True, parking_slot__location__owner=user)
        )
    if model_name == 'PaymentTransaction':
        from django.db.models import Q
        return queryset.filter(
            Q(parking_session__location__owner=user)
            | Q(parking_session__location__isnull=True, parking_session__parking_slot__location__owner=user)
        )
    return queryset.none()


def permission_classes(classes, authentication_classes=None):
    """Apply DRF authentication and permissions to a legacy function view."""
    def decorator(view_func):
        @wraps(view_func)
        def wrapped(request, *args, **kwargs):
            if not classes:
                return view_func(request, *args, **kwargs)
            authenticators = authentication_classes or [JWTAuthentication]
            try:
                authenticated = next(
                    (result for authenticator in authenticators if (result := authenticator().authenticate(request))),
                    None,
                )
            except AuthenticationFailed as exc:
                return JsonResponse(
                    {'detail': str(exc.detail)},
                    status=401,
                    headers={'WWW-Authenticate': 'Token'},
                )
            if not authenticated:
                if AllowAny in classes:
                    return view_func(request, *args, **kwargs)
                return JsonResponse(
                    {'detail': 'Authentication credentials were not provided.'},
                    status=401,
                    headers={'WWW-Authenticate': 'Token'},
                )
            request.user, request.auth = authenticated
            request.auth_user = request.user
            from .models import UserProfile
            request.auth_profile = UserProfile.objects.filter(user=request.user).first()
            if AllowAny in classes:
                return view_func(request, *args, **kwargs)
            if not any(permission().has_permission(request, None) for permission in classes):
                return JsonResponse({'detail': 'You do not have permission to perform this action.'}, status=403)
            return view_func(request, *args, **kwargs)
        wrapped.permission_classes = classes
        wrapped.authentication_classes = authentication_classes
        return wrapped
    return decorator


def device_permission_classes(classes):
    return permission_classes(classes, authentication_classes=[DeviceAPIKeyAuthentication])