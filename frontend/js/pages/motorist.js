import { getAccessClaims } from '../auth.js';
import { guardRoute } from '../auth.js';
import { closeModal, initModals, openModal } from '../components/modal.js';
import { showToast } from '../components/toast.js';
import endpoints from '../endpoints.js';
import { mountShell } from '../shell.js';
import {
  clockTime, dateTime, elapsedClock, emptyState, esc, friendlyError, kes,
  minutesLabel, number, skeletonRows, statusBadge,
} from '../ui.js';

const state = {
  facilities: [],
  vehicles: [],
  sessions: [],
  payments: [],
  active: null,
  timer: null,
  quoteTimer: null,
  poller: null,
  view: 'overview',
};

const $ = selector => document.querySelector(selector);
const profile = JSON.parse(window.localStorage.getItem('smartparking_profile') || '{}');

const claims = await guardRoute({ allowedRoles: ['MOTORIST'], loginPath: 'login.html' });
if (claims) start();

function start() {
  mountShell({
    nav: [
      { id: 'overview', label: 'Overview', icon: 'dashboard' },
      { id: 'vehicles', label: 'My vehicles', icon: 'car' },
      { id: 'history', label: 'Parking history', icon: 'ticket' },
      { id: 'receipts', label: 'Receipts', icon: 'chart' },
    ],
    user: profile,
    title: 'My parking',
    subtitle: 'Nyeri County parking service',
    roleLabel: 'Motorist',
    onNavigate: showView,
  });
  initModals();
  bindEvents();
  refresh();
}

function showView(view) {
  state.view = view;
  document.querySelectorAll('[data-view]').forEach(section => {
    section.hidden = section.dataset.view !== view;
  });
  if (view === 'history') loadHistory();
  if (view === 'receipts') loadPayments();
}

function bindEvents() {
  $('#start-form').addEventListener('submit', startSession);
  $('#vehicle-form').addEventListener('submit', addVehicle);
  $('#pay-form').addEventListener('submit', submitPayment);
  $('#new-plate').addEventListener('input', event => {
    event.target.value = event.target.value.toUpperCase();
  });
  document.querySelector('#active-wrap').addEventListener('click', handleActiveAction);
  $('#vehicles-grid').addEventListener('click', handleVehicleAction);
}

async function refresh() {
  try {
    const [facilities, vehicles, sessions] = await Promise.all([
      endpoints.facilities({ available_only: '1' }),
      endpoints.vehicles(),
      endpoints.mySessions({ status: 'active' }),
    ]);
    state.facilities = facilities.facilities || [];
    state.vehicles = vehicles.vehicles || [];
    state.sessions = sessions.sessions || [];
    state.active = state.sessions[0] || null;
    renderActive();
    renderStartOptions();
    renderVehicles();
    document.querySelector('#stat-vehicles').textContent = number(state.vehicles.length);
    loadHistorySummary();
  } catch (error) {
    showAlert(friendlyError(error));
  }
}

function showAlert(message) {
  const box = $('#page-alert');
  box.innerHTML = `<div class="alert error" role="alert">${esc(message)}</div>`;
  box.hidden = false;
}

function renderStartOptions() {
  const facilitySelect = $('#facility-select');
  const vehicleSelect = $('#vehicle-select');
  const available = state.facilities.filter(item => item.is_open && item.available > 0);

  facilitySelect.innerHTML = available.length
    ? available.map(item => `<option value="${item.id}">${esc(item.name)} — ${number(item.available)} free${item.hourly_rate ? ` · ${kes(item.hourly_rate)}/h` : ''}</option>`).join('')
    : '<option value="">No facilities with space right now</option>';

  vehicleSelect.innerHTML = state.vehicles.length
    ? state.vehicles.map(item => `<option value="${esc(item.plate_number)}">${esc(item.plate_number)} · ${esc(item.vehicle_type.toLowerCase())}</option>`).join('')
    : '<option value="">No vehicles registered</option>';

  const disabled = !available.length || !state.vehicles.length || Boolean(state.active);
  $('#start-button').disabled = disabled;
  $('#start-card').hidden = Boolean(state.active);
}

