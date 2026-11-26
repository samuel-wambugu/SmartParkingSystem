import api, { ApiError } from '../api.js';
import { guardRoute } from '../auth.js';

const state = {
  summary: null,
  zones: [],
  transactions: [],
  charts: {},
  map: null,
  dateFrom: null,
  dateTo: null,
};

const elements = {
  dateFilter: document.querySelector('#date-filter'),
  dateFrom: document.querySelector('#date-from'),
  dateTo: document.querySelector('#date-to'),
  dateRangeLabel: document.querySelector('#date-range-label'),
  pageError: document.querySelector('#page-error'),
  revenue: document.querySelector('#stat-revenue'),
  transactions: document.querySelector('#stat-transactions'),
  sessions: document.querySelector('#stat-sessions'),
  occupancy: document.querySelector('#stat-occupancy'),
  adminName: document.querySelector('#admin-name'),
  revenueChartWrap: document.querySelector('#revenue-chart-wrap'),
  paymentChartWrap: document.querySelector('#payment-chart-wrap'),
  transactionsBody: document.querySelector('#transactions-body'),
  exportCsv: document.querySelector('#export-csv'),
};

function setDefaultDates() {
  const today = new Date();
  const start = new Date(today);
  start.setDate(today.getDate() - 29);
  elements.dateFrom.value = toDateInput(start);
  elements.dateTo.value = toDateInput(today);
  state.dateFrom = elements.dateFrom.value;
  state.dateTo = elements.dateTo.value;
}

function toDateInput(date) {
  return date.toISOString().slice(0, 10);
}

function getQuery() {
  const params = new URLSearchParams();
  if (state.dateFrom) params.set('start_date', state.dateFrom);
  if (state.dateTo) params.set('end_date', state.dateTo);
  return params.toString();
}

function formatKes(value) {
  return `KES ${Number(value || 0).toLocaleString('en-KE', { maximumFractionDigits: 2 })}`;
}

function formatDate(value) {
  if (!value) return '-';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? String(value) : new Intl.DateTimeFormat('en-KE', { dateStyle: 'medium', timeStyle: 'short' }).format(date);
}

function unwrap(data, key) {
  return data?.[key] ?? data?.data?.[key] ?? data?.results ?? data;
}

function normalizeSummary(data) {
  const source = data?.summary || data?.data?.summary || data;
  const paymentMethods = source?.payment_methods || source?.payments_by_method || source?.methods || {};
  const revenueSeries = source?.revenue_over_time || source?.revenue_series || source?.daily_revenue || [];
  const transactions = source?.recent_transactions || source?.transactions || [];
  return {
    source,
    revenue: source?.total_revenue ?? source?.revenue ?? source?.collected_revenue ?? 0,
    transactionsCount: source?.transaction_count ?? source?.transactions_count ?? source?.total_transactions ?? transactions.length,
    activeSessions: source?.active_sessions ?? source?.active_parking_sessions ?? source?.current_sessions ?? 0,
    occupancy: source?.occupancy ?? source?.occupancy_rate ?? source?.average_occupancy ?? 0,
    paymentMethods,
    revenueSeries,
    transactions: Array.isArray(transactions) ? transactions : [],
  };
}

function getZoneOccupancy(zone) {
  return Number(zone?.occupancy ?? zone?.occupancy_rate ?? zone?.occupancy_percentage ?? zone?.occupied_percent ?? 0);
}

function occupancyColor(value) {
  if (value >= 80) return '#d92d20';
  if (value >= 50) return '#e3a008';
  return '#159570';
}

function normalizeSeries(series) {
  if (Array.isArray(series)) {
    return series.map(item => ({
      label: item?.date || item?.label || item?.day || '-',
      value: Number(item?.revenue ?? item?.amount ?? item?.total ?? item?.value ?? 0),
    }));
  }
  return Object.entries(series || {}).map(([label, value]) => ({ label, value: Number(value || 0) }));
}

function normalizeMethods(methods) {
  if (Array.isArray(methods)) return methods.map(item => ({ label: item?.method || item?.name || item?.provider || 'Other', value: Number(item?.count ?? item?.total ?? item?.value ?? 0) }));
  return Object.entries(methods || {}).map(([label, value]) => ({ label, value: Number(value || 0) }));
}

function showError(message) {
  elements.pageError.textContent = message;
  elements.pageError.hidden = false;
}

