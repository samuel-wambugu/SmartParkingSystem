import api from './api.js';

function query(params = {}) {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') search.set(key, value);
  });
  const text = search.toString();
  return text ? `?${text}` : '';
}

/**
 * Single source of truth for API paths. Pages never build URLs themselves.
 */
export const endpoints = {
  // public + auth
  login: body => api.post('/api/v1/auth/token/', body, { auth: false }),
  register: body => api.post('/api/v1/auth/register/', body, { auth: false }),
  refresh: refresh => api.post('/api/v1/auth/token/refresh/', { refresh }, { auth: false }),
  me: () => api.get('/api/auth/me/'),
  facilities: (params = {}) => api.get(`/api/v1/facilities/${query(params)}`, { auth: false }),
  facility: id => api.get(`/api/v1/facilities/${id}/`, { auth: false }),
  facilityAvailability: id => api.get(`/api/v1/facilities/${id}/availability/`, { auth: false }),
  manageFacilities: () => api.get('/api/v1/facilities/manage/'),
  createFacility: body => api.post('/api/v1/facilities/create/', body),
  updateFacility: (id, body) => api.patch(`/api/v1/facilities/${id}/update/`, body),
  assignAttendant: (id, username) => api.post(`/api/v1/facilities/${id}/attendants/`, { username }),
  unassignAttendant: (id, username) => api.request(`/api/v1/facilities/${id}/attendants/?username=${encodeURIComponent(username)}`, { method: 'DELETE' }),

  // motorist
  vehicles: () => api.get('/api/v1/me/vehicles/'),
  addVehicle: body => api.post('/api/v1/me/vehicles/', body),
  deleteVehicle: plate => api.request(`/api/v1/me/vehicles/${encodeURIComponent(plate)}/`, { method: 'DELETE' }),
  mySessions: (params = {}) => api.get(`/api/v1/me/sessions/${query(params)}`),
  myPayments: () => api.get('/api/v1/me/payments/'),
  startSession: body => api.post('/api/v1/sessions/start/', body),
  session: id => api.get(`/api/v1/sessions/${id}/`),
  quote: id => api.get(`/api/v1/sessions/${id}/quote/`),
  exitSession: id => api.post(`/api/v1/sessions/${id}/exit/`, {}),
  pay: body => api.post('/api/v1/payments/stk-push/', body, { auth: false }),
  paymentStatus: id => api.get(`/api/v1/payments/${id}/status/`, { auth: false }),

  // attendant
  attendantFacilities: () => api.get('/api/v1/attendant/facilities/'),
  attendantSessions: () => api.get('/api/v1/attendant/sessions/'),
  recordCash: (id, body = {}) => api.post(`/api/v1/attendant/sessions/${id}/cash/`, body),
  collections: () => api.get('/api/v1/attendant/collections/'),

  // administration
  overview: () => api.get('/api/v1/admin/overview/'),
  accounts: () => api.get('/api/accounts/'),
  upsertAccount: body => api.post('/api/accounts/upsert/', body),
  transactions: () => api.get('/api/payments/'),
  activeSessions: () => api.get('/api/parking/active/'),
  fines: () => api.get('/api/enforcement/fines/'),
  alerts: () => api.get('/api/enforcement/alerts/'),
  waiveFine: id => api.patch(`/api/enforcement/fines/${id}/waive/`, {}),
  acknowledgeAlert: id => api.patch(`/api/enforcement/alerts/${id}/acknowledge/`, {}),
  summary: (params = {}) => api.get(`/api/reports/summary/${query(params)}`),

  // shared
  notifications: () => api.get('/api/v1/notifications/'),
  markNotificationRead: id => api.post(`/api/v1/notifications/${id}/read/`, {}),
  markAllNotificationsRead: () => api.post('/api/v1/notifications/read-all/', {}),
};

export default endpoints;
