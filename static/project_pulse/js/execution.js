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
  // Notes use the same form-associated fields and signed row token. Keep the
  // draft isolated until Apply; Cancel and Escape restore the prior draft.
  function setupNotes(row) {
    const dialog = row.querySelector('[data-notes-dialog]');
    const open = row.querySelector('[data-notes-open]');
    if (!dialog || !open || typeof dialog.showModal !== 'function') return;
    const controls = [...dialog.querySelectorAll('textarea, select')];
    const preview = row.querySelector('[data-notes-preview]');
    let snapshot = null;
    function renderPreview() {
      if (!preview) return;
      preview.replaceChildren();
      function line(label, value, className = '') {
        const span = document.createElement('span');
        span.className = className;
        span.textContent = label + (value.length > 65 ? value.slice(0, 64) + '…' : value);
        preview.append(span);
      }
      const issues = dialog.querySelector('[data-notes-issues]').value.trim();
      const remarks = dialog.querySelector('[data-notes-remarks]').value.trim();
      const status = dialog.querySelector('[data-notes-status]');
      if (issues) line('Issue: ', issues, 'pulse-category-issue');
      if (remarks) line('Remark: ', remarks);
      if (!issues && !remarks) line('', '—');
      if (status.value !== 'keep') line('Status: ', status.options[status.selectedIndex].text);
      const pending = controls.some(control => control.value !== initial.get(control));
      if (pending) line('', 'Unsaved notes', 'pulse-category-notes-pending');
    }
    function restore() {
      if (snapshot) controls.forEach((control, i) => { control.value = snapshot[i]; });
      snapshot = null;
    }
    open.hidden = false;
    open.addEventListener('click', () => {
      if (dialog.open) return;
      snapshot = controls.map(control => control.value);
      dialog.showModal();
    });
    function cancel() { restore(); dialog.close(); refresh(); open.focus(); }
    dialog.querySelectorAll('[data-notes-cancel]').forEach(button => button.addEventListener('click', cancel));
    dialog.addEventListener('cancel', event => { event.preventDefault(); cancel(); });
    dialog.addEventListener('close', () => { if (!dialog.open) { restore(); refresh(); } });
    dialog.querySelector('[data-notes-apply]').addEventListener('click', () => {
      for (const control of controls) { if (!control.checkValidity()) { control.reportValidity(); return; } }
      if (snapshot && controls.some((control, i) => control.value !== snapshot[i])) selected(row).checked = true;
      snapshot = null;
      renderPreview();
      dialog.close(); refresh(); open.focus();
    });
  }
  rows.forEach(row => {
    row.addEventListener('input', event => {
      if (event.target.closest('[data-notes-dialog][open]')) return;
      if (fields(row).includes(event.target)) selected(row).checked = true;
      refresh();
    });
    row.addEventListener('change', event => { if (!event.target.closest('[data-notes-dialog][open]')) refresh(); });
    setupNotes(row);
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
          const dialog = control.closest('[data-notes-dialog]'); if (dialog && !dialog.open) row.querySelector('[data-notes-open]')?.click();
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
