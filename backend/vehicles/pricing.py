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


def calculate_charge(entry_time, exit_time, tariff):
	"""Return (minutes, hours_charged, amount, multiplier) for a parking stay."""
	minutes = int((exit_time - entry_time).total_seconds() / 60)
	hours_charged = 0
	amount = Decimal('0.00')
	multiplier = Decimal('1.00')
	if tariff:
		grace = int(tariff.grace_period_minutes or 0)
		chargeable_minutes = max(0, minutes - grace)
		if chargeable_minutes > 0:
			hours_charged = math.ceil(chargeable_minutes / 60)
			if session_overlaps_window(entry_time, exit_time, tariff.peak_start_time, tariff.peak_end_time):
				multiplier *= Decimal(str(tariff.peak_multiplier or 1))
			if tariff.event_start_at and tariff.event_end_at and entry_time <= tariff.event_end_at and exit_time >= tariff.event_start_at:
				multiplier *= Decimal(str(tariff.event_multiplier or 1))
			amount = (tariff.hourly_rate * Decimal(hours_charged) * multiplier).quantize(Decimal('0.01'))
	return minutes, hours_charged, amount, multiplier
