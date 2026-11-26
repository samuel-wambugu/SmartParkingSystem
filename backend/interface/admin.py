from django.contrib import admin

from .models import AuditLog, User, UserProfile


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
	list_display = ('username', 'role', 'is_access_enabled', 'failed_login_attempts', 'locked_until', 'is_superuser')
	list_filter = ('role', 'is_access_enabled', 'is_superuser')
	search_fields = ('username', 'email')


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
	list_display = ('user', 'role', 'phone_number', 'is_access_enabled')
	list_filter = ('role', 'is_access_enabled')
	search_fields = ('user__username', 'phone_number', 'default_plate_number')


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
	list_display = ('timestamp', 'user', 'action', 'ip_address')
	list_filter = ('action', 'timestamp')
	search_fields = ('user__username', 'ip_address')
	readonly_fields = ('user', 'action', 'ip_address', 'timestamp')