function renderActive() {
  window.clearInterval(state.timer);
  const wrap = $('#active-wrap');
  if (!state.active) {
    wrap.innerHTML = `<div class="card"><div class="card-body">${emptyState(
      'No active parking session',
      'Choose a facility below and start a session when you arrive.',
      'P',
    )}</div></div>`;
    return;
  }
  const session = state.active;
  const facility = session.facility || {};
  wrap.innerHTML = `
    <div class="active-session">
      <div class="session-head">
        <div>
          <span class="eyebrow">Active session</span>
          <div class="session-plate">${esc(session.plate_number)}</div>
          <div class="small muted">${esc(facility.name || 'Registered facility')} · ${esc(facility.town || '')}</div>
        </div>
        <div class="right">
          ${statusBadge(session.status)}
          <div class="session-timer" id="session-timer">${elapsedClock(session.entry_time)}</div>
          <div class="tiny muted">Elapsed since ${clockTime(session.entry_time)}</div>
        </div>
      </div>
      <div class="session-facts">
        <div class="fact"><div class="k">Entry time</div><div class="v">${dateTime(session.entry_time)}</div></div>
        <div class="fact"><div class="k">Rate</div><div class="v">${kes(session.hourly_rate)} / hour</div></div>
        <div class="fact"><div class="k">Amount due now</div><div class="v" id="session-amount">${kes(session.amount_due)}</div></div>
        <div class="fact"><div class="k">Session</div><div class="v mono">${esc(session.session_id)}</div></div>
      </div>
      <div class="row wrap" style="margin-top:20px">
        <button class="btn" type="button" data-action="pay">Pay with M-Pesa</button>
        <button class="btn secondary" type="button" data-action="exit">End session / exit</button>
        <span class="small muted">Cash is recorded by the attendant at the gate.</span>
      </div>
    </div>`;

  state.timer = window.setInterval(() => {
    const timer = document.querySelector('#session-timer');
    if (timer) timer.textContent = elapsedClock(session.entry_time);
  }, 1000);

  refreshQuote();
  window.clearInterval(state.quoteTimer);
  state.quoteTimer = window.setInterval(refreshQuote, 60000);
}

async function refreshQuote() {
  if (!state.active) return;
  try {
    const quote = await endpoints.quote(state.active.session_id);
    state.active.amount_due = quote.amount_due;
    const amount = document.querySelector('#session-amount');
    if (amount) amount.textContent = kes(quote.amount_due);
  } catch {
    /* the next tick retries; the displayed estimate stays */
  }
}

function handleActiveAction(event) {
  const button = event.target.closest('[data-action]');
  if (!button || !state.active) return;
  if (button.dataset.action === 'pay') openPayment();
  if (button.dataset.action === 'exit') requestExit();
}

function openPayment() {
  $('#pay-feedback').innerHTML = '';
  $('#pay-amount').textContent = kes(state.active?.amount_due || 0);
  $('#pay-phone').value = profile.phone_number || '';
  openModal('#pay-modal');
}

async function startSession(event) {
  event.preventDefault();
  const feedback = $('#start-feedback');
  feedback.innerHTML = '';
  const facilityId = $('#facility-select').value;
  const plate = $('#vehicle-select').value;
  if (!facilityId || !plate) {
    feedback.innerHTML = '<div class="alert warning">Choose a facility and a vehicle, or add a vehicle first.</div>';
    return;
  }
  const button = $('#start-button');
  button.disabled = true;
  button.innerHTML = '<span class="spinner"></span> Starting…';
  try {
    const session = await endpoints.startSession({ facility_id: Number(facilityId), plate_number: plate });
    state.active = session;
    showToast('Parking session started.', { variant: 'success' });
    renderActive();
    renderStartOptions();
    loadHistorySummary();
  } catch (error) {
    feedback.innerHTML = `<div class="alert error">${esc(friendlyError(error))}</div>`;
  } finally {
    button.disabled = false;
    button.textContent = 'Start parking';
  }
}

