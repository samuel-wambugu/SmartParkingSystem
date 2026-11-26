import { guardRoute } from '../auth.js';
import { closeModal, initModals, openModal } from '../components/modal.js';
import { showToast } from '../components/toast.js';
import endpoints from '../endpoints.js';
import { mountShell } from '../shell.js';
import {
  clockTime, dateOnly, dateTime, emptyState, esc, friendlyError, kes, number,
  skeletonRows, statusBadge,
} from '../ui.js';

const ALL_NAV = [
  { id: 'overview', label: 'Overview', icon: 'dashboard', roles: ['ADMIN', 'COUNTY_ADMIN', 'REVENUE_OFFICER'] },
  { id: 'facilities', label: 'Facilities', icon: 'pin', roles: ['ADMIN', 'COUNTY_ADMIN', 'OPERATOR_OWNER'] },
  { id: 'sessions', label: 'Active sessions', icon: 'car', roles: ['ADMIN', 'COUNTY_ADMIN'] },
  { id: 'payments', label: 'Transactions', icon: 'ticket', roles: ['ADMIN', 'COUNTY_ADMIN', 'REVENUE_OFFICER', 'OPERATOR_OWNER'] },
  { id: 'accounts', label: 'User accounts', icon: 'users', roles: ['ADMIN'] },
  { id: 'enforcement', label: 'Enforcement', icon: 'chart', roles: ['ADMIN', 'COUNTY_ADMIN', 'ENFORCEMENT'] },
];

const ROLE_LABEL = {
  ADMIN: 'System administrator',
  COUNTY_ADMIN: 'County administrator',
  REVENUE_OFFICER: 'Revenue officer',
  OPERATOR_OWNER: 'Facility owner',
  ENFORCEMENT: 'Enforcement officer',
};

const state = {
  role: '',
  facilities: [],
  payments: [],
  selectedFacility: null,
  charts: {},
  loads: {},
};

const $ = selector => document.querySelector(selector);
const profile = JSON.parse(window.localStorage.getItem('smartparking_profile') || '{}');

const claims = await guardRoute({
  allowedRoles: ['ADMIN', 'COUNTY_ADMIN', 'REVENUE_OFFICER', 'OPERATOR_OWNER', 'ENFORCEMENT'],
  loginPath: 'login.html',
});

if (claims) start(claims.role);

function start(role) {
  state.role = role;
  const nav = ALL_NAV.filter(item => item.roles.includes(role));
  if (!nav.length) {
    document.body.innerHTML = '<main class="empty" style="padding:80px 24px"><div class="empty-title">No workspace for this role</div></main>';
    return;
  }
  mountShell({
    nav,
    user: profile,
    title: 'Administration',
    subtitle: 'Nyeri County parking and revenue',
    roleLabel: ROLE_LABEL[role] || role,
    onNavigate: showView,
  });
  initModals();
  bindEvents();
  showView(nav[0].id);
}

function showView(view) {
  document.querySelectorAll('[data-view]').forEach(section => {
    section.hidden = section.dataset.view !== view;
  });
  const loader = {
    overview: loadOverview,
    facilities: loadFacilities,
    sessions: loadSessions,
    payments: loadPayments,
    accounts: loadAccounts,
    enforcement: loadEnforcement,
  }[view];
  loader?.();
}

function alertBox(message) {
  const box = $('#page-alert');
  box.innerHTML = `<div class="alert error" role="alert">${esc(message)}</div>`;
  box.hidden = false;
}

function bindEvents() {
  $('#create-facility-btn')?.addEventListener('click', () => openFacilityModal());
  $('#facility-form')?.addEventListener('submit', saveFacility);
  $('#facilities-body')?.addEventListener('click', handleFacilityAction);
  $('#attendant-form')?.addEventListener('submit', assignAttendant);
  $('#attendants-list')?.addEventListener('click', removeAttendant);
  $('#create-account-btn')?.addEventListener('click', () => openAccountModal());
  $('#account-form')?.addEventListener('submit', saveAccount);
  $('#accounts-body')?.addEventListener('click', toggleAccount);
  $('#refresh-sessions')?.addEventListener('click', loadSessions);
  $('#payments-search')?.addEventListener('input', renderPayments);
  $('#payments-status')?.addEventListener('change', renderPayments);
  $('#export-csv')?.addEventListener('click', exportPayments);
  $('#fines-body')?.addEventListener('click', waiveFine);
  $('#alerts-body')?.addEventListener('click', acknowledgeAlert);
}

