export function openModal(modal) {
  const element = typeof modal === 'string' ? document.querySelector(modal) : modal;
  if (!element) return;
  element.hidden = false;
  element.setAttribute('aria-hidden', 'false');
  document.body.style.overflow = 'hidden';
  element.querySelector('[data-modal-close], button, input, select, textarea')?.focus();
}

export function closeModal(modal) {
  const element = typeof modal === 'string' ? document.querySelector(modal) : modal;
  if (!element) return;
  element.hidden = true;
  element.setAttribute('aria-hidden', 'true');
  document.body.style.overflow = '';
}

export function initModals(root = document) {
  root.querySelectorAll('[data-modal]').forEach(modal => {
    modal.addEventListener('click', event => {
      if (event.target === modal || event.target.closest('[data-modal-close]')) closeModal(modal);
    });
  });

  root.addEventListener('keydown', event => {
    if (event.key === 'Escape') {
      root.querySelectorAll('[data-modal]:not([hidden])').forEach(closeModal);
    }
  });
}
