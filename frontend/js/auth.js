const REFRESH_TOKEN_KEY = 'smartparking_refresh_token';
const EXPIRY_SKEW_SECONDS = 30;

let accessToken;
let refreshRequest;

function readRefreshToken() {
  return window.localStorage.getItem(REFRESH_TOKEN_KEY);
}

function writeRefreshToken(token) {
  if (token) window.localStorage.setItem(REFRESH_TOKEN_KEY, token);
  else window.localStorage.removeItem(REFRESH_TOKEN_KEY);
}

function decodeJwt(token) {
  const segment = token?.split('.')[1];
  if (!segment) return null;
  try {
    const normalized = segment.replace(/-/g, '+').replace(/_/g, '/');
    const padded = normalized.padEnd(Math.ceil(normalized.length / 4) * 4, '=');
    return JSON.parse(decodeURIComponent(
      Array.from(atob(padded), character => `%${character.charCodeAt(0).toString(16).padStart(2, '0')}`).join(''),
    ));
  } catch {
    return null;
  }
}

function isExpired(token) {
  const claims = decodeJwt(token);
  return !claims?.exp || claims.exp <= Math.floor(Date.now() / 1000) + EXPIRY_SKEW_SECONDS;
}

export function getAccessToken() {
  return accessToken;
}

export function getRefreshToken() {
  return readRefreshToken();
}

export function getAccessClaims() {
  return decodeJwt(accessToken);
}

export function setTokens({ access, refresh } = {}) {
  if (access !== undefined) accessToken = access || undefined;
  if (refresh !== undefined) writeRefreshToken(refresh);
}

export function clearTokens() {
  accessToken = undefined;
  writeRefreshToken(null);
}

export function isAuthenticated() {
  return Boolean(accessToken && !isExpired(accessToken));
}

export function getAuthHeaders() {
  return accessToken ? { Authorization: `Bearer ${accessToken}` } : {};
}

export function showAccessDeniedPage() {
  document.documentElement.removeAttribute('data-auth-pending');
  document.body.innerHTML = `
    <main style="min-height:100vh;display:grid;place-items:center;padding:24px;background:#f8fafc;color:#172033;font-family:system-ui,sans-serif;text-align:center">
      <section style="max-width:420px;border:1px solid #e4e7ec;border-radius:14px;background:#fff;padding:32px;box-shadow:0 12px 28px rgba(16,24,40,.09)">
        <p style="margin:0 0 8px;color:#b42318;font-size:12px;font-weight:700;letter-spacing:.1em;text-transform:uppercase">Access denied</p>
        <h1 style="margin:0;font-size:28px">You do not have access to this workspace.</h1>
        <p style="margin:12px 0 24px;color:#667085">Contact your administrator if you believe this is a mistake.</p>
        <a href="login.html" style="display:inline-flex;min-height:42px;align-items:center;border-radius:6px;background:#176b5b;padding:0 16px;color:#fff;font-weight:600;text-decoration:none">Return to sign in</a>
      </section>
    </main>`;
}

export async function logout({ baseUrl, redirect = true, loginPath = 'login.html' } = {}) {
  const refresh = getRefreshToken();
  const token = getAccessToken();
  if (baseUrl && refresh && token) {
    try {
      await fetch(`${baseUrl}/api/auth/logout/`, {
        method: 'POST',
        headers: { Accept: 'application/json', 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
        body: JSON.stringify({ refresh }),
        keepalive: true,
      });
    } catch {
      // Local cleanup still happens when the network is unavailable.
    }
  }
  clearTokens();
  if (redirect) window.location.replace(loginPath);
}

export async function refreshAccessToken({ baseUrl, fetchImpl = window.fetch.bind(window) } = {}) {
  const refresh = getRefreshToken();
  if (!refresh || !baseUrl) return null;
  if (refreshRequest) return refreshRequest;

  refreshRequest = fetchImpl(`${baseUrl}/api/v1/auth/token/refresh/`, {
    method: 'POST',
    headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
    body: JSON.stringify({ refresh }),
  })
    .then(async response => {
      const data = await response.json().catch(() => ({}));
      if (!response.ok || !data.access) {
        clearTokens();
        return null;
      }
      setTokens({ access: data.access, ...(data.refresh ? { refresh: data.refresh } : {}) });
      return data.access;
    })
    .catch(() => {
      clearTokens();
      return null;
    })
    .finally(() => {
      refreshRequest = undefined;
    });

  return refreshRequest;
}

export async function guardRoute({ allowedRoles = [], baseUrl, loginPath = 'login.html' } = {}) {
  document.documentElement.setAttribute('data-auth-pending', 'true');
  const apiBaseUrl = baseUrl || window.APP_CONFIG?.API_BASE_URL || window.localStorage.getItem('smartparking_api_base') || 'http://127.0.0.1:8000';
  let token = getAccessToken();

  if (!token || isExpired(token)) token = await refreshAccessToken({ baseUrl: apiBaseUrl.replace(/\/$/, '') });
  if (!token) {
    clearTokens();
    window.location.replace(loginPath);
    return null;
  }

  const claims = decodeJwt(token);
  const role = String(claims?.role || claims?.user_role || claims?.roles?.[0] || '').toUpperCase();
  if (allowedRoles.length && !allowedRoles.map(value => value.toUpperCase()).includes(role)) {
    showAccessDeniedPage();
    return null;
  }

  document.documentElement.removeAttribute('data-auth-pending');
  return claims;
}
