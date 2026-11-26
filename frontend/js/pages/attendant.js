import { guardRoute } from '../auth.js';
import { closeModal, initModals, openModal } from '../components/modal.js';
import { showToast } from '../components/toast.js';
import endpoints from '../endpoints.js';
import { mountShell } from '../shell.js';
import {
  clockTime, dateTime, emptyState, esc, friendlyError, kes, minutesLabel,
  number, skeletonRows, statusBadge,
} from '../ui.js';

const state = { sessions: [], facilities: [], selected: null, refreshTimer: null };
const profile = JSON.parse(window.localStorage.getItem('smartparking_profile') || '{}');
const $ = selector => document.querySelector(selector);

const claims = await guardRoute({ allowedRoles: ['ATTENDANT'], loginPath: 'login.html' });
if (claims) start();

function start() {
  mountShell({
    nav: [
      { id: 'sessions', label: 'Live sessions', icon: 'dashboard' },
      { id: 'facilities', label: 'My facilities', icon: 'pin' },
      { id: 'collections', label: 'Collections', icon: 'ticket' },
    ],
    user: profile,
    title: 'Attendant console',
    subtitle: 'Vehicles and payments in your facilities',
    roleLabel: 'Parking attendant',
    onNavigate: showView,
  });
  initModals();
  $('#refresh-sessions').addEventListener('click', load);
  $('#sessions-body').addEventListener('click', handleAction);
  $('#cash-form').addEventListener('submit', submitCash);
  load();
  state.refreshTimer = window.setInterval(load, 30000);
}

function showView(view) {
  document.querySelectorAll('[data-view]').forEach(section => {
    section.hidden = section.dataset.view !== view;
  });
  if (view === 'collections') loadCollections();
}

function alertBox(message) {
  const box = $('#page-alert');
  box.innerHTML = `<div class="alert error">${esc(message)}</div>`;
  box.hidden = false;
}

async function load() {
  const body = $('#sessions-body');
  if (!state.sessions.length) body.innerHTML = skeletonRows(8);
  try {
    const [sessions, facilities] = await Promise.all([
      endpoints.attendantSessions(),
      endpoints.attendantFacilities(),
    ]);
    state.sessions = sessions.sessions || [];
    state.facilities = facilities.facilities || [];
    renderSessions();
    renderFacilities();
    $('#stat-active').textContent = number(state.sessions.length);
    $('#stat-facilities').textContent = number(state.facilities.length);
    await loadCollections(true);
  } catch (error) {
    alertBox(friendlyError(error));
    body.innerHTML = `<tr><td colspan="8">${emptyState('Sessions could not be loaded', friendlyError(error))}</td></tr>`;
  }
}

function renderSessions() {
  const body = $('#sessions-body');
  if (!state.sessions.length) {
    body.innerHTML = `<tr><td colspan="8">${emptyState('No vehicles are parked right now', 'New sessions in your facilities appear here automatically.')}</td></tr>`;
    return;
  }
  body.innerHTML = state.sessions.map(session => `
    <tr>
      <td><span class="mono strong">${esc(session.plate_number)}</span>${session.owner_username ? `<div class="tiny muted">${esc(session.owner_username)}</div>` : ''}</td>
      <td>${esc(session.facility?.name || '—')}</td>
      <td>${clockTime(session.entry_time)}<div class="tiny muted">${dateTime(session.entry_time)}</div></td>
      <td>${minutesLabel(session.duration_minutes)}</td>
      <td>${kes(session.hourly_rate)}</td>
      <td class="strong">${kes(session.amount_due)}</td>
      <td>${statusBadge(session.status)}</td>
      <td class="actions">
        <button class="btn small" type="button" data-cash="${esc(session.session_id)}">Record cash</button>
        <button class="btn small secondary" type="button" data-exit="${esc(session.session_id)}">Release</button>
      </td>
    </tr>`).join('');
}