function renderStats(summary) {
  elements.revenue.textContent = formatKes(summary.revenue);
  elements.transactions.textContent = Number(summary.transactionsCount || 0).toLocaleString('en-KE');
  elements.sessions.textContent = Number(summary.activeSessions || 0).toLocaleString('en-KE');
  elements.occupancy.textContent = `${Number(summary.occupancy || 0).toFixed(0)}%`;
  document.querySelectorAll('.stat-card').forEach(card => card.classList.add('is-loaded'));
}

function createRevenueChart(summary) {
  const series = normalizeSeries(summary.revenueSeries);
  if (state.charts.revenue) state.charts.revenue.destroy();
  state.charts.revenue = new Chart(document.querySelector('#revenue-chart'), {
    type: 'line',
    data: {
      labels: series.map(item => item.label),
      datasets: [{
        data: series.map(item => item.value),
        borderColor: '#2e5aac',
        backgroundColor: 'rgba(46, 90, 172, 0.1)',
        borderWidth: 2,
        fill: true,
        tension: 0.35,
        pointRadius: 2,
        pointHoverRadius: 5,
      }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false }, tooltip: { callbacks: { label: context => formatKes(context.parsed.y) } } },
      scales: {
        x: { grid: { display: false }, ticks: { color: '#667085', maxTicksLimit: 6 } },
        y: { beginAtZero: true, grid: { color: '#eef0f3' }, ticks: { color: '#667085', callback: value => `KES ${Number(value).toLocaleString('en-KE')}` } },
      },
    },
  });
  elements.revenueChartWrap.classList.add('is-loaded');
}

function createPaymentChart(summary) {
  const methods = normalizeMethods(summary.paymentMethods);
  if (state.charts.payment) state.charts.payment.destroy();
  state.charts.payment = new Chart(document.querySelector('#payment-chart'), {
    type: 'doughnut',
    data: {
      labels: methods.map(item => item.label),
      datasets: [{ data: methods.map(item => item.value), backgroundColor: ['#2e5aac', '#159570', '#e3a008', '#98a2b3'], borderWidth: 0, hoverOffset: 5 }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      cutout: '68%',
      plugins: { legend: { position: 'bottom', labels: { color: '#667085', usePointStyle: true, padding: 16 } } },
    },
  });
  elements.paymentChartWrap.classList.add('is-loaded');
}

function renderTransactions(transactions) {
  state.transactions = transactions;
  if (!transactions.length) {
    elements.transactionsBody.innerHTML = '<tr><td colspan="6" class="empty-state">No transactions found for this date range.</td></tr>';
    return;
  }
  elements.transactionsBody.innerHTML = transactions.map(transaction => {
    const status = String(transaction?.status || 'unknown').toLowerCase();
    const statusClass = status.includes('success') || status === 'paid' || status === 'completed' ? 'success' : status.includes('fail') || status === 'cancel' ? 'failed' : 'pending';
    return `<tr>
      <td>${escapeHtml(transaction?.reference || transaction?.transaction_id || transaction?.id || '-')}</td>
      <td>${escapeHtml(transaction?.plate || transaction?.plate_number || '-')}</td>
      <td>${escapeHtml(transaction?.method || transaction?.provider || transaction?.payment_method || '-')}</td>
      <td>${formatKes(transaction?.amount || transaction?.total)}</td>
      <td>${escapeHtml(formatDate(transaction?.created_at || transaction?.date || transaction?.timestamp))}</td>
      <td><span class="status-badge status-badge--${statusClass}">${escapeHtml(status)}</span></td>
    </tr>`;
  }).join('');
}

function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>'"]/g, character => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#039;', '"': '&quot;' }[character]));
}

