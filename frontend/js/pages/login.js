import { clearTokens, getAccessClaims, isAuthenticated, setTokens } from '../auth.js';
import endpoints from '../endpoints.js';
import { friendlyError } from '../ui.js';

const ROLE_HOME = {
  MOTORIST: 'motorist.html',
  ATTENDANT: 'attendant.html',
  ADMIN: 'admin.html',
  COUNTY_ADMIN: 'admin.html',
  REVENUE_OFFICER: 'admin.html',
  OPERATOR_OWNER: 'admin.html',
  ENFORCEMENT: 'admin.html',
};

const form = document.querySelector('#login-form');
const alertBox = document.querySelector('#form-alert');
const button = document.querySelector('#login-button');

function redirectForRole(role) {
  const target = ROLE_HOME[String(role || '').toUpperCase()];
  if (!target) return false;
  window.location.replace(target);
  return true;
}

function showError(message) {
  alertBox.innerHTML = `<div class="alert error" role="alert">${message}</div>`;
  alertBox.hidden = false;
}

function setLoading(loading) {
  button.disabled = loading;
  button.innerHTML = loading ? '<span class="spinner"></span> Signing in…' : 'Sign in';
}

// Already signed in? Go straight to the right workspace.
if (isAuthenticated()) {
  const claims = getAccessClaims();
  if (redirectForRole(claims?.role)) {
    // navigating
  }
}

form.addEventListener('submit', async event => {
  event.preventDefault();
  alertBox.hidden = true;
  const username = form.username.value.trim();
  const password = form.password.value;
  const otp = form.otp.value.trim();

  if (!username || !password) {
    showError('Enter your username and password.');
    return;
  }

  setLoading(true);
  try {
    const payload = await endpoints.login({ username, password, ...(otp ? { otp } : {}) });
    if (!payload?.access) throw new Error('The sign-in service did not return an access token.');
    setTokens({ access: payload.access, refresh: payload.refresh });
    window.localStorage.setItem('smartparking_profile', JSON.stringify(payload.profile || {}));
    const role = payload.role || payload.profile?.role;
    if (!redirectForRole(role)) {
      clearTokens();
      showError('This account has no parking workspace. Contact the county administrator.');
      setLoading(false);
    }
  } catch (error) {
    showError(friendlyError(error).replace(/'/g, '&#39;'));
    setLoading(false);
  }
});
