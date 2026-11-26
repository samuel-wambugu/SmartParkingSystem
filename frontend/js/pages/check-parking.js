import api, { ApiError } from '../api.js';
import { closeModal, initModals, openModal } from '../components/modal.js';
import { showToast } from '../components/toast.js';

const POLL_INTERVAL_MS = 3000;
const POLL_TIMEOUT_MS = 60000;
const PHONE_PATTERN = /^(07|01)\d{8}$/;

const elements = {
  lookupForm: document.querySelector('#lookup-form'),
  plateInput: document.querySelector('#plate-input'),
  lookupButton: document.querySelector('#lookup-button'),
  lookupFeedback: document.querySelector('#lookup-feedback'),
  resultCard: document.querySelector('#result-card'),
  resultPlate: document.querySelector('#result-plate'),
  resultStatus: document.querySelector('#result-status'),
  resultZone: document.querySelector('#result-zone'),
  resultEntry: document.querySelector('#result-entry'),
  resultDuration: document.querySelector('#result-duration'),
  resultRate: document.querySelector('#result-rate'),
  resultTotal: document.querySelector('#result-total'),
  payButton: document.querySelector('#pay-button'),
  paymentModal: document.querySelector('#payment-modal'),
  paymentFormState: document.querySelector('#payment-form-state'),
  paymentWaitingState: document.querySelector('#payment-waiting-state'),
  paymentForm: document.querySelector('#payment-form'),
  phoneInput: document.querySelector('#phone-input'),
  paymentFeedback: document.querySelector('#payment-feedback'),
  cancelPaymentButton: document.querySelector('#cancel-payment-button'),
};

const state = {
  session: null,
  durationTimer: null,
  paymentPoller: null,
  paymentCancelled: false,
};

function formatKes(value) {
  const amount = Number(value || 0);
  return `KES ${amount.toLocaleString('en-KE', { minimumFractionDigits: 0, maximumFractionDigits: 2 })}`;
}

