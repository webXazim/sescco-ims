/* Protect focused numeric/date/select controls from unintended wheel changes.
   Project Pulse also forwards a protected gesture to its normal scroll chain.
   Other modules retain their existing wheel-guard behavior. */
(() => {
  if (window.__sesccoWheelValueGuardInstalled) return;
  window.__sesccoWheelValueGuardInstalled = true;
  function forwardPulseWheel(event, target) {
    const scaleX = event.deltaMode === 2 ? window.innerWidth : event.deltaMode === 1 ? 16 : 1;
    const scaleY = event.deltaMode === 2 ? window.innerHeight : event.deltaMode === 1 ? 16 : 1;
    let dx = event.deltaX * scaleX, dy = event.deltaY * scaleY;
    if (event.shiftKey && !dx) { dx = dy; dy = 0; }
    const root = document.scrollingElement;
    for (let el = target.parentElement; el && el !== root; el = el.parentElement) {
      const style = getComputedStyle(el);
      for (const axis of ['x', 'y']) {
        const delta = axis === 'x' ? dx : dy;
        if (!delta || !/^(auto|scroll|overlay)$/.test(axis === 'x' ? style.overflowX : style.overflowY)) continue;
        const prop = axis === 'x' ? 'scrollLeft' : 'scrollTop';
        const before = el[prop];
        el.scrollBy({left:axis === 'x' ? delta : 0, top:axis === 'y' ? delta : 0, behavior:'instant'});
        if (axis === 'x') dx -= el[prop] - before; else dy -= el[prop] - before;
        // Match native containment where it is intentionally used (e.g. sidebar).
        const overscroll = axis === 'x' ? style.overscrollBehaviorX : style.overscrollBehaviorY;
        if (overscroll === 'contain' || overscroll === 'none') {
          if (axis === 'x') dx = 0; else dy = 0;
        }
      }
      if (!dx && !dy) return;
    }
    if (dx || dy) window.scrollBy({left:dx, top:dy, behavior:'instant'});
  }
  document.addEventListener("wheel", (event) => {
    const target = event.target;
    if (!(target instanceof Element)) return;
    const control = target.closest('input[type="number"], input[type="date"], input[type="time"], input[type="datetime-local"], select, [role="spinbutton"]');
    if (!control || document.activeElement !== control) return;
    const pulse = document.body?.classList.contains('pulse-shell');
    if (pulse && (event.ctrlKey || event.metaKey)) return; // browser zoom
    event.preventDefault();
    if (typeof control.blur === "function") control.blur();
    if (pulse && event.cancelable) forwardPulseWheel(event, target);
  }, { capture: true, passive: false });
})();
