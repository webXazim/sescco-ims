/* Progressive enhancement: server-side validation, authorization, versions and
   atomic saves remain authoritative. Edits are never automatically committed. */
(() => {
  const form = document.querySelector('[data-execution-form]');
  if (!form) return;
  const rows = [...document.querySelectorAll('[data-execution-row]')].filter(row => row.querySelector('[data-execution-select]')?.form === form);
  const all = form.querySelector('[data-execution-all]');
  const count = form.querySelector('[data-execution-count]');
  const fill = form.querySelector('[data-execution-fill]');
  const value = form.querySelector('[data-execution-value]');
  const save = form.querySelector('[data-execution-save]');
  if (!all || !count || !fill || !value || !save) return;
  const selected = row => row.querySelector('[data-execution-select]');
  const fields = row => [...row.querySelectorAll('input[type=number], textarea, select')];
  const initial = new Map(rows.flatMap(row => fields(row).map(control => [control, control.value])));
  const dirty = row => fields(row).some(control => control.value !== initial.get(control));
  const percentageRows = () => rows.filter(row => row.dataset.method === 'percentage' && selected(row).checked);
  const dock = document.createElement('div'); dock.className = 'pulse-edit-dock'; dock.hidden = true;
  const dockCount = document.createElement('span');
  const dockSave = document.createElement('button'); dockSave.type = 'button'; dockSave.className = 'btn btn-primary'; dockSave.textContent = 'Save selected';
  dockSave.addEventListener('click', () => form.requestSubmit());
  dock.append(dockCount, dockSave); document.body.append(dock);
  let submitting = false;
  function refreshDock() {
    const rect = form.getBoundingClientRect();
    const top = document.querySelector('.pulse-shell .topbar')?.getBoundingClientRect().bottom || 0;
    const toolbarVisible = rect.bottom > top && rect.top < window.innerHeight;
    dock.hidden = !rows.some(row=>selected(row).checked) || toolbarVisible;
    document.body.classList.toggle('pulse-edit-dock-visible', !dock.hidden);
  }
  function refresh() {
    const n = rows.filter(row => selected(row).checked).length;
    const changed = rows.filter(dirty).length;
    count.textContent = `${n} of ${rows.length} selected · ${changed} edited`;
    dockCount.textContent = `${n} selected · ${changed} edited`;
    all.checked = rows.length > 0 && n === rows.length;
    all.indeterminate = n > 0 && n < rows.length;
    all.disabled = !rows.length; save.disabled = !n; fill.disabled = !percentageRows().length;
    fill.title = fill.disabled ? 'Select percentage-based works first' : 'Apply only to selected percentage-based works';
    rows.forEach(row => {
      const tr = row.closest('tr'); tr?.classList.toggle('pulse-edit-selected', selected(row).checked); tr?.classList.toggle('pulse-edit-dirty', dirty(row));
    });
    refreshDock();
  }
  rows.forEach(row => {
    row.addEventListener('input', event => {
      if (fields(row).includes(event.target)) selected(row).checked = true;
      refresh();
    });
    row.addEventListener('change', refresh);
  });
  all.addEventListener('change', () => { rows.forEach(row => { selected(row).checked = all.checked; }); refresh(); });
  fill.addEventListener('click', () => {
    if (value.value === '' || !value.checkValidity()) { value.reportValidity(); return; }
    percentageRows().forEach(row => { row.querySelector('[data-execution-measurement]').value = value.value; });
    refresh();
  });
  form.addEventListener('submit', event => {
    const chosen = rows.filter(row => selected(row).checked);
    if (!chosen.length) { event.preventDefault(); count.textContent = 'Select at least one work.'; return; }
    for (const row of chosen) {
      for (const control of fields(row)) {
        if ((control.matches('input[type=number]') && control.value === '') || !control.checkValidity()) {
          event.preventDefault();
          const details = control.closest('details'); if (details) details.open = true;
          count.textContent = 'Check the selected work values before saving.';
          control.reportValidity(); control.focus(); return;
        }
      }
    }
    const omitted = rows.filter(row => dirty(row) && !selected(row).checked).length;
    if (!window.confirm(`Save changes to ${chosen.length} selected work(s)?${omitted ? ` ${omitted} edited but unselected work(s) will not be saved.` : ''}`)) { event.preventDefault(); return; }
    submitting = true;
  });
  window.addEventListener('beforeunload', event => {
    if (!submitting && rows.some(dirty)) { event.preventDefault(); event.returnValue = ''; }
  });
  window.addEventListener('pageshow', () => { submitting = false; refresh(); });
  let framePending = false;
  document.addEventListener('scroll', () => {
    if (!framePending) { framePending = true; requestAnimationFrame(() => { framePending = false; refreshDock(); }); }
  }, {capture:true, passive:true});
  window.addEventListener('resize', refreshDock);
  refresh();
})();
