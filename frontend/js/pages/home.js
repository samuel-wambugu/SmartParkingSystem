import endpoints from '../endpoints.js';
import { esc, errorState, kes, number } from '../ui.js';

const state = { facilities: [], map: null, markers: [] };

const elements = {
  grid: document.querySelector('#facility-grid'),
  feedback: document.querySelector('#facility-feedback'),
  search: document.querySelector('#facility-search'),
  category: document.querySelector('#category-filter'),
  availableOnly: document.querySelector('#available-only'),
  liveList: document.querySelector('#live-list'),
  liveBadge: document.querySelector('#live-badge'),
  map: document.querySelector('#facility-map'),
};

function renderStats(facilities) {
  const available = facilities.reduce((total, item) => total + Number(item.available || 0), 0);
  const capacity = facilities.reduce((total, item) => total + Number(item.capacity || 0), 0);
  document.querySelector('#stat-facilities').textContent = number(facilities.length);
  document.querySelector('#stat-available').textContent = number(available);
  document.querySelector('#stat-capacity').textContent = number(capacity);
}

function renderLive(facilities) {
  const open = facilities.filter(item => item.is_open).slice(0, 4);
  const badge = elements.liveBadge;
  badge.textContent = 'Live';
  badge.className = 'badge success';
  if (!open.length) {
    elements.liveList.innerHTML = '<div class="empty" style="padding:24px 8px"><div class="empty-title">No facilities are open</div><div class="small">Registered facilities appear here when they open.</div></div>';
    return;
  }
  elements.liveList.innerHTML = open.map(item => {
    const ratio = item.capacity ? Math.min(100, Math.round((item.occupied / item.capacity) * 100)) : 0;
    return `<div style="display:flex;flex-direction:column;gap:6px">
      <div class="row-between">
        <div>
          <div class="strong small">${esc(item.name)}</div>
          <div class="tiny muted">${esc(item.town)} · ${esc(item.category_label)}</div>
        </div>
        <div class="right">
          <div class="strong small">${number(item.available)} / ${number(item.capacity)}</div>
          <div class="tiny muted">spaces free</div>
        </div>
      </div>
      <div class="capacity-bar ${ratio >= 90 ? 'full' : ratio >= 70 ? 'warn' : ''}"><span style="width:${ratio}%"></span></div>
    </div>`;
  }).join('');
}

function facilityCard(item) {
  const ratio = item.capacity ? Math.min(100, Math.round((item.occupied / item.capacity) * 100)) : 0;
  const rate = item.hourly_rate ? `${kes(item.hourly_rate)} / hour` : 'Rate not published';
  const status = item.is_open
    ? `<span class="badge success">Open</span>`
    : `<span class="badge">${esc(item.status === 'MAINTENANCE' ? 'Maintenance' : 'Closed')}</span>`;
  return `<article class="facility-card">
    <div class="facility-top">
      <div>
        <h3>${esc(item.name)}</h3>
        <div class="meta meta-row">${esc(item.address)}, ${esc(item.town)}</div>
      </div>
      ${status}
    </div>
    <div class="row wrap gap-2">
      <span class="badge ${item.category === 'COUNTY' ? 'green' : 'info'}">${esc(item.category_label)}</span>
      <span class="badge">${number(item.available)} of ${number(item.capacity)} free</span>
    </div>
    <div class="capacity-bar ${ratio >= 90 ? 'full' : ratio >= 70 ? 'warn' : ''}"><span style="width:${ratio}%"></span></div>
    <div class="facility-foot">
      <div>
        <div class="strong small">${esc(rate)}</div>
        <div class="tiny muted">${item.opens_at ? `Open ${esc(item.opens_at)}–${esc(item.closes_at || '')}` : 'Operating hours not restricted'}</div>
      </div>
      <a class="btn small" href="login.html">Park here</a>
    </div>
  </article>`;
}

function renderFacilities() {
  const term = elements.search.value.trim().toLowerCase();
  const category = elements.category.value;
  const availableOnly = elements.availableOnly.checked;
  const filtered = state.facilities.filter(item => {
    const haystack = `${item.name} ${item.town} ${item.address}`.toLowerCase();
    if (term && !haystack.includes(term)) return false;
    if (category && item.category !== category) return false;
    if (availableOnly && (!item.is_open || item.available <= 0)) return false;
    return true;
  });

  elements.feedback.innerHTML = '';
  if (!filtered.length) {
    elements.grid.innerHTML = `<div class="card" style="grid-column:1/-1">${state.facilities.length
      ? `<div class="empty"><div class="empty-title">No facilities match those filters</div><div class="small">Try a different search or clear the filters.</div></div>`
      : `<div class="empty"><div class="empty-title">No parking facilities have been registered yet</div><div class="small">County administrators can register facilities from the administration dashboard.</div></div>`}</div>`;
    return;
  }
  elements.grid.innerHTML = filtered.map(facilityCard).join('');
}

function renderMap() {
  if (!window.L || !elements.map) return;
  if (!state.map) {
    state.map = L.map(elements.map, { scrollWheelZoom: false }).setView([-0.4215, 36.9515], 13);
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution: '&copy; OpenStreetMap contributors',
    }).addTo(state.map);
  }
  state.markers.forEach(marker => marker.remove());
  state.markers = [];
  const points = [];
  state.facilities.forEach(item => {
    const lat = Number(item.latitude);
    const lng = Number(item.longitude);
    if (!Number.isFinite(lat) || !Number.isFinite(lng)) return;
    const color = item.available > 0 ? '#0f766e' : '#b42318';
    const marker = L.circleMarker([lat, lng], {
      radius: 10, color, weight: 2, fillColor: color, fillOpacity: 0.35,
    }).addTo(state.map);
    marker.bindPopup(`<strong>${esc(item.name)}</strong><br>${esc(item.category_label)} · ${number(item.available)} of ${number(item.capacity)} free`);
    state.markers.push(marker);
    points.push([lat, lng]);
  });
  if (points.length) state.map.fitBounds(points, { padding: [30, 30], maxZoom: 14 });
  window.setTimeout(() => state.map.invalidateSize(), 150);
}

async function load() {
  elements.grid.innerHTML = '<div class="skeleton block" style="height:180px"></div><div class="skeleton block" style="height:180px"></div><div class="skeleton block" style="height:180px"></div>';
  try {
    const data = await endpoints.facilities();
    state.facilities = data.facilities || [];
    renderStats(state.facilities);
    renderLive(state.facilities);
    renderFacilities();
    renderMap();
  } catch (error) {
    elements.liveBadge.textContent = 'Unavailable';
    elements.liveBadge.className = 'badge danger';
    elements.liveList.innerHTML = '<div class="small muted">Live availability is temporarily unavailable.</div>';
    elements.grid.innerHTML = '';
    elements.feedback.innerHTML = errorState('Parking facilities could not be loaded. The service may be offline.');
    elements.feedback.querySelector('[data-retry]')?.addEventListener('click', load);
  }
}

elements.search.addEventListener('input', renderFacilities);
elements.category.addEventListener('change', renderFacilities);
elements.availableOnly.addEventListener('change', renderFacilities);

load();