/* ------------------------------------------------------------------ overview */
async function loadOverview() {
  try {
    const data = await endpoints.overview();
    $('#rev-today').textContent = kes(data.revenue.today);
    $('#rev-week').textContent = kes(data.revenue.week);
    $('#rev-month').textContent = kes(data.revenue.month);
    $('#rev-year').textContent = kes(data.revenue.year);
    $('#live-occupied').textContent = number(data.occupancy.occupied);
    $('#live-capacity').textContent = `${number(data.occupancy.capacity)} tracked spaces across ${number(data.occupancy.facilities)} facilities`;
    $('#live-rate').textContent = `${Math.round((data.occupancy.rate || 0) * 100)}%`;
    $('#live-open').textContent = number((data.totals.pending_payments || 0) + (data.totals.outstanding_fines || 0));
    renderCharts(data);

    $('#recent-sessions-body').innerHTML = data.recent_sessions.length
      ? data.recent_sessions.map(item => `<tr>
          <td class="mono">${esc(item.plate_number)}</td>
          <td>${esc(item.facility || '—')}</td>
          <td>${clockTime(item.entry_time)}</td>
          <td>${statusBadge(item.status)}</td>
        </tr>`).join('')
      : `<tr><td colspan="4">${emptyState('No vehicles parked right now', 'Sessions appear as they start.')}</td></tr>`;

    $('#recent-payments-body').innerHTML = data.recent_payments.length
      ? data.recent_payments.map(item => `<tr>
          <td class="mono">${esc(item.plate_number)}</td>
          <td>${esc(item.provider)}</td>
          <td>${statusBadge(item.status)}</td>
          <td class="right">${kes(item.amount)}</td>
        </tr>`).join('')
      : `<tr><td colspan="4">${emptyState('No transactions yet', 'Verified payments will appear here.')}</td></tr>`;
  } catch (error) {
    alertBox(friendlyError(error));
  }
}

function renderCharts(data) {
  if (typeof Chart === 'undefined') return;
  const facilityCanvas = $('#chart-facility');
  const methodCanvas = $('#chart-method');
  state.charts.facility?.destroy();
  state.charts.method?.destroy();

  const facilityRows = data.by_facility || [];
  const methodRows = data.by_method || [];

  toggleChartEmpty(facilityCanvas, facilityRows.length === 0, 'No verified revenue yet', 'Successful payments will be charted by facility.');
  toggleChartEmpty(methodCanvas, methodRows.length === 0, 'No payment mix yet', 'Cash and M-Pesa totals appear after the first verified payment.');

  if (facilityRows.length) {
    state.charts.facility = new Chart(facilityCanvas, {
      type: 'bar',
      data: {
        labels: facilityRows.map(row => row.facility),
        datasets: [{ label: 'Revenue', data: facilityRows.map(row => Number(row.total)), backgroundColor: '#0f766e', borderRadius: 6, maxBarThickness: 44 }],
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        plugins: { legend: { display: false }, tooltip: { callbacks: { label: context => kes(context.parsed.y) } } },
        scales: {
          x: { grid: { display: false }, ticks: { color: '#5c6675' } },
          y: { beginAtZero: true, grid: { color: '#eef1ef' }, ticks: { color: '#5c6675', callback: value => number(value) } },
        },
      },
    });
  }
  if (methodRows.length) {
    state.charts.method = new Chart(methodCanvas, {
      type: 'doughnut',
      data: {
        labels: methodRows.map(row => row.method),
        datasets: [{ data: methodRows.map(row => Number(row.total)), backgroundColor: ['#0f766e', '#d97706', '#175cd3', '#8a94a6'], borderWidth: 0 }],
      },
      options: {
        responsive: true, maintainAspectRatio: false, cutout: '62%',
        plugins: { legend: { position: 'bottom', labels: { usePointStyle: true, color: '#5c6675' } } },
      },
    });
  }
}