async function submitPayment(event) {
  event.preventDefault();
  const feedback = $('#pay-feedback');
  feedback.innerHTML = '';
  const phone = $('#pay-phone').value.replace(/[\s-]/g, '');
  if (!/^(\+?254|0)(7|1)\d{8}$/.test(phone)) {
    feedback.innerHTML = '<div class="alert error">Enter a valid Kenyan phone number, for example 0712345678.</div>';
    return;
  }
  if (!state.active) return;

  const button = $('#pay-submit');
  button.disabled = true;
  button.innerHTML = '<span class="spinner"></span> Sending…';
  try {
    const payment = await endpoints.pay({
      parking_session_id: state.active.session_id,
      phone_number: phone,
      provider: 'MPESA',
    });
    feedback.innerHTML = '<div class="alert info">Request sent. Approve the M-Pesa prompt on your phone; this page checks the result.</div>';
    await pollPayment(payment.transaction_id);
  } catch (error) {
    feedback.innerHTML = `<div class="alert error">${esc(friendlyError(error))}</div>`;
  } finally {
    button.disabled = false;
    button.textContent = 'Send payment request';
  }
}

async function pollPayment(transactionId) {
  const deadline = Date.now() + 90000;
  const feedback = $('#pay-feedback');
  while (Date.now() < deadline) {
    await new Promise(resolve => { state.poller = window.setTimeout(resolve, 4000); });
    let status;
    try {
      status = await endpoints.paymentStatus(transactionId);
    } catch {
      continue;
    }
    if (String(status.status).toUpperCase() === 'SUCCESS') {
      closeModal('#pay-modal');
      showToast('Payment confirmed. Your session is settled.', { variant: 'success' });
      await refresh();
      loadHistorySummary();
      return;
    }
    if (['FAILED', 'CANCELED'].includes(String(status.status).toUpperCase())) {
      feedback.innerHTML = '<div class="alert error">The payment did not go through. Try again or pay the attendant.</div>';
      return;
    }
  }
  feedback.innerHTML = '<div class="alert warning">No confirmation yet. The payment is still processing — do not pay twice. Check your M-Pesa messages or ask the attendant.</div>';
}

async function requestExit() {
  if (!state.active) return;
  try {
    const closed = await endpoints.exitSession(state.active.session_id);
    showToast(`Session closed. ${closed.exit_cleared ? 'Have a good trip.' : ''}`, { variant: 'success' });
    state.active = null;
    await refresh();
  } catch (error) {
    if (error.status === 402) {
      showToast(`KES ${error.data?.amount_due || state.active.amount_due} is still due. Pay first.`, { variant: 'warning' });
      openPayment();
      return;
    }
    showToast(friendlyError(error), { variant: 'error' });
  }
}

async function addVehicle(event) {
  event.preventDefault();
  const feedback = $('#vehicles-feedback');
  feedback.innerHTML = '';
  const plate = $('#new-plate').value.trim();
  const vehicleType = $('#new-type').value;
  if (!plate) return;
  const button = $('#vehicle-button');
  button.disabled = true;
  try {
    await endpoints.addVehicle({ plate_number: plate, vehicle_type: vehicleType });
    showToast('Vehicle added.', { variant: 'success' });
    $('#vehicle-form').reset();
    await refresh();
  } catch (error) {
    feedback.innerHTML = `<div class="alert error">${esc(friendlyError(error))}</div>`;
  } finally {
    button.disabled = false;
  }
}