function renderMap(zones) {
  if (!state.map) {
    state.map = L.map('occupancy-map', { zoomControl: false }).setView([-0.4167, 36.95], 13);
    L.control.zoom({ position: 'bottomright' }).addTo(state.map);
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 19, attribution: '&copy; OpenStreetMap contributors' }).addTo(state.map);
  }
  state.map.eachLayer(layer => { if (layer instanceof L.GeoJSON || layer instanceof L.CircleMarker) state.map.removeLayer(layer); });
  const bounds = [];
  zones.forEach(zone => {
    const occupancy = getZoneOccupancy(zone);
    const color = occupancyColor(occupancy);
    const geometry = zone?.geometry || zone?.boundary;
    if (geometry) {
      const layer = L.geoJSON(geometry, { style: { color, fillColor: color, fillOpacity: 0.35, weight: 2 } }).addTo(state.map);
      layer.bindPopup(`<strong>${escapeHtml(zone?.name || zone?.zone_name || 'Zone')}</strong><br>${occupancy.toFixed(0)}% occupied`);
      bounds.push(layer.getBounds());
      return;
    }
    const latitude = Number(zone?.latitude ?? zone?.lat ?? zone?.center?.lat);
    const longitude = Number(zone?.longitude ?? zone?.lng ?? zone?.center?.lng);
    if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) return;
    const marker = L.circleMarker([latitude, longitude], { radius: 12, color, fillColor: color, fillOpacity: 0.72, weight: 2 }).addTo(state.map);
    marker.bindPopup(`<strong>${escapeHtml(zone?.name || zone?.zone_name || 'Zone')}</strong><br>${occupancy.toFixed(0)}% occupied`);
    bounds.push(marker.getLatLng());
  });
  if (bounds.length) state.map.fitBounds(bounds, { padding: [24, 24], maxZoom: 15 });
  window.setTimeout(() => state.map.invalidateSize(), 100);
}

function exportCsv() {
  if (!state.transactions.length) return showError('There are no transactions to export for this date range.');
  const headers = ['Reference', 'Vehicle', 'Method', 'Amount', 'Date', 'Status'];
  const rows = state.transactions.map(transaction => [
    transaction?.reference || transaction?.transaction_id || transaction?.id || '',
    transaction?.plate || transaction?.plate_number || '',
    transaction?.method || transaction?.provider || transaction?.payment_method || '',
    transaction?.amount || transaction?.total || '',
    transaction?.created_at || transaction?.date || transaction?.timestamp || '',
    transaction?.status || '',
  ]);
  const csv = [headers, ...rows].map(row => row.map(value => `"${String(value).replace(/"/g, '""')}"`).join(',')).join('\n');
  const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8;' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = `smart-parking-transactions-${state.dateFrom}-to-${state.dateTo}.csv`;
  link.click();
  URL.revokeObjectURL(url);
}

async function loadDashboard() {
  elements.pageError.hidden = true;
  const query = getQuery();
  try {
    const [summaryData, zonesData] = await Promise.all([
      api.get(`/api/v1/reports/summary/${query ? `?${query}` : ''}`),
      api.get(`/api/v1/zones/${query ? `?${query}` : ''}`),
    ]);
    state.summary = normalizeSummary(summaryData);
    state.zones = unwrap(zonesData, 'zones') || [];
    renderStats(state.summary);
    createRevenueChart(state.summary);
    createPaymentChart(state.summary);
    renderTransactions(state.summary.transactions);
    renderMap(Array.isArray(state.zones) ? state.zones : []);
    elements.dateRangeLabel.textContent = `${state.dateFrom} to ${state.dateTo}`;
  } catch (error) {
    if (error instanceof ApiError && error.status === 403) {
      clearTokens();
      window.location.replace('login.html');
      return;
    }
    showError(error instanceof TypeError ? 'The dashboard could not reach the parking service. Check your connection and try again.' : error.message || 'Dashboard data could not be loaded.');
    document.querySelectorAll('.stat-card').forEach(card => card.classList.add('is-loaded'));
    elements.revenue.textContent = '-';
    elements.transactions.textContent = '-';
    elements.sessions.textContent = '-';
    elements.occupancy.textContent = '-';
  }
}

elements.dateFilter.addEventListener('submit', event => {
  event.preventDefault();
  if (!elements.dateFrom.value || !elements.dateTo.value || elements.dateFrom.value > elements.dateTo.value) {
    showError('Choose a valid date range. The start date must be before the end date.');
    return;
  }
  state.dateFrom = elements.dateFrom.value;
  state.dateTo = elements.dateTo.value;
  loadDashboard();
});

elements.exportCsv.addEventListener('click', exportCsv);

guardRoute({ allowedRoles: ['ADMIN'], loginPath: 'login.html' }).then(claims => {
  if (!claims) return;
  elements.adminName.textContent = claims.name || claims.username || claims.email || 'Administrator';
  setDefaultDates();
  loadDashboard();
});
