"""Local, offline browser fixture for the contextual sidebar.

Uses actual CSS and JS; Django route/template rendering is covered separately by
Project Pulse's integration tests. No network or database is used here.
"""
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
CSS = ['css/styles.css', 'platform/css/shell-switchers.css', 'platform/css/inventory-shell.css', 'project_pulse/css/project-pulse.css', 'platform/css/typography-readability.css']
JS = ['platform/js/shell-switchers.js', 'platform/js/inventory-shell.js', 'project_pulse/js/navigation.js']
ICON = '<svg class="nav-glyph" viewBox="0 0 24 24"><path d="M3 8h18v12H3z"/></svg>'
CHEVRON = '<svg class="pulse-nav-chevron" viewBox="0 0 24 24"><path d="m7 10 5 5 5-5"/></svg>'

def link(name, active=False, child=False):
    return f'<a href="#" class="nav-link {"pulse-nav-child" if child else ""} {"active" if active else ""}" {"aria-current=location" if active else ""}>{"" if child else ICON}<span>{name}</span></a>'

def group(key, label, children, active=False):
    return f'<details class="pulse-nav-section" data-pulse-nav-group="{key}" name="pulse-project-sections" {"open data-current-section" if active else ""}><summary class="nav-link pulse-nav-group-trigger {"pulse-group-current" if active else ""}">{ICON}<span>{label}</span>{CHEVRON}</summary><div class="pulse-nav-children">{"".join(link(item, active and i == 0, True) for i, item in enumerate(children))}</div></details>'

def fixture(project):
    if project:
        content = '<div class="nav-group inventory-nav-group pulse-project-nav" data-pulse-project-nav>' + link('All projects') + f'''<details class="pulse-project-switcher" data-pulse-project-switcher data-search-url="https://example.invalid/search"><summary>{ICON}<span class="pulse-switcher-copy"><strong>EPCC Water Tank</strong><small>EPCC-WATER-TANK</small></span>{CHEVRON}</summary><div class="pulse-switcher-panel"><label for="pulse-project-search">Find project</label><input id="pulse-project-search" type="search" data-pulse-project-search><div data-pulse-project-results></div><p data-pulse-project-status></p><a href="#">All projects</a></div></details><div class="nav-label pulse-project-label">Project management</div>''' + link('Overview') + group('execution','Execution',['Work Categories','All Works'],True) + group('finance','Financials',['Financial Overview','Contracts &amp; Forecasts','Budgets','Commitments','Billing &amp; Payments']) + group('expenses','Expenses',['All Expenses','Expense Categories','Expense Approvals']) + link('Team') + link('Reports') + '</div>'
    else:
        content = '<div class="nav-group inventory-nav-group" data-pulse-workspace-nav><div class="nav-label">Workspace</div>' + ''.join(link(item, item == 'Projects') for item in ['Overview','Projects','My works','Company financials','Approvals','Reports']) + '</div>'
    return f'''<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"></head><body class="inventory-shell-v2 pulse-shell"><a class="pulse-skip-link" href="#pulse-main">Skip to content</a><div id="inventoryAppShell" class="app-shell" data-sidebar-collapsed="false" style="--inventory-sidebar-runtime:236px"><aside id="inventorySidebar" class="sidebar inventory-sidebar pulse-sidebar"><div class="brand inventory-sidebar__brand"><a class="brand-mark" href="#">S</a><div class="brand-copy"><div class="brand-name">SESCCO MS</div><div class="brand-sub">Project Pulse</div></div><button class="inventory-sidebar__collapse" data-inventory-sidebar-collapse>‹</button><button class="pulse-mobile-close" data-pulse-mobile-close>×</button></div><div class="inventory-sidebar__switchers"><div class="platform-switchers" data-platform-switchers><details class="platform-switcher platform-switcher--module" data-platform-switcher><summary class="platform-switcher__trigger"><span class="platform-switcher__code">PP</span><span class="platform-switcher__copy"><strong>Project Pulse</strong><small>Module</small></span></summary><div class="platform-switcher__menu"><a class="platform-switcher__item" href="#">Inventory Management</a></div></details></div></div><nav class="nav inventory-sidebar__nav pulse-context-nav" data-pulse-nav-mode="{'project' if project else 'workspace'}">{content}</nav><div class="sidebar-foot inventory-sidebar__footer"><span>SESCCO account</span></div></aside><button class="pulse-mobile-backdrop" data-pulse-mobile-close hidden tabindex="-1"></button><main class="main" id="pulse-page-body"><header class="topbar inventory-topbar"><button class="menu-button" data-sidebar-toggle aria-expanded="false">Menu</button><nav class="pulse-topbar-context"><a href="#">Project Pulse</a></nav></header><div class="content pulse-content" id="pulse-main"><h1>Work Progress</h1></div></main><button class="inventory-collapsed-rail-toggle" data-inventory-sidebar-rail-toggle>›</button></div></body></html>'''

