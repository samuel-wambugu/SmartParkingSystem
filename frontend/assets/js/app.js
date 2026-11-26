const API_BASE = localStorage.getItem('nearpark_api_base') || 'http://127.0.0.1:8000';
const API_KEY = localStorage.getItem('nearpark_api_key') || 'dev_insecure_key';
const state = {
  locations: [],
  selectedLocation: null,
  session: JSON.parse(localStorage.getItem('nearpark_session') || 'null'),
  search: 'Nyeri',
  sort: 'nearest',
};

const elements = {
  searchForm: document.querySelector('#search-form'),
  searchInput: document.querySelector('#search-input'),
  useLocation: document.querySelector('#use-location'),
  results: document.querySelector('#location-results'),
  resultCount: document.querySelector('#result-count'),
  sort: document.querySelector('#sort-select'),
  sessionPanel: document.querySelector('#session-panel'),
  sessionEmpty: document.querySelector('#session-empty'),
  sessionActive: document.querySelector('#session-active'),
  sessionMeta: document.querySelector('#session-meta'),
  sessionTimer: document.querySelector('#session-timer'),
  sessionAmount: document.querySelector('#session-amount'),
  sessionPlate: document.querySelector('#session-plate'),
  refreshSession: document.querySelector('#refresh-session'),
  endSession: document.querySelector('#end-session'),
  toast: document.querySelector('#toast'),
  modal: document.querySelector('#start-modal'),
  modalLocation: document.querySelector('#modal-location'),
  modalPlate: document.querySelector('#modal-plate'),
  cancelModal: document.querySelector('#cancel-modal'),
  confirmStart: document.querySelector('#confirm-start'),
  paymentModal: document.querySelector('#payment-modal'),
  paymentPhone: document.querySelector('#payment-phone'),
  paymentProvider: document.querySelector('#payment-provider'),
  cancelPayment: document.querySelector('#cancel-payment'),
  confirmPayment: document.querySelector('#confirm-payment'),
};

function showToast(message, type = 'info') {
  elements.toast.textContent = message;
  elements.toast.dataset.type = type;
  elements.toast.classList.add('is-visible');
  window.clearTimeout(showToast.timer);
  showToast.timer = window.setTimeout(() => elements.toast.classList.remove('is-visible'), 4200);
}

async function api(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers: {
      Accept: 'application/json',
      ...(options.body ? { 'Content-Type': 'application/json' } : {}),
      ...(options.auth ? { 'X-API-KEY': API_KEY } : {}),
      ...(options.headers || {}),
    },
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || `Request failed (${response.status})`);
  return data;
}

function formatMoney(value) {
  return `KSh ${Number(value || 0).toLocaleString('en-KE', { minimumFractionDigits: 0, maximumFractionDigits: 2 })}`;
}

function formatDistance(value) {
  return value == null ? 'Location ready' : `${value} km away`;
}