function toggleChartEmpty(canvas, isEmpty, title, body) {
  const holder = canvas.parentElement;
  holder.querySelector('.chart-empty')?.remove();
  canvas.hidden = isEmpty;
  if (isEmpty) {
    const note = document.createElement('div');
    note.className = 'chart-empty';
    note.innerHTML = emptyState(title, body);
    holder.append(note);
  }
}

/* ---------------------------------------------------------------- facilities */
async function loadFacilities() {
  const body = $('#facilities-body');
  body.innerHTML = skeletonRows(8);
  try {
    const data = await endpoints.manageFacilities();
    state.facilities = data.facilities || [];
    renderFacilities();
  } catch (error) {
    body.innerHTML = `<tr><td colspan="8">${emptyState('Facilities unavailable', friendlyError(error))}</td></tr>`;
  }
}

function renderFacilities() {
  const body = $('#facilities-body');
  if (!state.facilities.length) {
    body.innerHTML = `<tr><td colspan="8">${emptyState('No facilities registered', 'Use “Register facility” to add the first parking location.')}</td></tr>`;
    return;
  }
  body.innerHTML = state.facilities.map(item => {
    const ratio = item.capacity ? Math.round((item.occupied / item.capacity) * 100) : 0;
    return `<tr>
      <td><span class="strong">${esc(item.name)}</span><div class="tiny muted">${esc(item.address)}</div></td>
      <td><span class="badge ${item.category === 'COUNTY' ? 'green' : 'info'}">${esc(item.category_label)}</span></td>
      <td>${esc(item.town)}</td>
      <td>${number(item.capacity)}</td>
      <td>${number(item.occupied)} (${ratio}%)</td>
      <td>${item.hourly_rate ? kes(item.hourly_rate) : '—'}</td>
      <td>${statusBadge(item.is_active ? item.status : 'CLOSED')}${item.is_active ? '' : ' <span class="badge">Inactive</span>'}</td>
      <td class="actions">
        <button class="btn small secondary" type="button" data-edit="${item.id}">Edit</button>
        ${state.role === 'ADMIN' ? `<button class="btn small ghost" type="button" data-attendants="${item.id}">Attendants</button>` : ''}
      </td>
    </tr>`;
  }).join('');
}

function openFacilityModal(facility = null) {
  $('#facility-feedback').innerHTML = '';
  $('#facility-title').textContent = facility ? `Edit ${facility.name}` : 'Register a parking facility';
  $('#facility-id').value = facility?.id || '';
  $('#facility-name').value = facility?.name || '';
  $('#facility-category').value = facility?.category || 'COUNTY';
  $('#facility-town').value = facility?.town || '';
  $('#facility-address').value = facility?.address || '';
  $('#facility-lat').value = facility?.latitude || '';
  $('#facility-lng').value = facility?.longitude || '';
  $('#facility-capacity').value = facility?.capacity ?? '';
  $('#facility-rate').value = facility?.hourly_rate ?? '';
  $('#facility-opens').value = facility?.opens_at || '';
  $('#facility-closes').value = facility?.closes_at || '';
  $('#facility-status').value = facility?.status || 'OPEN';
  openModal('#facility-modal');
}

function handleFacilityAction(event) {
  const edit = event.target.closest('[data-edit]');
  if (edit) {
    const facility = state.facilities.find(item => String(item.id) === edit.dataset.edit);
    if (facility) openFacilityModal(facility);
    return;
  }
  const attendants = event.target.closest('[data-attendants]');
  if (attendants) {
    const facility = state.facilities.find(item => String(item.id) === attendants.dataset.attendants);
    if (facility) openAttendantsModal(facility);
  }
}