def load(browser, project=True, reduced=False, viewport=None):
    page = browser.new_page(viewport=viewport or {'width':1440,'height':900}, reduced_motion='reduce' if reduced else 'no-preference')
    page.set_default_timeout(3500)
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.set_content(fixture(project))
    for path in CSS:
        page.add_style_tag(content=(ROOT/'static'/path).read_text())
    # Search result rendering is covered by the existing HTTP fixture; this
    # stub only keeps the local interaction test entirely network-free.
    page.evaluate("window.fetch = async () => ({ok: true, json: async () => ({results: [], more: false})})")
    for path in JS:
        page.add_script_tag(content=(ROOT/'static'/path).read_text())
    return page, errors

def run():
    checks = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path='/usr/bin/chromium', args=['--no-sandbox'])
        page, errors = load(browser, False)
        assert page.locator('[data-pulse-workspace-nav]').count() == 1
        assert page.locator('[data-pulse-project-nav]').count() == 0
        assert page.locator('.platform-switcher--module').is_visible()
        checks.append('Workspace-only mode retains module selector')
        page.close()
        page, errors = load(browser)
        groups = page.locator('[data-pulse-nav-group]')
        assert page.locator('[data-pulse-workspace-nav]').count() == 0
        assert page.locator('.platform-switcher--module').is_visible()
        assert groups.locator('[aria-current]').count() == 1
        assert page.locator('[data-pulse-nav-group=execution]').evaluate('(e)=>e.open')
        checks.append('Project-only mode and route-selected group')
        for name in ['finance','expenses','execution']:
            page.locator(f'[data-pulse-nav-group={name}] summary').click()
            page.wait_for_function(f"document.querySelector('[data-pulse-nav-group={name}]').open && document.querySelectorAll('[data-pulse-nav-group][open]').length === 1")
        checks.append('Exclusive animated accordion')
        trigger = page.locator('[data-pulse-nav-group=finance] summary')
        trigger.focus(); page.keyboard.press('Enter')
        assert page.locator('[data-pulse-nav-group=finance]').evaluate('(e)=>e.open')
        page.keyboard.press('Space')
        assert not page.locator('[data-pulse-nav-group=finance]').evaluate('(e)=>e.open')
        checks.append('Keyboard disclosure controls')
        page.locator('[data-pulse-project-switcher] summary').click()
        page.locator('#pulse-project-search').wait_for(state='visible')
        page.wait_for_function("document.activeElement.id === 'pulse-project-search'")
        page.keyboard.press('Escape')
        assert not page.locator('[data-pulse-project-switcher]').evaluate('(e)=>e.open')
        checks.append('Project switcher open and Escape')
        page.locator('[data-inventory-sidebar-collapse]').click()
        assert page.locator('#inventoryAppShell').get_attribute('data-sidebar-collapsed') == 'true'
        page.locator('[data-pulse-nav-group=finance] summary').click()
        assert page.locator('#inventoryAppShell').get_attribute('data-sidebar-collapsed') == 'false'
        assert page.locator('[data-pulse-nav-group=finance]').evaluate('(e)=>e.open')
        checks.append('Icon-rail group expands sidebar')
        assert not errors, errors
        page.close()
        page, errors = load(browser, viewport={'width':390,'height':844})
        assert page.locator('#inventorySidebar').evaluate('(e)=>e.inert')
        page.locator('[data-sidebar-toggle]').click()
        assert page.locator('#pulse-page-body').evaluate('(e)=>e.inert')
        page.locator('[data-pulse-nav-group=expenses] summary').click()
        assert page.locator('[data-pulse-nav-group=expenses]').evaluate('(e)=>e.open')
        page.keyboard.press('Escape')
        assert not page.locator('#pulse-page-body').evaluate('(e)=>e.inert')
        assert page.locator('[data-sidebar-toggle]').evaluate('(e)=>document.activeElement===e')
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        assert not errors, errors
        checks.append('Mobile drawer, group controls, focus restoration, no overflow')
        page.close()
        page, errors = load(browser, reduced=True)
        assert page.locator('.pulse-context-nav').evaluate('(e)=>getComputedStyle(e).animationName') == 'none'
        assert page.locator('.pulse-nav-chevron').first.evaluate('(e)=>getComputedStyle(e).transitionDuration') == '0s'
        assert not errors, errors
        checks.append('Reduced-motion preference honoured')
        browser.close()
    for item in checks: print('PASS', item)
    print(f'{len(checks)} local browser fixture checks passed.')

if __name__ == '__main__': run()
