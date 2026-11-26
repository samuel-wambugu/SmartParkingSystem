import { setTokens } from '../auth.js';
import endpoints from '../endpoints.js';
import { esc, friendlyError } from '../ui.js';

const form = document.querySelector('#register-form');
const alertBox = document.querySelector('#form-alert');
const button = document.querySelector('#register-button');

function showError(message) {
  alertBox.innerHTML = `<div class="alert error" role="alert">${esc(message)}</div>`;
  alertBox.hidden = false;
}

function setLoading(loading) {
  button.disabled = loading;
  button.innerHTML = loading ? '<span class="spinner"></span> Creating account…' : 'Create account';
}

form.plate_number.addEventListener('input', event => {
  event.target.value = event.target.value.toUpperCase();
});

form.phone_number.addEventListener('input', event => {
  event.target.value = event.target.value.replace(/[^\d+]/g, '');
});

form.addEventListener('submit', async event => {
  event.preventDefault();
  alertBox.hidden = true;

  const values = {
    username: form.username.value.trim(),
    first_name: form.first_name.value.trim(),
    last_name: form.last_name.value.trim(),
    phone_number: form.phone_number.value.trim(),
    plate_number: form.plate_number.value.trim(),
    password: form.password.value,
  };

  if (!values.username || !values.phone_number || !values.password) {
    showError('Username, phone number and password are required.');
    return;
  }
  if (!/^(\+?254|0)(7|1)\d{8}$/.test(values.phone_number.replace(/\s/g, ''))) {
    showError('Enter a Kenyan phone number, for example 0712345678.');
    return;
  }
  if (values.password.length < 12) {
    showError('Choose a password of at least 12 characters.');
    return;
  }

  setLoading(true);
  try {
    const payload = await endpoints.register(values);
    setTokens({ access: payload.access, refresh: payload.refresh });
    window.localStorage.setItem('smartparking_profile', JSON.stringify(payload.profile || {}));
    window.location.replace('motorist.html');
  } catch (error) {
    showError(friendlyError(error));
    setLoading(false);
  }
});
