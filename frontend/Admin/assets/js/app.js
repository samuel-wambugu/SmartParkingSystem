const API_BASE = 'http://localhost:8000';
const STORAGE_KEY = 'smartparking_session';

function getSession() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch (error) {
    return null;
  }
}

function updateSessionBadge() {
  const state = document.getElementById('sessionState');
  const session = getSession();
  if (state) state.textContent = session && (session.access || session.access_token) ? 'Connected' : 'Demo mode';
}

async function apiFetch(path, options = {}) {
  const session = getSession();
  const headers = { 'Content-Type': 'application/json', ...(options.headers || {}) };
  if (session?.access || session?.access_token) headers.Authorization = `Bearer ${session.access || session.access_token}`;
  const response = await fetch(`${API_BASE}${path}`, { ...options, headers, mode: 'cors' });
  if (!response.ok) throw new Error(`Request failed (${response.status}): ${await response.text()}`);
  return response.headers.get('Content-Type')?.includes('application/json') ? response.json() : response.text();
}

function updateMetric(label, value) {
  const summaries = document.querySelectorAll('.summary-card strong');
  if (label === 'vehicles') summaries[0].textContent = value;
  if (label === 'active_sessions') summaries[1].textContent = value;
  if (label === 'revenue') summaries[2].textContent = value;
  if (label === 'open_fines') summaries[3].textContent = value;
}

async function loadAdminData() {
  updateSessionBadge();
  try {
    const [summary, payments, alerts, accounts] = await Promise.all([
      apiFetch('/api/reports/summary/'), apiFetch('/api/reports/payments/'),
      apiFetch('/api/reports/alerts/'), apiFetch('/api/accounts/')
    ]);
    updateMetric('vehicles', summary.vehicles ?? '0');
    updateMetric('active_sessions', summary.active_sessions ?? '0');
    updateMetric('revenue', `KSh ${Number(summary.revenue_collected || 0).toLocaleString()}`);
    updateMetric('open_fines', summary.outstanding_fines ?? '0');
    const accountTableBody = document.querySelectorAll('tbody')[0];
    if (Array.isArray(accounts) && accounts.length) accountTableBody.innerHTML = accounts.map((account) => `
      <tr><td>${account.username}</td><td><span class="badge neutral">${account.role}</span></td><td>${account.phone_number || '—'}</td>
      <td><span class="badge ${account.is_access_enabled ? 'success' : 'danger'}">${account.is_access_enabled ? 'Enabled' : 'Suspended'}</span></td>
      <td>${account.default_plate_number || '—'}</td></tr>
    `).join('');
    const paymentTableBody = document.querySelectorAll('tbody')[1];
    if (Array.isArray(payments) && payments.length) paymentTableBody.innerHTML = payments.slice(0, 5).map((tx) => `
      <tr><td>${tx.transaction_id}</td><td>${tx.provider}</td><td>KSh ${Number(tx.amount || 0).toLocaleString()}</td>
      <td><span class="badge ${tx.status === 'SUCCESS' ? 'success' : tx.status === 'FAILED' ? 'warning' : 'neutral'}">${tx.status}</span></td>
      <td>${new Date(tx.created_at).toLocaleString()}</td></tr>
    `).join('');
    const alertsList = document.querySelector('.activity-card .list-stack');
    if (Array.isArray(alerts) && alerts.length) alertsList.innerHTML = alerts.slice(0, 4).map((alert) => `
      <div class="activity-item"><div><strong>Alert #${alert.alert_id}</strong><p>${alert.message || 'Authority update'}</p></div>
      <span class="badge ${alert.status === 'SENT' ? 'success' : alert.status === 'PENDING' ? 'warning' : 'neutral'}">${alert.status}</span></div>
    `).join('');
  } catch (error) {
    console.error(error);
    const accountTableBody = document.querySelectorAll('tbody')[0];
    accountTableBody.innerHTML = '<tr><td colspan="5" class="muted">Add a valid token in localStorage as smartparking_session to load real backend data.</td></tr>';
  }
}

async function saveStaffAccount(event) {
  event.preventDefault();
  const payload = {
    username: document.getElementById('account-username').value.trim(),
    role: document.getElementById('account-role').value,
    phone_number: document.getElementById('account-phone').value.trim(),
    email: document.getElementById('account-email').value.trim(),
    password: document.getElementById('account-password').value,
    is_access_enabled: document.getElementById('account-access').value === 'true',
  };
  try {
    await apiFetch('/api/accounts/upsert/', { method: 'POST', body: JSON.stringify(payload) });
    alert(`${payload.username} was saved with ${payload.is_access_enabled ? 'approved' : 'suspended'} access.`);
    event.target.reset();
    loadAdminData();
  } catch (error) {
    alert(error.message);
  }
}

document.getElementById('refreshAdminData')?.addEventListener('click', loadAdminData);
document.getElementById('account-form')?.addEventListener('submit', saveStaffAccount);
document.getElementById('focusAccountForm')?.addEventListener('click', () => document.getElementById('account-username')?.focus());
loadAdminData();