function renderVehicles() {
  const grid = $('#vehicles-grid');
  if (!state.vehicles.length) {
    grid.innerHTML = `<div class="card" style="grid-column:1/-1">${emptyState('No vehicles yet', 'Add the registration numbers you park with.')}</div>`;
    return;
  }
  grid.innerHTML = state.vehicles.map(item => `
    <article class="facility-card">
      <div class="facility-top">
        <div>
          <h3 class="mono">${esc(item.plate_number)}</h3>
          <div class="meta">${esc(item.vehicle_type.charAt(0) + item.vehicle_type.slice(1).toLowerCase())}</div>
        </div>
        ${item.active_session ? statusBadge(item.active_session.status) : '<span class="badge">Idle</span>'}
      </div>
      ${item.active_session ? `<div class="small muted">Parked at ${esc(item.active_session.facility?.name || 'a facility')} since ${clockTime(item.active_session.entry_time)}</div>` : ''}
      <div class="facility-foot">
        <span></span>
        <button class="btn small secondary" type="button" data-remove="${esc(item.plate_number)}" ${item.active_session ? 'disabled' : ''}>Remove</button>
      </div>
    </article>`).join('');
}

async function handleVehicleAction(event) {
  const button = event.target.closest('[data-remove]');
  if (!button) return;
  const plate = button.dataset.remove;
  if (!window.confirm(`Remove ${plate} from your account?`)) return;
  try {
    await endpoints.deleteVehicle(plate);
    showToast('Vehicle removed.', { variant: 'success' });
    await refresh();
  } catch (error) {
    showToast(friendlyError(error), { variant: 'error' });
  }
}

async function loadHistorySummary() {
  try {
    const history = await endpoints.mySessions();
    const sessions = history.sessions || [];
    const thisMonth = sessions.filter(item => new Date(item.entry_time).getMonth() === new Date().getMonth());
    document.querySelector('#stat-sessions').textContent = number(thisMonth.length);
    state.history = sessions;
    renderHistory(sessions);
  } catch {
    /* summary is secondary */
  }
}

function renderHistory(sessions) {
  const body = $('#history-body');
  if (!body) return;
  if (!sessions.length) {
    body.innerHTML = `<tr><td colspan="7">${emptyState('No parking sessions yet', 'Your first session will appear here.')}</td></tr>`;
    return;
  }
  body.innerHTML = sessions.map(item => `
    <tr>
      <td>${esc(item.facility?.name || '—')}</td>
      <td class="mono">${esc(item.plate_number)}</td>
      <td>${dateTime(item.entry_time)}</td>
      <td>${item.exit_time ? dateTime(item.exit_time) : '—'}</td>
      <td>${minutesLabel(item.duration_minutes)}</td>
      <td>${statusBadge(item.status)}</td>
      <td class="right">${kes(item.amount_due)}</td>
    </tr>`).join('');
}

async function loadHistory() {
  const body = $('#history-body');
  body.innerHTML = skeletonRows(7);
  try {
    const data = await endpoints.mySessions();
    renderHistory(data.sessions || []);
  } catch (error) {
    body.innerHTML = `<tr><td colspan="7">${emptyState('History unavailable', friendlyError(error))}</td></tr>`;
  }
}

async function loadPayments() {
  const body = $('#receipts-body');
  body.innerHTML = skeletonRows(7);
  try {
    const data = await endpoints.myPayments();
    state.payments = data.payments || [];
    const verified = state.payments.filter(item => item.status === 'SUCCESS');
    const total = verified.reduce((sum, item) => sum + Number(item.amount || 0), 0);
    const stat = document.querySelector('#stat-paid');
    if (stat) stat.textContent = kes(total);
    body.innerHTML = state.payments.length ? state.payments.map(item => `
      <tr>
        <td class="mono">${esc(item.receipt_number)}</td>
        <td>${esc(item.facility || '—')}</td>
        <td class="mono">${esc(item.plate_number)}</td>
        <td>${esc(item.method)}</td>
        <td>${statusBadge(item.status)}</td>
        <td>${item.paid_at ? dateTime(item.paid_at) : '—'}</td>
        <td class="right">${kes(item.amount)}</td>
      </tr>`).join('')
      : `<tr><td colspan="7">${emptyState('No receipts yet', 'Receipts appear after a verified payment.')}</td></tr>`;
  } catch (error) {
    body.innerHTML = `<tr><td colspan="7">${emptyState('Receipts unavailable', friendlyError(error))}</td></tr>`;
  }
}
