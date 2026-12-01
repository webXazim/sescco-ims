/* Progressive enhancement: the server checks selection, permissions and versions. */
(() => {
  const form = document.querySelector('[data-execution-form]');
  if (!form) return;
  const rows = [...document.querySelectorAll('[data-execution-row]')];
  const all = form.querySelector('[data-execution-all]');
  const count = form.querySelector('[data-execution-count]');
  const selected = row => row.querySelector('[data-execution-select]');
  function refresh() {
    const n = rows.filter(row => selected(row).checked).length;
    count.textContent = `${n} of ${rows.length} editable works selected`;
    all.checked = rows.length > 0 && n === rows.length;
    all.indeterminate = n > 0 && n < rows.length;
  }
  rows.forEach(row => row.addEventListener('input', event => {
    if (event.target.matches('input[type=number],textarea,select')) selected(row).checked = true;
    refresh();
  }));
  all.addEventListener('change', () => { rows.forEach(row => { selected(row).checked = all.checked; }); refresh(); });
  form.querySelector('[data-execution-fill]').addEventListener('click', () => {
    const input = form.querySelector('[data-execution-value]');
    if (!input.value || !input.checkValidity()) { input.reportValidity(); return; }
    rows.filter(row => row.dataset.method === 'percentage' && selected(row).checked).forEach(row => { row.querySelector('[data-execution-measurement]').value = input.value; });
    refresh();
  });
  form.addEventListener('submit', event => {
    const n = rows.filter(row => selected(row).checked).length;
    if (!n) { event.preventDefault(); count.textContent = 'Select at least one work.'; return; }
    if (!window.confirm(`Save changes to ${n} selected work(s)?`)) event.preventDefault();
  });
  refresh();
})();