function formatDateTime(value) {
  if (!value) return '-';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return new Intl.DateTimeFormat('en-KE', {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(date);
}

function formatDuration(startValue) {
  const start = new Date(startValue).getTime();
  if (!Number.isFinite(start)) return '-';
  const elapsedSeconds = Math.max(0, Math.floor((Date.now() - start) / 1000));
  const hours = Math.floor(elapsedSeconds / 3600);
  const minutes = Math.floor((elapsedSeconds % 3600) / 60);
  const seconds = elapsedSeconds % 60;
  return `${hours}h ${String(minutes).padStart(2, '0')}m ${String(seconds).padStart(2, '0')}s`;
}

function setFeedback(element, message = '') {
  element.textContent = message;
  element.hidden = !message;
}

function setLoading(isLoading) {
  elements.lookupButton.disabled = isLoading;
  elements.lookupButton.innerHTML = isLoading ? '<span class="spinner" aria-hidden="true"></span> Checking...' : 'Check parking';
}

function getPayload(data) {
  return data?.session || data?.data || data?.result || data;
}

function normalizeSession(data, fallbackPlate) {
  const payload = getPayload(data);
  const entryTime = payload?.entry_time || payload?.entered_at || payload?.start_time;
  const rate = payload?.rate ?? payload?.hourly_rate ?? payload?.rate_per_hour ?? 0;
  const total = payload?.total ?? payload?.amount_due ?? payload?.current_total ?? payload?.total_due;
  const status = String(payload?.status || data?.status || '').toUpperCase();

  return {
    ...payload,
    plate: payload?.plate || payload?.plate_number || fallbackPlate,
    zone: payload?.zone || payload?.parking_zone || payload?.location || payload?.location_name || '-',
    entryTime,
    rate: Number(rate || 0),
    total: total == null ? null : Number(total),
    status,
    paid: Boolean(payload?.paid || payload?.is_paid || ['PAID', 'COMPLETED', 'SUCCESS'].includes(status)),
  };
}

function calculateTotal() {
  if (!state.session) return 0;
  if (Number.isFinite(state.session.total)) return state.session.total;
  if (!state.session.entryTime || !state.session.rate) return 0;
  const elapsedHours = Math.max(1, (Date.now() - new Date(state.session.entryTime).getTime()) / 3600000);
  return Math.ceil(elapsedHours) * state.session.rate;
}

function renderDuration() {
  if (!state.session) return;
  elements.resultDuration.textContent = formatDuration(state.session.entryTime);
  if (state.session.total == null) elements.resultTotal.textContent = formatKes(calculateTotal());
}

function stopDurationTimer() {
  window.clearInterval(state.durationTimer);
  state.durationTimer = null;
}

function startDurationTimer() {
  stopDurationTimer();
  renderDuration();
  state.durationTimer = window.setInterval(renderDuration, 1000);
}

function renderSession() {
  const session = state.session;
  elements.resultPlate.textContent = session.plate;
  elements.resultZone.textContent = session.zone;
  elements.resultEntry.textContent = formatDateTime(session.entryTime);
  elements.resultRate.textContent = `${formatKes(session.rate)} / hour`;
  elements.resultTotal.textContent = formatKes(calculateTotal());
  elements.resultStatus.textContent = session.paid ? 'Paid' : 'Outstanding';
  elements.resultStatus.classList.toggle('status-badge--paid', session.paid);
  elements.payButton.hidden = session.paid;
  elements.resultCard.hidden = false;
  startDurationTimer();
}

function showLookupError(message) {
  elements.resultCard.hidden = true;
  setFeedback(elements.lookupFeedback, message);
}

function friendlyLookupError(error) {
  if (error instanceof ApiError && error.status === 404) return 'We could not find an active parking session for that registration.';
  if (error instanceof TypeError || error?.status === 0) return 'We could not reach the parking service. Check your connection and try again.';
  return error.message || 'We could not check that registration. Please try again.';
}

async function lookupSession(plate) {
  setFeedback(elements.lookupFeedback);
  setLoading(true);
  try {
    const data = await api.get(`/api/v1/sessions/lookup/?plate=${encodeURIComponent(plate)}`, { auth: false });
    if (data?.found === false || data?.not_found || data?.session === null) {
      throw new ApiError('We could not find an active parking session for that registration.', { status: 404, data });
    }
    state.session = normalizeSession(data, plate);
    renderSession();
  } catch (error) {
    showLookupError(friendlyLookupError(error));
  } finally {
    setLoading(false);
  }
}

function openPaymentForm() {
  state.paymentCancelled = false;
  setFeedback(elements.paymentFeedback);
  elements.paymentFormState.hidden = false;
  elements.paymentWaitingState.hidden = true;
  elements.phoneInput.value = '';
  openModal(elements.paymentModal);
}

function showPaymentWaiting() {
  elements.paymentFormState.hidden = true;
  elements.paymentWaitingState.hidden = false;
}

function stopPaymentPolling() {
  window.clearTimeout(state.paymentPoller);
  state.paymentPoller = null;
}

function paymentStatusMessage(status) {
  if (['CANCELLED', 'CANCELED'].includes(status)) return 'The M-Pesa payment was cancelled.';
  if (['FAILED', 'ERROR', 'EXPIRED'].includes(status)) return 'The M-Pesa payment could not be completed.';
  return 'The payment is still processing. Please try again shortly.';
}

async function pollPayment(paymentId) {
  const startedAt = Date.now();
  while (!state.paymentCancelled && Date.now() - startedAt < POLL_TIMEOUT_MS) {
    try {
      const data = await api.get(`/api/v1/payments/${encodeURIComponent(paymentId)}/status/`, { auth: false });
      const status = String(data?.status || data?.payment_status || '').toUpperCase();
      if (['SUCCESS', 'PAID', 'COMPLETED'].includes(status)) {
        stopPaymentPolling();
        state.session.paid = true;
        state.session.status = status;
        renderSession();
        closeModal(elements.paymentModal);
        showToast('Payment received. Your parking session is settled.', { variant: 'success' });
        return;
      }
      if (['FAILED', 'ERROR', 'EXPIRED', 'CANCELLED', 'CANCELED'].includes(status)) {
        stopPaymentPolling();
        closeModal(elements.paymentModal);
        showToast(paymentStatusMessage(status), { variant: 'error' });
        return;
      }
      await new Promise(resolve => {
        state.paymentPoller = window.setTimeout(resolve, POLL_INTERVAL_MS);
      });
    } catch (error) {
      stopPaymentPolling();
      closeModal(elements.paymentModal);
      showToast(error instanceof TypeError ? 'Payment status could not be reached. Check your connection.' : error.message, { variant: 'error' });
      return;
    }
  }

  if (!state.paymentCancelled) {
    stopPaymentPolling();
    closeModal(elements.paymentModal);
    showToast('Payment confirmation timed out. Check M-Pesa or try again.', { variant: 'warning' });
  }
}

async function startPayment(phone) {
  showPaymentWaiting();
  try {
    const data = await api.post('/api/v1/payments/stk-push/', {
      phone_number: phone,
      plate: state.session.plate,
      session_id: state.session.id || state.session.session_id,
      amount: calculateTotal(),
    }, { auth: false });
    const paymentId = data?.payment_id || data?.id || data?.transaction_id;
    if (!paymentId) throw new Error('Payment request did not return a transaction reference.');
    await pollPayment(paymentId);
  } catch (error) {
    stopPaymentPolling();
    elements.paymentFormState.hidden = false;
    elements.paymentWaitingState.hidden = true;
    setFeedback(elements.paymentFeedback, error instanceof TypeError ? 'Payment could not be started because the network is unavailable.' : error.message);
  }
}

function handlePaymentCancel() {
  state.paymentCancelled = true;
  stopPaymentPolling();
  closeModal(elements.paymentModal);
  showToast('Payment waiting was cancelled. No charge was made from this page.', { variant: 'warning' });
}

elements.plateInput.addEventListener('input', event => {
  const cursor = event.target.selectionStart;
  event.target.value = event.target.value.toUpperCase();
  event.target.setSelectionRange(cursor, cursor);
});

elements.lookupForm.addEventListener('submit', event => {
  event.preventDefault();
  const plate = elements.plateInput.value.trim().toUpperCase();
  if (!plate) return setFeedback(elements.lookupFeedback, 'Enter a vehicle registration number to continue.');
  lookupSession(plate);
});

elements.payButton.addEventListener('click', openPaymentForm);

elements.paymentForm.addEventListener('submit', event => {
  event.preventDefault();
  const phone = elements.phoneInput.value.replace(/[\s-]/g, '');
  elements.phoneInput.value = phone;
  if (!PHONE_PATTERN.test(phone)) {
    setFeedback(elements.paymentFeedback, 'Enter a valid Kenyan number starting with 07 or 01.');
    return;
  }
  setFeedback(elements.paymentFeedback);
  startPayment(phone);
});

elements.cancelPaymentButton.addEventListener('click', handlePaymentCancel);

elements.paymentModal.addEventListener('click', event => {
  if (event.target === elements.paymentModal || event.target.closest('[data-modal-close]')) {
    state.paymentCancelled = true;
    stopPaymentPolling();
  }
});

initModals();
