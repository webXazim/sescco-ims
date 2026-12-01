/* One JSON field avoids Django's per-request 1,000-field default limit on large imports. */
(function () {
  "use strict";
  const form = document.querySelector("[data-pulse-import-form]");
  if (!form) return;
  function syncMode() {
    const selected = form.querySelector('input[name="import_mode"]:checked, input[type="hidden"][name="import_mode"]');
    form.querySelectorAll('select[data-import-index]').forEach(function (select) {
      if (select.querySelector('option[value="all"]')) {
        select.disabled = !!selected && selected.value !== "review";
      }
    });
    form.querySelectorAll('[data-import-field]').forEach(function (input) {
      input.disabled = !!selected && selected.value !== "review";
    });
  }
  form.querySelectorAll('input[name="import_mode"]').forEach(function (input) {
    input.addEventListener("change", syncMode);
  });
  syncMode();
  form.addEventListener("submit", function (event) {
    const selected = form.querySelector('input[name="import_mode"]:checked, input[type="hidden"][name="import_mode"]');
    if (selected && selected.value === "replace" && !window.confirm("Replace matched existing work data? This may overwrite in-app edits. Blank percentages will be preserved.")) {
      event.preventDefault();
      return;
    }
    const decisions = {};
    form.querySelectorAll("select[data-import-index]").forEach(function (select) {
      if (select.disabled) return;
      const index = select.dataset.importIndex;
      if (select.value === "fields") {
        const fields = Array.from(form.querySelectorAll('[data-field-row="' + index + '"]:checked')).map(function (input) { return input.dataset.importField; });
        decisions[index] = fields.length ? "fields:" + fields.join(",") : "keep";
      } else {
        decisions[index] = select.value;
      }
    });
    form.querySelector('input[name="decisions_json"]').value = JSON.stringify(decisions);
  });
})();
