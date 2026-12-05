/* Keyboard access to genuinely scrollable table regions, no wheel interception. */
(() => {
  if (!document.body.classList.contains('pulse-shell')) return;
  const wrappers = [...document.querySelectorAll('.pulse-table-wrap')];
  function refresh(wrapper) {
    const scrollable = wrapper.scrollWidth > wrapper.clientWidth + 2 || wrapper.scrollHeight > wrapper.clientHeight + 2;
    if (scrollable) {
      wrapper.tabIndex = 0;
      wrapper.setAttribute('role', 'region');
      if (!wrapper.hasAttribute('aria-label')) {
        const panel = wrapper.closest('section');
        const title = panel?.querySelector('h2,h3')?.textContent.trim() || document.querySelector('.pulse-page-head h1')?.textContent.trim() || 'Project Pulse';
        wrapper.setAttribute('aria-label', `${title} table (scrollable)`);
      }
    } else if (document.activeElement !== wrapper) {
      wrapper.removeAttribute('tabindex'); wrapper.removeAttribute('role'); wrapper.removeAttribute('aria-label');
    }
  }
  const observer = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(() => wrappers.forEach(refresh)) : null;
  wrappers.forEach(wrapper => { refresh(wrapper); observer?.observe(wrapper); if(wrapper.firstElementChild) observer?.observe(wrapper.firstElementChild); wrapper.addEventListener('blur',()=>refresh(wrapper)); });
  if (!observer) window.addEventListener('resize', () => wrappers.forEach(refresh));
})();
