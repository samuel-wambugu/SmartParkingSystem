import api, { ApiError } from '../api.js';
import { clearTokens, setTokens } from '../auth.js';

const ROLE_ROUTES = {
  admin: 'dashboard.html',
  enforcement: '../enforcement.html',
  owner: '../owner.html',
};

const elements = {
  form: document.querySelector('#login-form'),
  username: document.querySelector('#username'),
  password: document.querySelector('#password'),
  usernameError: document.querySelector('#username-error'),
  passwordError: document.querySelector('#password-error'),
  formError: document.querySelector('#form-error'),
  button: document.querySelector('#login-button'),
};

function setFieldError(input, messageElement, message = '') {
  input.setAttribute('aria-invalid', String(Boolean(message)));
  messageElement.textContent = message;
}

function clearErrors() {
  setFieldError(elements.username, elements.usernameError);
  setFieldError(elements.password, elements.passwordError);
  elements.formError.textContent = '';
  elements.formError.hidden = true;
}

function validateForm() {
  let valid = true;
  const username = elements.username.value.trim();
  const password = elements.password.value;

  if (!username) {
    setFieldError(elements.username, elements.usernameError, 'Enter your email or username.');
    valid = false;
  } else {
    setFieldError(elements.username, elements.usernameError);
  }

  if (!password) {
    setFieldError(elements.password, elements.passwordError, 'Enter your password.');
    valid = false;
  } else {
    setFieldError(elements.password, elements.passwordError);
  }

  return valid;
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

function getRole(data, accessToken) {
  const claims = decodeJwt(accessToken) || {};
  const responseRole = data?.role || data?.user?.role || data?.profile?.role;
  const claimRole = claims.role || claims.user_role || claims.user?.role || claims.roles?.[0];
  return String(responseRole || claimRole || '').trim().toLowerCase();
}

function getTokens(data) {
  return {
    access: data?.access || data?.access_token || data?.tokens?.access,
    refresh: data?.refresh || data?.refresh_token || data?.tokens?.refresh,
  };
}

function getLoginError(error) {
  if (error instanceof ApiError && [400, 401, 403].includes(error.status)) {
    return 'Those credentials were not recognised. Check them and try again.';
  }
  if (error instanceof TypeError || error?.status === 0) {
    return 'We could not reach the sign-in service. Check your connection and try again.';
  }
  return error.message || 'Sign-in failed. Please try again.';
}

function setLoading(isLoading) {
  elements.button.disabled = isLoading;
  elements.button.innerHTML = isLoading ? '<span class="spinner" aria-hidden="true"></span> Signing in...' : 'Sign in';
}

function showFormError(message) {
  elements.formError.textContent = message;
  elements.formError.hidden = false;
}

async function submitLogin() {
  clearErrors();
  if (!validateForm()) return;

  setLoading(true);
  try {
    const data = await api.post('/api/v1/auth/token/', {
      username: elements.username.value.trim(),
      password: elements.password.value,
    }, { auth: false });
    const tokens = getTokens(data);

    if (!tokens.access) {
      throw new Error('The sign-in service did not return an access token.');
    }

    const role = getRole(data, tokens.access);
    const route = ROLE_ROUTES[role];
    if (!route) {
      clearTokens();
      throw new Error('Your account does not have a supported workspace role.');
    }

    setTokens(tokens);
    window.location.assign(route);
  } catch (error) {
    showFormError(getLoginError(error));
    setLoading(false);
  }
}

elements.form.addEventListener('submit', event => {
  event.preventDefault();
  submitLogin();
});

elements.username.addEventListener('input', () => {
  setFieldError(elements.username, elements.usernameError);
  elements.formError.hidden = true;
});

elements.password.addEventListener('input', () => {
  setFieldError(elements.password, elements.passwordError);
  elements.formError.hidden = true;
});
