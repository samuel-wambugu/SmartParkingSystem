import { getAuthHeaders, logout, refreshAccessToken, showAccessDeniedPage } from './auth.js';

export const BASE_URL = (window.APP_CONFIG?.API_BASE_URL || window.localStorage.getItem('smartparking_api_base') || 'http://127.0.0.1:8000').replace(/\/$/, '');

export class ApiError extends Error {
  constructor(message, { status = 0, data = null, response = null } = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.data = data;
    this.response = response;
  }
}

function getErrorMessage(data, status) {
  if (typeof data === 'string' && data.trim()) return data;
  if (data?.detail) return data.detail;
  if (data?.message) return data.message;
  if (data && typeof data === 'object') {
    const firstError = Object.values(data).flat().find(Boolean);
    if (firstError) return String(firstError);
  }
  return `Request failed (${status || 'network error'})`;
}

async function parseResponse(response) {
  if (response.status === 204) return null;
  const contentType = response.headers.get('content-type') || '';
  if (contentType.includes('application/json')) return response.json().catch(() => null);
  return response.text().catch(() => '');
}

async function request(path, options = {}, hasRetried = false) {
  const { auth = true, headers = {}, ...fetchOptions } = options;
  const response = await fetch(`${BASE_URL}${path}`, {
    ...fetchOptions,
    headers: {
      Accept: 'application/json',
      ...(fetchOptions.body && !(fetchOptions.body instanceof FormData) ? { 'Content-Type': 'application/json' } : {}),
      ...(auth ? getAuthHeaders() : {}),
      ...headers,
    },
  });

  const data = await parseResponse(response);
  if (response.status === 401 && auth) {
    if (!hasRetried) {
      const access = await refreshAccessToken({ baseUrl: BASE_URL });
      if (access) return request(path, options, true);
    }
    await logout({ baseUrl: BASE_URL, redirect: true });
  }

  if (response.status === 403) {
    showAccessDeniedPage();
  }

  if (!response.ok) {
    throw new ApiError(getErrorMessage(data, response.status), { status: response.status, data, response });
  }
  return data;
}

export const api = {
  request,
  get: (path, options = {}) => request(path, { ...options, method: 'GET' }),
  post: (path, body, options = {}) => request(path, { ...options, method: 'POST', body: JSON.stringify(body) }),
  put: (path, body, options = {}) => request(path, { ...options, method: 'PUT', body: JSON.stringify(body) }),
  patch: (path, body, options = {}) => request(path, { ...options, method: 'PATCH', body: JSON.stringify(body) }),
  delete: (path, options = {}) => request(path, { ...options, method: 'DELETE' }),
};

export default api;
