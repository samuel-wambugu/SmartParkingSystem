from django.contrib import admin

from .models import ApiToken, UserProfile


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
	list_display = ('user', 'role', 'phone_number', 'is_access_enabled')
	list_filter = ('role', 'is_access_enabled')
	search_fields = ('user__username', 'phone_number', 'default_plate_number')


@admin.register(ApiToken)
class ApiTokenAdmin(admin.ModelAdmin):
	list_display = ('token', 'user', 'created_at', 'expires_at', 'revoked_at')
	search_fields = ('token', 'user__username')
	list_filter = ('created_at', 'expires_at', 'revoked_at')
