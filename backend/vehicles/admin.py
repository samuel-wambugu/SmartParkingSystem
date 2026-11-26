from django.contrib import admin

from .models import AuthorityAlert, EnforcementFine, ParkingLocation, ParkingSession, ParkingSlot, ParkingTariff, Vehicle


@admin.register(ParkingLocation)
class ParkingLocationAdmin(admin.ModelAdmin):
	list_display = ('name', 'owner_type', 'town', 'hourly_rate', 'is_active')
	list_filter = ('owner_type', 'town', 'is_active')
	search_fields = ('name', 'address', 'town')


@admin.register(Vehicle)
class VehicleAdmin(admin.ModelAdmin):
	list_display = ('plate_number', 'owner_name', 'owner_phone', 'is_inside_yard', 'created_at')
	list_filter = ('is_inside_yard',)
	search_fields = ('plate_number', 'owner_name', 'owner_phone')


@admin.register(ParkingSlot)
class ParkingSlotAdmin(admin.ModelAdmin):
	list_display = ('slot_id', 'location_name', 'status', 'is_occupied')
	list_filter = ('status', 'is_occupied')
	search_fields = ('slot_id', 'location_name')


@admin.register(ParkingSession)
class ParkingSessionAdmin(admin.ModelAdmin):
	list_display = ('session_id', 'plate_number', 'parking_slot', 'status', 'entry_time', 'exit_time')
	list_filter = ('status', 'parking_slot')
	search_fields = ('session_id', 'plate_number', 'checkout_request_id')


@admin.register(ParkingTariff)
class ParkingTariffAdmin(admin.ModelAdmin):
	list_display = ('name', 'hourly_rate', 'grace_period_minutes', 'active')
	list_filter = ('active',)
	search_fields = ('name',)


@admin.register(EnforcementFine)
class EnforcementFineAdmin(admin.ModelAdmin):
	list_display = ('fine_id', 'vehicle', 'amount', 'status', 'authority_notified_at', 'created_at')
	list_filter = ('status', 'created_at')
	search_fields = ('fine_id', 'vehicle__plate_number', 'reason')


@admin.register(AuthorityAlert)
class AuthorityAlertAdmin(admin.ModelAdmin):
	list_display = ('alert_id', 'fine', 'channel', 'status', 'created_at', 'sent_at', 'acknowledged_at')
	list_filter = ('status', 'channel')
	search_fields = ('alert_id', 'message')
