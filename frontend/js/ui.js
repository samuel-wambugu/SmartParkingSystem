const ESCAPES = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#039;' };

export function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, character => ESCAPES[character]);
}

export function kes(value) {
  const amount = Number(value ?? 0);
  if (!Number.isFinite(amount)) return 'KES —';
  return `KES ${amount.toLocaleString('en-KE', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function number(value) {
  return Number(value ?? 0).toLocaleString('en-KE');
}

export function dateTime(value) {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '—';
  return new Intl.DateTimeFormat('en-KE', { dateStyle: 'medium', timeStyle: 'short' }).format(date);
}

export function clockTime(value) {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '—';
  return new Intl.DateTimeFormat('en-KE', { hour: '2-digit', minute: '2-digit' }).format(date);
}

export function dateOnly(value) {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '—';
  return new Intl.DateTimeFormat('en-KE', { dateStyle: 'medium' }).format(date);
}

export function minutesLabel(minutes) {
  const total = Math.max(0, Number(minutes || 0));
  const hours = Math.floor(total / 60);
  const mins = Math.floor(total % 60);
  if (!hours) return `${mins}m`;
  return `${hours}h ${String(mins).padStart(2, '0')}m`;
}

export function elapsedClock(startIso) {
  const start = new Date(startIso).getTime();
  if (!Number.isFinite(start)) return '0h 00m 00s';
  const seconds = Math.max(0, Math.floor((Date.now() - start) / 1000));
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  return `${hours}h ${String(minutes).padStart(2, '0')}m ${String(seconds % 60).padStart(2, '0')}s`;
}

const STATUS_MAP = {
  ACTIVE: ['info', 'Active'],
  PENDING_PAYMENT: ['warning', 'Payment due'],
  PAID: ['success', 'Paid'],
  COMPLETED: ['success', 'Completed'],
  ENFORCEMENT_ALERTED: ['danger', 'Enforcement'],
  PROCESSING: ['info', 'Processing'],
  PENDING: ['warning', 'Pending'],
  SUCCESS: ['success', 'Successful'],
  FAILED: ['danger', 'Failed'],
  CANCELED: ['danger', 'Cancelled'],
  OPEN: ['warning', 'Open'],
  ESCALATED: ['danger', 'Escalated'],
  WAIVED: ['', 'Waived'],
  SENT: ['info', 'Sent'],
  ACKNOWLEDGED: ['success', 'Acknowledged'],
  CLOSED: ['', 'Closed'],
  MAINTENANCE: ['warning', 'Maintenance'],
};

export function statusBadge(status) {
  const key = String(status || '').toUpperCase();
  const [variant, label] = STATUS_MAP[key] || ['', key ? key.replace(/_/g, ' ').toLowerCase() : 'Unknown'];
  return `<span class="badge ${variant}">${esc(label)}</span>`;
}

export function initials(name) {
  const parts = String(name || '?').trim().split(/\s+/).slice(0, 2);
  return parts.map(part => part[0] || '').join('').toUpperCase() || '?';
}

export function skeletonRows(columns, rows = 4) {
  return Array.from({ length: rows }, () => `<tr>${Array.from({ length: columns }, () => '<td><div class="skeleton line" style="width:70%"></div></td>').join('')}</tr>`).join('');
}

export function emptyState(title, body = '', icon = '▤') {
  return `<div class="empty"><div class="empty-icon" aria-hidden="true">${icon}</div>
    <div class="empty-title">${esc(title)}</div>
    ${body ? `<div class="small">${esc(body)}</div>` : ''}</div>`;
}

export function errorState(message, { retry = true } = {}) {
  return `<div class="alert error" role="alert">
    <span class="grow">${esc(message)}</span>
    ${retry ? '<button class="btn small secondary" type="button" data-retry>Retry</button>' : ''}
  </div>`;
}

export function debounce(fn, delay = 250) {
  let handle;
  return (...args) => {
    window.clearTimeout(handle);
    handle = window.setTimeout(() => fn(...args), delay);
  };
}

export function formValues(form) {
  return Object.fromEntries(new FormData(form).entries());
}

export function friendlyError(error) {
  if (!error) return 'Something went wrong. Please try again.';
  if (error.name === 'TypeError' || error.status === 0) {
    return 'The parking service could not be reached. Check your connection and try again.';
  }
  if (error.status === 401) return 'Your session has expired. Please sign in again.';
  if (error.status === 403) return 'You do not have permission to do that.';
  if (error.status === 404) return 'That record could not be found.';
  if (error.status === 429) return 'Too many requests. Please wait a moment and try again.';
  return error.message || 'Something went wrong. Please try again.';
}