function renderLocations() {
  const locations = [...state.locations].sort((a, b) => {
    if (state.sort === 'price') return Number(a.hourly_rate) - Number(b.hourly_rate);
    if (state.sort === 'availability') return b.available_slots - a.available_slots;
    return (a.distance_km ?? 999) - (b.distance_km ?? 999);
  });
  elements.resultCount.textContent = `${locations.length} parking options`;
  if (!locations.length) {
    elements.results.innerHTML = '<div class="empty-state"><strong>No parking found</strong><span>Try a nearby town or widen your search.</span></div>';
    return;
  }
  elements.results.innerHTML = locations.map((location, index) => `
    <article class="parking-card" style="--delay: ${index * 70}ms">
      <div class="parking-card-top">
        <span class="owner-tag ${location.owner_type.toLowerCase()}">${location.owner_type === 'COUNTY' ? 'County parking' : 'Private parking'}</span>
        <span class="distance">${formatDistance(location.distance_km)}</span>
      </div>
      <div class="parking-card-main">
        <div>
          <h3>${escapeHtml(location.name)}</h3>
          <p class="address">${escapeHtml(location.address)} · ${escapeHtml(location.town)}</p>
        </div>
        <div class="rate"><strong>${formatMoney(location.hourly_rate)}</strong><span>per hour</span></div>
      </div>
      <div class="parking-card-bottom">
        <span class="availability ${location.available_slots ? '' : 'full'}"><i></i>${location.available_slots ? `${location.available_slots} spaces open` : 'Currently full'}</span>
        <div class="card-actions">
          <a class="map-link" href="${location.directions_url || `https://www.google.com/maps/search/?api=1&query=${location.latitude},${location.longitude}`}" target="_blank" rel="noreferrer">Directions <span>↗</span></a>
          <button class="primary-button small" data-start="${location.id}" ${location.available_slots ? '' : 'disabled'}>Park here</button>
        </div>
      </div>
    </article>
  `).join('');
  elements.results.querySelectorAll('[data-start]').forEach(button => {
    button.addEventListener('click', () => openStartModal(Number(button.dataset.start)));
  });
}

async function searchLocations(latitude, longitude) {
  const params = new URLSearchParams({ town: state.search });
  if (latitude != null && longitude != null) {
    params.set('latitude', latitude);
    params.set('longitude', longitude);
    params.set('radius_km', '15');
  }
  elements.results.innerHTML = '<div class="loading-state"><span class="spinner"></span>Scanning nearby parking...</div>';
  try {
    const data = await api(`/api/parking/locations/?${params}`);
    state.locations = data.locations || [];
    renderLocations();
  } catch (error) {
    elements.results.innerHTML = `<div class="empty-state error"><strong>Could not load parking</strong><span>${escapeHtml(error.message)}</span></div>`;
  }
}

function openStartModal(locationId) {
  state.selectedLocation = state.locations.find(location => location.id === locationId);
  if (!state.selectedLocation) return;
  elements.modalLocation.textContent = `${state.selectedLocation.name} · ${formatMoney(state.selectedLocation.hourly_rate)}/hour`;
  elements.modalPlate.value = '';
  elements.modal.classList.add('is-open');
  elements.modalPlate.focus();
}

function closeStartModal() {
  elements.modal.classList.remove('is-open');
}

async function startParking() {
  const plate = elements.modalPlate.value.trim().toUpperCase();
  if (!plate || !state.selectedLocation) return showToast('Enter your number plate first.', 'error');
  const slot = state.selectedLocation.slots?.find(item => item.status === 'AVAILABLE') || null;
  try {
    const data = await api('/api/parking/start/', {
      method: 'POST',
      auth: true,
      body: JSON.stringify({ plate_number: plate, ...(slot ? { slot_id: slot.slot_id } : {}) }),
    });
    state.session = { ...data, plate_number: plate, location_name: state.selectedLocation.name };
    localStorage.setItem('nearpark_session', JSON.stringify(state.session));
    closeStartModal();
    renderSession();
    showToast('Parking session started. Drive safely.', 'success');
    searchLocations();
  } catch (error) {
    showToast(error.message, 'error');
  }
}

function renderSession(data = null) {
  if (data) state.session = { ...state.session, ...data };
  if (!state.session) {
    elements.sessionEmpty.hidden = false;
    elements.sessionActive.hidden = true;
    return;
  }
  elements.sessionEmpty.hidden = true;
  elements.sessionActive.hidden = false;
  elements.sessionPlate.textContent = state.session.plate_number || 'Vehicle';
  elements.sessionMeta.textContent = `${state.session.location_name || 'Parking location'} · Slot ${state.session.slot_id}`;
  updateSessionNumbers();
}

async function refreshSession() {
  if (!state.session) return;
  try {
    const data = await api(`/api/parking/sessions/${state.session.session_id}/?access_token=${encodeURIComponent(state.session.access_token)}`);
    renderSession(data);
  } catch (error) {
    showToast(error.message, 'error');
  }
}

function updateSessionNumbers() {
  if (!state.session || !state.session.entry_time) return;
  const started = new Date(state.session.entry_time).getTime();
  const minutes = Math.max(0, Math.floor((Date.now() - started) / 60000));
  const hours = Math.floor(minutes / 60);
  elements.sessionTimer.textContent = `${hours}h ${String(minutes % 60).padStart(2, '0')}m`;
  elements.sessionAmount.textContent = formatMoney(state.session.amount_due_estimate || 0);
}

function openPaymentModal() {
  elements.paymentModal.classList.add('is-open');
  elements.paymentPhone.focus();
}

async function endParking() {
  if (!state.session) return;
  const phone = elements.paymentPhone.value.trim();
  if (!phone) return showToast('Enter a phone number for payment.', 'error');
  try {
    const data = await api('/api/parking/end/', {
      method: 'POST',
      auth: true,
      body: JSON.stringify({ session_id: state.session.session_id, plate_number: state.session.plate_number, phone_number: phone, provider: elements.paymentProvider.value }),
    });
    elements.paymentModal.classList.remove('is-open');
    if (data.payment_transaction_id) {
      showToast('Payment request sent. Waiting for confirmation...', 'info');
      await waitForClearance(data.payment_transaction_id);
    } else {
      clearSession('Parking session closed.');
    }
  } catch (error) {
    showToast(error.message, 'error');
  }
}

async function waitForClearance(transactionId) {
  for (let attempt = 0; attempt < 20; attempt += 1) {
    const status = await api(`/api/payments/public/${transactionId}/?access_token=${encodeURIComponent(state.session.access_token)}`);
    if (status.exit_cleared && status.status === 'SUCCESS') {
      clearSession('Payment complete. Your vehicle is cleared for exit.');
      return;
    }
    if (['FAILED', 'CANCELED'].includes(status.status)) {
      showToast('Payment was not completed. Your vehicle remains in the parking session.', 'error');
      return;
    }
    await new Promise(resolve => window.setTimeout(resolve, 3000));
  }
  showToast('Payment is still processing. Refresh this page to check clearance.', 'info');
}

function clearSession(message) {
  localStorage.removeItem('nearpark_session');
  state.session = null;
  renderSession();
  showToast(message, 'success');
  searchLocations();
}

function escapeHtml(value) {
  return String(value || '').replace(/[&<>'"]/g, character => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#039;', '"': '&quot;' }[character]));
}

elements.searchForm.addEventListener('submit', event => {
  event.preventDefault();
  state.search = elements.searchInput.value.trim() || 'Nyeri';
  searchLocations();
});
elements.sort.addEventListener('change', event => { state.sort = event.target.value; renderLocations(); });
elements.useLocation.addEventListener('click', () => {
  if (!navigator.geolocation) return showToast('Location is not available in this browser.', 'error');
  navigator.geolocation.getCurrentPosition(
    position => searchLocations(position.coords.latitude, position.coords.longitude),
    () => showToast('Allow location access to find parking near you.', 'error'),
  );
});
elements.cancelModal.addEventListener('click', closeStartModal);
elements.confirmStart.addEventListener('click', startParking);
elements.refreshSession.addEventListener('click', refreshSession);
elements.endSession.addEventListener('click', openPaymentModal);
elements.cancelPayment.addEventListener('click', () => elements.paymentModal.classList.remove('is-open'));
elements.confirmPayment.addEventListener('click', endParking);

document.querySelectorAll('[data-close]').forEach(button => button.addEventListener('click', () => document.querySelector(`#${button.dataset.close}`).classList.remove('is-open')));

renderSession();
searchLocations();
window.setInterval(() => { updateSessionNumbers(); if (state.session) refreshSession(); }, 30000);
