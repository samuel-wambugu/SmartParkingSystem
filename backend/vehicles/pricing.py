import math
from decimal import Decimal


def session_overlaps_window(entry_time, exit_time, start_time, end_time):
	if not start_time or not end_time:
		return False
	entry = entry_time.time()
	exit = exit_time.time()
	if start_time <= end_time:
		return entry <= end_time and exit >= start_time
	return entry >= start_time or exit <= end_time


def calculate_charge(entry_time, exit_time, tariff=None, rate=None):
	"""Return (minutes, hours_charged, amount, multiplier) for a parking stay.

	`rate` overrides the hourly rate (facility tariffs take precedence over the
	global tariff). Grace periods, peak and event multipliers still come from the
	active tariff when one is supplied.
	"""
	minutes = int((exit_time - entry_time).total_seconds() / 60)
	hours_charged = 0
	amount = Decimal('0.00')
	multiplier = Decimal('1.00')
	hourly_rate = rate
	if hourly_rate is None and tariff:
		hourly_rate = tariff.hourly_rate
	if hourly_rate is None:
		return minutes, 0, amount, multiplier
	grace = int(tariff.grace_period_minutes or 0) if tariff else 0
	chargeable_minutes = max(0, minutes - grace)
	if chargeable_minutes > 0:
		hours_charged = math.ceil(chargeable_minutes / 60)
		if tariff:
			if session_overlaps_window(entry_time, exit_time, tariff.peak_start_time, tariff.peak_end_time):
				multiplier *= Decimal(str(tariff.peak_multiplier or 1))
			if tariff.event_start_at and tariff.event_end_at and entry_time <= tariff.event_end_at and exit_time >= tariff.event_start_at:
				multiplier *= Decimal(str(tariff.event_multiplier or 1))
		amount = (Decimal(str(hourly_rate)) * Decimal(hours_charged) * multiplier).quantize(Decimal('0.01'))
	return minutes, hours_charged, amount, multiplier