async function saveFacility(event) {
  event.preventDefault();
  const feedback = $('#facility-feedback');
  feedback.innerHTML = '';
  const id = $('#facility-id').value;
  const body = {
    name: $('#facility-name').value.trim(),
    category: $('#facility-category').value,
    town: $('#facility-town').value.trim(),
    address: $('#facility-address').value.trim(),
    latitude: $('#facility-lat').value.trim(),
    longitude: $('#facility-lng').value.trim(),
    capacity: Number($('#facility-capacity').value),
    hourly_rate: $('#facility-rate').value,
    opens_at: $('#facility-opens').value || null,
    closes_at: $('#facility-closes').value || null,
    status: $('#facility-status').value,
  };
  if (!body.name || !body.town || !body.address || !body.latitude || !body.longitude) {
    feedback.innerHTML = '<div class="alert error">Name, town, address and coordinates are required.</div>';
    return;
  }
  const button = $('#facility-submit');
  button.disabled = true;
  button.innerHTML = '<span class="spinner"></span> Saving…';
  try {
    if (id) await endpoints.updateFacility(id, body);
    else await endpoints.createFacility(body);
    closeModal('#facility-modal');
    showToast(id ? 'Facility updated.' : 'Facility registered.', { variant: 'success' });
    await loadFacilities();
  } catch (error) {
    feedback.innerHTML = `<div class="alert error">${esc(friendlyError(error))}</div>`;
  } finally {
    button.disabled = false;
    button.textContent = 'Save facility';
  }
}

function openAttendantsModal(facility) {
  state.selectedFacility = facility;
  $('#attendants-subtitle').textContent = facility.name;
  $('#attendants-feedback').innerHTML = '';
  $('#attendant-username').value = '';
  renderAttendants();
  openModal('#attendants-modal');
}

function renderAttendants() {
  const facility = state.selectedFacility;
  const list = facility?.attendants || [];
  $('#attendants-list').innerHTML = list.length
    ? `<div class="stack-sm">${list.map(item => `<div class="row-between" style="padding:10px 12px;border:1px solid var(--border);border-radius:8px">
        <div><div class="strong small">${esc(item.username)}</div><div class="tiny muted">${esc(item.name || item.phone_number || '')}</div></div>
        <button class="btn small secondary" type="button" data-remove="${esc(item.username)}">Remove</button>
      </div>`).join('')}</div>`
    : '<p class="small muted">No attendants are assigned to this facility.</p>';
}

async function assignAttendant(event) {
  event.preventDefault();
  const username = $('#attendant-username').value.trim();
  if (!username || !state.selectedFacility) return;
  try {
    await endpoints.assignAttendant(state.selectedFacility.id, username);
    showToast(`${username} assigned.`, { variant: 'success' });
    $('#attendant-username').value = '';
    await refreshSelectedFacility();
  } catch (error) {
    $('#attendants-feedback').innerHTML = `<div class="alert error">${esc(friendlyError(error))}</div>`;
  }
}

async function removeAttendant(event) {
  const button = event.target.closest('[data-remove]');
  if (!button || !state.selectedFacility) return;
  try {
    await endpoints.unassignAttendant(state.selectedFacility.id, button.dataset.remove);
    showToast('Attendant removed.', { variant: 'success' });
    await refreshSelectedFacility();
  } catch (error) {
    $('#attendants-feedback').innerHTML = `<div class="alert error">${esc(friendlyError(error))}</div>`;
  }
}

async function refreshSelectedFacility() {
  const data = await endpoints.manageFacilities();
  state.facilities = data.facilities || [];
  const refreshed = state.facilities.find(item => item.id === state.selectedFacility?.id);
  if (refreshed) state.selectedFacility = refreshed;
  renderAttendants();
  renderFacilities();
}

/* ------------------------------------------------------------------ sessions */
async function loadSessions() {
  const body = $('#sessions-body');
  body.innerHTML = skeletonRows(4);
  try {
    const data = await endpoints.attendantSessions();
    const sessions = data.sessions || [];
    body.innerHTML = sessions.length ? sessions.map(item => `<tr>
      <td class="mono">${esc(item.plate_number)}</td>
      <td>${esc(item.facility?.name || '—')}</td>
      <td>${dateTime(item.entry_time)}</td>
      <td>${statusBadge(item.status)}</td>
    </tr>`).join('')
      : `<tr><td colspan="4">${emptyState('No active sessions', 'Vehicles currently parked appear here.')}</td></tr>`;
  } catch (error) {
    body.innerHTML = `<tr><td colspan="4">${emptyState('Sessions unavailable', friendlyError(error))}</td></tr>`;
  }
}

/* ------------------------------------------------------------------ payments */
async function loadPayments() {
  const body = $('#payments-body');
  body.innerHTML = skeletonRows(7);
  try {
    const data = await endpoints.transactions();
    state.payments = Array.isArray(data) ? data : [];
    renderPayments();
  } catch (error) {
    $('#payments-feedback').innerHTML = `<div class="alert error">${esc(friendlyError(error))}</div>`;
    body.innerHTML = `<tr><td colspan="7">${emptyState('Transactions unavailable', friendlyError(error))}</td></tr>`;
  }
}

