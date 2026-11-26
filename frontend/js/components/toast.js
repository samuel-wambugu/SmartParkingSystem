let activeToast;
let dismissTimer;

export function showToast(message, { variant = 'info', duration = 4500 } = {}) {
  if (activeToast) activeToast.remove();
  window.clearTimeout(dismissTimer);

  activeToast = document.createElement('div');
  activeToast.className = 'toast';
  activeToast.dataset.variant = variant;
  activeToast.setAttribute('role', variant === 'error' ? 'alert' : 'status');
  activeToast.textContent = message;
  document.body.append(activeToast);

  dismissTimer = window.setTimeout(() => {
    activeToast?.remove();
    activeToast = undefined;
  }, duration);

  return activeToast;
}

export function dismissToast() {
  window.clearTimeout(dismissTimer);
  activeToast?.remove();
  activeToast = undefined;
}
