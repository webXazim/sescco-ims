(() => {
  const form = document.getElementById('pulse-global-review');
  if (!form) return;
  const groups = [...form.querySelectorAll('[data-project]')];
  for (const group of groups) {
    const mode = group.querySelector('[data-global-mode]');
    const include = group.querySelector('input[name^="include_"]');
    const sync = () => {
      for (const input of group.querySelectorAll('[data-global-field]')) input.disabled = !include.checked || mode?.value !== 'review';
      if (mode) mode.required = include.checked;
    };
    mode?.addEventListener('change', sync);
    include.addEventListener('change', sync);
    sync();
  }
  document.getElementById('pulse-global-bulk-apply')?.addEventListener('click', () => {
    const value = document.getElementById('pulse-global-bulk-mode').value;
    if (!value) return;
    if (value === 'replace' && !window.confirm('Replace eligible existing values in all included projects with protected changes?')) return;
    for (const group of groups) {
      const mode = group.querySelector('[data-global-mode]');
      if (mode && group.querySelector('input[name^="include_"]').checked) {
        mode.value = value;
        mode.dispatchEvent(new Event('change'));
      }
    }
  });
  form.addEventListener('submit', () => {
    const decisions = {};
    for (const group of groups) {
      if (!group.querySelector('input[name^="include_"]').checked || group.querySelector('[data-global-mode]')?.value !== 'review') continue;
      const fields = {};
      for (const input of group.querySelectorAll('[data-global-field]:checked:not(:disabled)')) (fields[input.dataset.workIndex] ||= []).push(input.dataset.globalField);
      decisions[group.dataset.project] = Object.fromEntries(Object.entries(fields).map(([k,v]) => [k, 'fields:' + v.join(',')]));
    }
    form.querySelector('[name="field_decisions"]').value = JSON.stringify(decisions);
  });
})();