function renderFacilities() {
  const grid = $('#facility-grid');
  if (!state.facilities.length) {
    grid.innerHTML = `<div class="card" style="grid-column:1/-1">${emptyState('No facilities assigned', 'Ask the county administrator to assign you to a parking facility.')}</div>`;
    return;
  }
  grid.innerHTML = state.facilities.map(item => {
    const ratio = item.capacity ? Math.min(100, Math.round((item.occupied / item.capacity) * 100)) : 0;
    return `<article class="facility-card">
      <div class="facility-top">
        <div><h3>${esc(item.name)}</h3><div class="meta">${esc(item.address)}, ${esc(item.town)}</div></div>
        ${item.is_open ? '<span class="badge success">Open</span>' : '<span class="badge">Closed</span>'}
      </div>
      <div class="row wrap gap-2">
        <span class="badge ${item.category === 'COUNTY' ? 'green' : 'info'}">${esc(item.category_label)}</span>
        <span class="badge">${number(item.available)} free of ${number(item.capacity)}</span>
      </div>
      <div class="capacity-bar ${ratio >= 90 ? 'full' : ratio >= 70 ? 'warn' : ''}"><span style="width:${ratio}%"></span></div>
      <div class="facility-foot">
        <div class="small muted">${item.hourly_rate ? `${kes(item.hourly_rate)} / hour` : 'Rate not set'}</div>
        <div class="small muted">${number(item.occupied)} parked</div>
      </div>
    </article>`;
  }).join('');
}

async function loadCollections(quiet = false) {
  const body = $('#collections-body');
  if (!quiet) body.innerHTML = skeletonRows(5);
  try {
    const data = await endpoints.collections();
    $('#stat-cash').textContent = kes(data.total);
    $('#collections-total').textContent = kes(data.total);
    body.innerHTML = data.collections.length ? data.collections.map(item => `
      <tr>
        <td class="mono">${esc(item.receipt_number)}</td>
        <td class="mono">${esc(item.plate_number)}</td>
        <td>${esc(item.facility || '—')}</td>
        <td>${clockTime(item.paid_at)}</td>
        <td class="right">${kes(item.amount)}</td>
      </tr>`).join('')
      : `<tr><td colspan="5">${emptyState('No cash collected today yet', 'Recorded cash payments appear here.')}</td></tr>`;
  } catch (error) {
    if (!quiet) body.innerHTML = `<tr><td colspan="5">${emptyState('Collections unavailable', friendlyError(error))}</td></tr>`;
  }
}

function handleAction(event) {
  const cashButton = event.target.closest('[data-cash]');
  if (cashButton) {
    state.selected = state.sessions.find(item => item.session_id === cashButton.dataset.cash);
    if (!state.selected) return;
    $('#cash-amount').textContent = kes(state.selected.amount_due);
    $('#cash-subtitle').textContent = `${state.selected.plate_number} · ${state.selected.facility?.name || ''}`;
    $('#cash-feedback').innerHTML = '';
    $('#cash-note').value = '';
    openModal('#cash-modal');
    return;
  }
  const exitButton = event.target.closest('[data-exit]');
  if (exitButton) release(exitButton.dataset.exit);
}

async function submitCash(event) {
  event.preventDefault();
  if (!state.selected) return;
  const button = $('#cash-submit');
  button.disabled = true;
  button.innerHTML = '<span class="spinner"></span> Recording…';
  try {
    const receipt = await endpoints.recordCash(state.selected.session_id, { note: $('#cash-note').value.trim() });
    closeModal('#cash-modal');
    showToast(`Cash recorded. Receipt ${receipt.receipt_number} · ${kes(receipt.amount)}`, { variant: 'success' });
    await load();
  } catch (error) {
    $('#cash-feedback').innerHTML = `<div class="alert error">${esc(friendlyError(error))}</div>`;
  } finally {
    button.disabled = false;
    button.textContent = 'Record payment';
  }
}

async function release(sessionId) {
  try {
    const closed = await endpoints.exitSession(sessionId);
    showToast(`Vehicle ${closed.plate_number} released.`, { variant: 'success' });
    await load();
  } catch (error) {
    if (error.status === 402) {
      showToast(`Payment of ${kes(error.data?.amount_due)} is outstanding. Record it first.`, { variant: 'warning' });
      return;
    }
    showToast(friendlyError(error), { variant: 'error' });
  }
}