function filteredPayments() {
  const term = ($('#payments-search')?.value || '').trim().toLowerCase();
  const status = $('#payments-status')?.value || '';
  return state.payments.filter(item => {
    if (status && item.status !== status) return false;
    if (!term) return true;
    return `${item.transaction_id} ${item.provider_reference || ''} ${item.phone_number || ''}`.toLowerCase().includes(term);
  });
}

function renderPayments() {
  const rows = filteredPayments();
  const body = $('#payments-body');
  body.innerHTML = rows.length ? rows.map(item => `<tr>
    <td class="mono">${esc(item.transaction_id)}</td>
    <td class="mono">${esc(item.provider_reference || '—')}</td>
    <td>${esc(item.provider)}</td>
    <td>${statusBadge(item.status)}</td>
    <td class="mono">${esc(item.phone_number || '—')}</td>
    <td>${dateOnly(item.created_at)}</td>
    <td class="right">${kes(item.amount)}</td>
  </tr>`).join('')
    : `<tr><td colspan="7">${emptyState('No transactions match', 'Adjust the filters or search term.')}</td></tr>`;
}

function exportPayments() {
  const rows = filteredPayments();
  if (!rows.length) {
    showToast('There are no transactions to export.', { variant: 'warning' });
    return;
  }
  const header = ['Transaction', 'Provider reference', 'Method', 'Status', 'Phone', 'Created', 'Amount'];
  const csv = [header, ...rows.map(item => [
    item.transaction_id, item.provider_reference || '', item.provider, item.status,
    item.phone_number || '', item.created_at, item.amount,
  ])].map(row => row.map(value => `"${String(value ?? '').replace(/"/g, '""')}"`).join(',')).join('\n');
  const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8;' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = `parking-transactions-${new Date().toISOString().slice(0, 10)}.csv`;
  link.click();
  URL.revokeObjectURL(url);
}

/* ------------------------------------------------------------------ accounts */
async function loadAccounts() {
  const body = $('#accounts-body');
  body.innerHTML = skeletonRows(6);
  try {
    const data = await endpoints.accounts();
    renderAccounts(Array.isArray(data) ? data : []);
  } catch (error) {
    body.innerHTML = `<tr><td colspan="6">${emptyState('Accounts unavailable', friendlyError(error))}</td></tr>`;
  }
}

function renderAccounts(accounts) {
  const body = $('#accounts-body');
  body.innerHTML = accounts.length ? accounts.map(item => `
    <tr>
      <td class="strong">${esc(item.username)}</td>
      <td>${esc([item.first_name, item.last_name].filter(Boolean).join(' ') || '—')}</td>
      <td><span class="badge">${esc(item.role)}</span></td>
      <td class="mono">${esc(item.phone_number || '—')}</td>
      <td>${item.is_access_enabled ? '<span class="badge success">Active</span>' : '<span class="badge danger">Suspended</span>'}</td>
      <td class="actions">${item.username === (profile.username || '') ? '<span class="tiny muted">This is you</span>'
        : `<button class="btn small secondary" type="button" data-account='${esc(JSON.stringify(item))}' data-enable="${item.is_access_enabled ? 'false' : 'true'}">${item.is_access_enabled ? 'Suspend' : 'Restore'}</button>`}</td>
    </tr>`).join('')
    : `<tr><td colspan="6">${emptyState('No accounts found')}</td></tr>`;
}

function openAccountModal() {
  $('#account-form').reset();
  $('#account-feedback').innerHTML = '';
  openModal('#account-modal');
}

