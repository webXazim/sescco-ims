(() => {
  'use strict';
  const sidebar = document.getElementById('inventorySidebar');
  const shell = document.getElementById('inventoryAppShell');
  if (!sidebar || !shell || !document.body.classList.contains('pulse-shell')) return;
  const switcher = sidebar.querySelector('[data-pulse-project-switcher]');
  const summary = switcher?.querySelector('summary');
  const input = switcher?.querySelector('[data-pulse-project-search]');
  const results = switcher?.querySelector('[data-pulse-project-results]');
  const status = switcher?.querySelector('[data-pulse-project-status]');
  let timer, controller, generation = 0;
  function invalidate() {
    clearTimeout(timer); controller?.abort(); generation += 1;
  }
  async function search() {
    if (!switcher?.open) return;
    invalidate();
    const requestGeneration = generation;
    controller = new AbortController();
    results.replaceChildren(); status.textContent = 'Searching…';
    try {
      const url = new URL(switcher.dataset.searchUrl, window.location.href);
      url.searchParams.set('q', input.value.trim());
      const response = await fetch(url, {signal: controller.signal, credentials: 'same-origin', cache: 'no-store', headers: {Accept: 'application/json'}});
      if (!response.ok) throw new Error('Search failed');
      const data = await response.json();
      if (generation !== requestGeneration || !switcher.open) return;
      for (const project of data.results) {
        const destination = new URL(project.url, location.href);
        if (destination.origin !== location.origin || !['http:', 'https:'].includes(destination.protocol)) continue;
        const link = document.createElement('a'); link.href = destination.href;
        const name = document.createElement('strong'); name.textContent = project.name;
        const code = document.createElement('small'); code.textContent = project.code + ' · ' + project.status.replaceAll('_', ' ');
        link.append(name, code); results.append(link);
      }
      status.textContent = !data.results.length ? 'No matching projects.' : data.more ? 'Showing 25 results. Type to narrow your search.' : `${data.results.length} project${data.results.length === 1 ? '' : 's'} found.`;
    } catch (error) {
      if (error.name !== 'AbortError' && generation === requestGeneration) status.textContent = 'Search unavailable. Use All projects below.';
    }
  }
  if (switcher) {
    switcher.addEventListener('toggle', () => {
      if (switcher.open) {
        // A newly opened animated disclosure may still be clipped at toggle time.
        // Retry focus after layout, without stealing it if the user has moved on.
        input.focus();
        if (document.activeElement !== input) {
          requestAnimationFrame(() => {
            if (switcher.open && document.activeElement === summary) input.focus();
          });
          setTimeout(() => {
            if (switcher.open && document.activeElement === summary) input.focus();
          }, 220);
        }
        search();
      }
      else { invalidate(); results.replaceChildren(); status.textContent = ''; }
    });
    input.addEventListener('input', () => { invalidate(); results.replaceChildren(); status.textContent = 'Searching…'; timer = setTimeout(search, 180); });
    switcher.addEventListener('keydown', (event) => {
      if (event.key === 'Escape' && switcher.open) { event.stopPropagation(); switcher.open = false; summary.focus(); }
      if (event.key === 'ArrowDown' && event.target === input) { const first = results.querySelector('a'); if (first) { event.preventDefault(); first.focus(); } }
    });
    document.addEventListener('click', (event) => { if (!switcher.contains(event.target)) switcher.open = false; });
    new MutationObserver(() => { if (shell.dataset.sidebarCollapsed === 'true') switcher.open = false; }).observe(shell, {attributes:true, attributeFilter:['data-sidebar-collapsed']});
  }
  // Native disclosures keep keyboard and no-JS support. The name attribute
  // provides exclusive groups in modern browsers; the toggle handler also
  // covers older implementations. Route-derived state is never stored locally.
  const groups = [...sidebar.querySelectorAll('[data-pulse-nav-group]')];
  for (const group of groups) {
    const trigger = group.querySelector('summary');
    group.addEventListener('toggle', () => {
      if (group.open) groups.forEach(other => { if (other !== group) other.open = false; });
    });
    trigger.addEventListener('click', event => {
      if (shell.dataset.sidebarCollapsed !== 'true') return;
      // On the desktop icon rail, expand the shared shell before revealing links.
      const expand = document.querySelector('[data-inventory-sidebar-rail-toggle]');
      if (!expand) return;
      event.preventDefault();
      expand.click();
      group.open = true;
      trigger.focus();
    });
  }
  // Real anchors provide keyboard and no-JS access. Row click is enhancement only.
  document.querySelectorAll('[data-pulse-project-row]').forEach((row) => {
    row.addEventListener('click', (event) => {
      if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.target.closest('a,button,input,select,textarea,label,form') || window.getSelection()?.toString()) return;
      const link = row.querySelector('.pulse-project-row-link'); if (link) location.assign(link.href);
    });
  });
  // Mobile navigation uses the shared shell breakpoint, with focus restoration.
  const media = matchMedia('(max-width: 920px)');
  const toggle = document.querySelector('[data-sidebar-toggle]');
  const backdrop = document.querySelector('.pulse-mobile-backdrop');
  const main = document.getElementById('pulse-page-body');
  const skip = document.querySelector('.pulse-skip-link');
  let opened = false;
  function setDrawer(next, restoreFocus = true) {
    opened = media.matches && next;
    document.body.classList.toggle('sidebar-open', opened);
    sidebar.inert = media.matches && !opened;
    if (main) main.inert = opened;
    if (skip) skip.inert = opened;
    if (backdrop) backdrop.hidden = !opened;
    toggle?.setAttribute('aria-expanded', String(opened));
    if (opened) sidebar.querySelector('.pulse-mobile-close')?.focus();
    else if (restoreFocus && media.matches) toggle?.focus();
  }
  toggle?.addEventListener('click', () => setDrawer(!opened));
  document.querySelectorAll('[data-pulse-mobile-close]').forEach(button => button.addEventListener('click', () => setDrawer(false)));
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && opened && !event.defaultPrevented) setDrawer(false);
    if (event.key === 'Tab' && opened) {
      const focusable = [...sidebar.querySelectorAll('a[href],button,input,select,summary,[tabindex="0"]')].filter(el => !el.disabled && el.getClientRects().length && getComputedStyle(el).visibility !== 'hidden');
      const first = focusable[0], last = focusable.at(-1);
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
    }
  });
  media.addEventListener('change', () => setDrawer(false, false));
  setDrawer(false, false);
})();
