import { BASE_URL } from './api.js';
import { logout } from './auth.js';
import endpoints from './endpoints.js';
import { esc, friendlyError, initials } from './ui.js';

const ICON = {
  dashboard: '<svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/></svg>',
  car: '<svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M5 16l1.4-5.2A2 2 0 0 1 8.3 9h7.4a2 2 0 0 1 1.9 1.8L19 16"/><path d="M3 16h18v3a1 1 0 0 1-1 1h-1a1 1 0 0 1-1-1v-1H6v1a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1v-3z"/><circle cx="7.5" cy="13.5" r=".8"/><circle cx="16.5" cy="13.5" r=".8"/></svg>',
  pin: '<svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M12 21s7-5.5 7-11a7 7 0 1 0-14 0c0 5.5 7 11 7 11z"/><circle cx="12" cy="10" r="2.5"/></svg>',
  ticket: '<svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M4 7a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v3a2 2 0 0 0 0 4v3a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-3a2 2 0 0 0 0-4z"/><path d="M12 7v10" stroke-dasharray="2 3"/></svg>',
  users: '<svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="9" cy="8" r="3"/><path d="M3 20a6 6 0 0 1 12 0"/><path d="M16 5.5a3 3 0 0 1 0 5.8"/><path d="M17 14a5 5 0 0 1 4 5"/></svg>',
  chart: '<svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M4 20V4"/><path d="M4 20h16"/><path d="M8 16v-4"/><path d="M12 16V8"/><path d="M16 16v-6"/></svg>',
  bell: '<svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M18 8a6 6 0 0 0-12 0c0 6-2 7-2 7h16s-2-1-2-7"/><path d="M10.5 20a2 2 0 0 0 3 0"/></svg>',
  menu: '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.9"><path d="M4 7h16M4 12h16M4 17h16"/></svg>',
  logout: '<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M15 4h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-3"/><path d="M10 17l5-5-5-5"/><path d="M15 12H3"/></svg>',
};

/**
 * Build the authenticated application shell (sidebar + topbar + notification bell).
 * Returns helpers the page uses to react to navigation.
 */
export function mountShell({ nav = [], user = {}, title = '', subtitle = '', roleLabel = '', onNavigate = () => {} }) {
  const sidebar = document.querySelector('#sidebar');
  const topbar = document.querySelector('#topbar');
  if (!sidebar || !topbar) return null;

  const displayName = [user.first_name, user.last_name].filter(Boolean).join(' ') || user.username || 'Account';
  sidebar.innerHTML = `
    <a class="brand" href="index.html">
      <span class="brand-mark">NP</span>
      <span>Nyeri Parking<small>Revenue management</small></span>
    </a>
    <nav class="nav-group" aria-label="Main navigation">
      ${nav.map(item => `<button class="nav-item" type="button" data-target="${esc(item.id)}">${ICON[item.icon] || ''}<span>${esc(item.label)}</span></button>`).join('')}
    </nav>
    <div class="sidebar-foot">
      <div class="sidebar-user">
        <span class="avatar">${esc(initials(displayName))}</span>
        <span class="who"><strong>${esc(displayName)}</strong><span>${esc(roleLabel)}</span></span>
      </div>
    </div>`;

  topbar.innerHTML = `
    <div class="row">
      <button class="icon-btn menu-toggle" type="button" id="menu-toggle" aria-label="Open navigation">${ICON.menu}</button>
      <div class="topbar-title">${esc(title)}<span>${esc(subtitle)}</span></div>
    </div>
    <div class="topbar-actions">
      <div class="notif-wrap">
        <button class="icon-btn" type="button" id="notif-toggle" aria-label="Notifications" aria-expanded="false">${ICON.bell}<span class="notif-dot" id="notif-count" hidden>0</span></button>
        <div class="notif-panel" id="notif-panel" hidden></div>
      </div>
      <button class="btn small secondary" type="button" id="logout-button">${ICON.logout} Sign out</button>
    </div>`;

  const setActive = id => {
    sidebar.querySelectorAll('.nav-item').forEach(item => {
      item.classList.toggle('active', item.dataset.target === id);
    });
  };

  sidebar.querySelectorAll('.nav-item').forEach(item => {
    item.addEventListener('click', () => {
      setActive(item.dataset.target);
      sidebar.classList.remove('open');
      document.querySelector('.sidebar-backdrop')?.remove();
      onNavigate(item.dataset.target);
    });
  });

  const toggle = document.querySelector('#menu-toggle');
  toggle?.addEventListener('click', () => {
    sidebar.classList.add('open');
    const backdrop = document.createElement('div');
    backdrop.className = 'sidebar-backdrop';
    backdrop.addEventListener('click', () => {
      sidebar.classList.remove('open');
      backdrop.remove();
    });
    document.body.append(backdrop);
  });

  document.querySelector('#logout-button')?.addEventListener('click', () => {
    logout({ baseUrl: BASE_URL, loginPath: 'login.html' });
  });

  wireNotifications();
  if (nav.length) setActive(nav[0].id);
  return { setActive };
}

async function wireNotifications() {
  const toggle = document.querySelector('#notif-toggle');
  const panel = document.querySelector('#notif-panel');
  const count = document.querySelector('#notif-count');
  if (!toggle || !panel) return;

  const render = payload => {
    if (count) {
      count.textContent = String(payload.unread_count || 0);
      count.hidden = !payload.unread_count;
    }
    if (!payload.notifications?.length) {
      panel.innerHTML = '<div class="empty" style="padding:28px 16px"><div class="empty-title">No notifications</div><div class="small">Activity on your facilities will appear here.</div></div>';
      return;
    }
    panel.innerHTML = `
      <div class="notif-item" style="display:flex;justify-content:space-between;align-items:center;background:var(--surface-raised)">
        <strong class="small">Notifications</strong>
        <button class="btn ghost small" type="button" data-read-all>Mark all read</button>
      </div>
      ${payload.notifications.map(item => `
        <div class="notif-item ${item.read ? '' : 'unread'}" data-id="${item.id}">
          <div class="t">${esc(item.title)}</div>
          ${item.body ? `<div class="b">${esc(item.body)}</div>` : ''}
          <div class="d">${esc(new Date(item.created_at).toLocaleString('en-KE'))}</div>
        </div>`).join('')}`;
  };

  const load = async () => {
    try {
      render(await endpoints.notifications());
    } catch (error) {
      panel.innerHTML = `<div class="empty small" style="padding:24px 16px">${esc(friendlyError(error))}</div>`;
    }
  };

  toggle.addEventListener('click', async () => {
    const open = panel.hidden;
    panel.hidden = !open;
    toggle.setAttribute('aria-expanded', String(open));
    if (open) await load();
  });

  panel.addEventListener('click', async event => {
    const markAll = event.target.closest('[data-read-all]');
    if (markAll) {
      await endpoints.markAllNotificationsRead().catch(() => {});
      await load();
      return;
    }
    const item = event.target.closest('.notif-item[data-id]');
    if (!item) return;
    item.classList.remove('unread');
    await endpoints.markNotificationRead(item.dataset.id).catch(() => {});
    await load();
  });

  document.addEventListener('click', event => {
    if (!event.target.closest('.notif-wrap')) {
      panel.hidden = true;
      toggle.setAttribute('aria-expanded', 'false');
    }
  });

  load();
}
