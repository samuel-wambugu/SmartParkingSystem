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

async function loadAttendantData() {
  updateSessionBadge();
  try {
    const [slots, activeSessions, fines, alerts] = await Promise.all([
      apiFetch('/api/parking/availability/'),
      apiFetch('/api/parking/active/'),
      apiFetch('/api/enforcement/fines/'),
      apiFetch('/api/enforcement/alerts/')
    ]);
    const summaryMetrics = document.querySelectorAll('.summary-card strong');
    summaryMetrics[0].textContent = Array.isArray(activeSessions) ? activeSessions.length : '0';
    summaryMetrics[1].textContent = slots?.available_count || '0';
    summaryMetrics[2].textContent = Array.isArray(fines) ? fines.length : '0';
    summaryMetrics[3].textContent = Array.isArray(alerts) ? alerts.length : '0';
    const slotTableBody = document.querySelectorAll('tbody')[0];
    if (Array.isArray(slots?.slots) && slots.slots.length) {
      slotTableBody.innerHTML = slots.slots.slice(0, 6).map((slot) => `
        <tr><td>${slot.slot_id}</td><td>${slot.location_name || 'Gate'}</td>
        <td><span class="badge ${slot.status === 'AVAILABLE' ? 'success' : 'neutral'}">${slot.status}</span></td><td>Just now</td></tr>
      `).join('');
    }
    const sessionList = document.querySelectorAll('.activity-card .list-stack')[0];
    if (Array.isArray(activeSessions) && activeSessions.length) {
      sessionList.innerHTML = activeSessions.slice(0, 4).map((session) => `
        <div class="activity-item"><div><strong>${session.plate_number}</strong>
        <p>Slot ${session.parking_slot__slot_id} • ${new Date(session.entry_time).toLocaleTimeString()}</p></div>
        <span class="badge success">Active</span></div>
      `).join('');
    }
    const alertsList = document.getElementById('attendant-alerts');
    if (alertsList && Array.isArray(alerts) && alerts.length) {
      alertsList.innerHTML = alerts.slice(0, 5).map((alert) => `
        <div class="activity-item"><div><strong>Alert #${alert.alert_id}</strong>
        <p>${alert.message || 'Authority update'}</p></div>
        <span class="badge ${alert.status === 'SENT' ? 'warning' : 'success'}">${alert.status}</span></div>
      `).join('');
    }
  } catch (error) {
    console.error(error);
  }
}

async function registerVehicle(event) {
  event.preventDefault();
  const plate = document.getElementById('attendant-plate').value.trim().toUpperCase();
  const ownerName = document.getElementById('attendant-owner').value.trim();
  const ownerPhone = document.getElementById('attendant-phone').value.trim();
  try {
    await apiFetch('/api/vehicles/register/', {
      method: 'POST',
      body: JSON.stringify({ plate_number: plate, owner_name: ownerName, owner_phone: ownerPhone }),
    });
    updateSessionBadge();
    alert(`${plate} registered successfully.`);
    loadAttendantData();
  } catch (error) {
    alert(error.message);
  }
}

document.getElementById('refreshAttendantData')?.addEventListener('click', loadAttendantData);
document.getElementById('attendant-vehicle-form')?.addEventListener('submit', registerVehicle);
document.getElementById('focusVehicleForm')?.addEventListener('click', () => document.getElementById('attendant-plate')?.focus());
loadAttendantData();