async function saveAccount(event) {
  event.preventDefault();
  const feedback = $('#account-feedback');
  feedback.innerHTML = '';
  const body = {
    username: $('#account-username').value.trim(),
    phone_number: $('#account-phone').value.trim(),
    first_name: $('#account-first').value.trim(),
    last_name: $('#account-last').value.trim(),
    role: $('#account-role').value,
    password: $('#account-password').value,
  };
  if (!body.username || !body.phone_number || !body.password) {
    feedback.innerHTML = '<div class="alert error">Username, phone number and password are required.</div>';
    return;
  }
  const button = $('#account-submit');
  button.disabled = true;
  button.innerHTML = '<span class="spinner"></span> Creating…';
  try {
    await endpoints.upsertAccount(body);
    closeModal('#account-modal');
    showToast('Account created.', { variant: 'success' });
    await loadAccounts();
  } catch (error) {
    feedback.innerHTML = `<div class="alert error">${esc(friendlyError(error))}</div>`;
  } finally {
    button.disabled = false;
    button.textContent = 'Create account';
  }
}

async function toggleAccount(event) {
  const button = event.target.closest('[data-account]');
  if (!button) return;
  const account = JSON.parse(button.dataset.account);
  const enable = button.dataset.enable === 'true';
  if (!enable && !window.confirm(`Suspend ${account.username}? They will be signed out of new sessions.`)) return;
  try {
    await endpoints.upsertAccount({
      username: account.username,
      phone_number: account.phone_number || '0700000000',
      first_name: account.first_name || '',
      last_name: account.last_name || '',
      role: account.role,
      is_access_enabled: enable,
    });
    showToast(enable ? 'Account restored.' : 'Account suspended.', { variant: 'success' });
    await loadAccounts();
  } catch (error) {
    showToast(friendlyError(error), { variant: 'error' });
  }
}

/* --------------------------------------------------------------- enforcement */
async function loadEnforcement() {
  const finesBody = $('#fines-body');
  const alertsBody = $('#alerts-body');
  finesBody.innerHTML = skeletonRows(7);
  alertsBody.innerHTML = skeletonRows(5);
  try {
    const [fines, alerts] = await Promise.all([endpoints.fines(), endpoints.alerts()]);
    finesBody.innerHTML = fines.length ? fines.map(item => `<tr>
      <td class="mono">${esc(item.fine_id)}</td>
      <td class="mono">${esc(item.vehicle__plate_number || '—')}</td>
      <td>${esc(item.reason)}</td>
      <td>${statusBadge(item.status)}</td>
      <td>${dateOnly(item.created_at)}</td>
      <td class="right">${kes(item.amount)}</td>
      <td class="actions">${['PAID', 'WAIVED'].includes(item.status) ? '' : `<button class="btn small secondary" type="button" data-waive="${esc(item.fine_id)}">Waive</button>`}</td>
    </tr>`).join('')
      : `<tr><td colspan="7">${emptyState('No fines recorded', 'Fines are raised when a vehicle exits without payment.')}</td></tr>`;

    alertsBody.innerHTML = alerts.length ? alerts.map(item => `<tr>
      <td class="mono">${esc(item.alert_id)}</td>
      <td>${esc(item.message)}</td>
      <td>${statusBadge(item.status)}</td>
      <td>${item.sent_at ? dateTime(item.sent_at) : '—'}</td>
      <td class="actions">${item.status === 'ACKNOWLEDGED' ? '' : `<button class="btn small secondary" type="button" data-alert="${esc(item.alert_id)}">Acknowledge</button>`}</td>
    </tr>`).join('')
      : `<tr><td colspan="5">${emptyState('No authority alerts', 'Alerts appear when enforcement is notified.')}</td></tr>`;
  } catch (error) {
    finesBody.innerHTML = `<tr><td colspan="7">${emptyState('Enforcement data unavailable', friendlyError(error))}</td></tr>`;
    alertsBody.innerHTML = '';
  }
}

async function waiveFine(event) {
  const button = event.target.closest('[data-waive]');
  if (!button) return;
  if (!window.confirm('Waive this fine? This is recorded in the audit log.')) return;
  try {
    await endpoints.waiveFine(button.dataset.waive);
    showToast('Fine waived.', { variant: 'success' });
    await loadEnforcement();
  } catch (error) {
    showToast(friendlyError(error), { variant: 'error' });
  }
}

async function acknowledgeAlert(event) {
  const button = event.target.closest('[data-alert]');
  if (!button) return;
  try {
    await endpoints.acknowledgeAlert(button.dataset.alert);
    showToast('Alert acknowledged.', { variant: 'success' });
    await loadEnforcement();
  } catch (error) {
    showToast(friendlyError(error), { variant: 'error' });
  }
}
