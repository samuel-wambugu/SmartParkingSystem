import json
from urllib import error, request

from django.conf import settings


class PaymentProviderError(Exception):
	pass


class ExternalPaymentProviderClient:
	def __init__(self, provider):
		self.provider = provider.upper()
		self.base_url = self._resolve_base_url()
		self.timeout = getattr(settings, 'PAYMENT_PROVIDER_TIMEOUT', 20)
		self.auth_token = getattr(settings, 'PAYMENT_PROVIDER_AUTH_TOKEN', '')

	def _resolve_base_url(self):
		if self.provider == 'MPESA':
			return getattr(settings, 'MPESA_PROVIDER_URL', '')
		if self.provider == 'CARD':
			return getattr(settings, 'CARD_PROVIDER_URL', '')
		raise PaymentProviderError(f'unsupported provider {self.provider}')

	def create_payment(self, payload):
		if not self.base_url:
			raise PaymentProviderError(f'{self.provider} provider url not configured')
		req = request.Request(
			self.base_url,
			data=json.dumps(payload).encode('utf-8'),
			headers=self._headers(),
			method='POST',
		)
		try:
			with request.urlopen(req, timeout=self.timeout) as response:
				body = response.read().decode('utf-8') or '{}'
				parsed = json.loads(body)
				parsed.setdefault('http_status', response.status)
				return parsed
		except error.HTTPError as exc:
			body = exc.read().decode('utf-8') or '{}'
			try:
				parsed = json.loads(body)
			except Exception:
				parsed = {'raw_body': body}
			raise PaymentProviderError(f'{self.provider} provider request failed: {exc.code}') from exc
		except error.URLError as exc:
			raise PaymentProviderError(f'{self.provider} provider unavailable: {exc.reason}') from exc

	def _headers(self):
		headers = {'Content-Type': 'application/json'}
		if self.auth_token:
			headers['Authorization'] = f'Bearer {self.auth_token}'
		return headers


def get_payment_provider_client(provider):
	return ExternalPaymentProviderClient(provider)
