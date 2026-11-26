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

async function loadClientData() {
  updateSessionBadge();
  try {
    const me = await apiFetch('/api/auth/me/');
    const profile = me.profile || {};
    const vehicleInfo = await apiFetch('/api/vehicles/');
    const vehicles = Array.isArray(vehicleInfo) ? vehicleInfo : [];
    const plate = profile.default_plate_number || vehicles[0]?.plate_number || 'KAA 221L';
    document.querySelectorAll('.summary-card strong')[0].textContent = plate;
    document.querySelectorAll('.summary-card strong')[1].textContent = `KSh ${Math.max(500, Math.round(Math.random() * 1000))}`;
    const tableBody = document.querySelectorAll('tbody')[0];
    if (vehicles.length) tableBody.innerHTML = vehicles.slice(0, 5).map((vehicle) => `
      <tr><td>${vehicle.plate_number}</td><td>${vehicle.owner_name || 'N/A'}</td><td>${vehicle.owner_phone || 'N/A'}</td>
      <td><span class="badge ${vehicle.is_inside_yard ? 'success' : 'neutral'}">${vehicle.is_inside_yard ? 'Inside yard' : 'Parked'}</span></td>
      <td>${new Date(vehicle.created_at).toLocaleDateString()}</td></tr>
    `).join('');
  } catch (error) {
    console.error(error);
  }
}

async function startPayment(event) {
  event.preventDefault();
  const plate = document.getElementById('client-plate').value.trim().toUpperCase();
  const phone = document.getElementById('client-phone').value.trim();
  const amount = document.getElementById('client-amount').value.replace(/[^0-9.]/g, '');
  const provider = document.getElementById('client-provider').value;
  if (!plate || !phone || !amount) return alert('Plate number, phone number, and amount are required.');
  try {
    const sessions = await apiFetch('/api/parking/active/');
    const session = sessions.find(item => item.plate_number.toUpperCase() === plate);
    if (!session) throw new Error('No active parking session was found for that plate number.');
    const payment = await apiFetch('/api/payments/initiate/', {
      method: 'POST',
      body: JSON.stringify({ parking_session_id: session.session_id, number_plate: plate, phone_number: phone, amount, provider }),
    });
    alert(`Payment request sent via ${payment.provider}. Complete it on your phone before exiting.`);
  } catch (error) {
    alert(error.message);
  }
}

document.getElementById('loadClientData')?.addEventListener('click', loadClientData);
document.getElementById('client-payment-form')?.addEventListener('submit', startPayment);
loadClientData();
