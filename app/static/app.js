'use strict';
const menu = document.getElementById('menu-toggle');
if (menu) {
  menu.addEventListener('click', () => {
    const open = document.body.classList.toggle('nav-open');
    menu.setAttribute('aria-expanded', String(open));
    menu.setAttribute('aria-label', open ? 'Закрыть меню' : 'Открыть меню');
  });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') { document.body.classList.remove('nav-open'); menu.setAttribute('aria-expanded', 'false'); }
  });
}
for (const form of document.querySelectorAll('.run-form')) {
  form.addEventListener('submit', () => {
    const button = form.querySelector('button');
    button.disabled = true;
    button.textContent = 'Проверки выполняются…';
    button.setAttribute('aria-busy', 'true');
  });
}
const dataset = document.getElementById('dataset_id');
const attribute = document.getElementById('attribute_id');
if (dataset && attribute) {
  const sync = () => {
    for (const option of attribute.options) {
      const hidden = Boolean(option.dataset.dataset && option.dataset.dataset !== dataset.value);
      option.hidden = hidden;
      option.disabled = hidden;
      if (hidden && option.selected) attribute.value = '';
    }
  };
  dataset.addEventListener('change', sync);
  sync();
}
