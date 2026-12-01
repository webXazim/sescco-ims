"""Chromium smoke test of production Pulse CSS/JS using a static HTML fixture.
Requires Playwright and Chromium; does not render Django or test its database.
"""
import json
from pathlib import Path
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.parse import urlsplit, parse_qs
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
CSS = ['css/styles.css', 'platform/css/shell-switchers.css', 'platform/css/inventory-shell.css', 'project_pulse/css/project-pulse.css', 'platform/css/typography-readability.css']
JS = ['platform/js/shell-switchers.js', 'platform/js/inventory-shell.js', 'project_pulse/js/navigation.js']
ICON = '<svg class="nav-glyph" viewBox="0 0 24 24"><path d="M3 8h18v12H3z"/></svg>'
FIXTURE = '''<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1">''' + ''.join(f'<link rel="stylesheet" href="/static/{p}">' for p in CSS) + '''</head><body class="inventory-shell-v2 pulse-shell"><a class="pulse-skip-link" href="#pulse-main">Skip to content</a><div id="inventoryAppShell" class="app-shell" data-sidebar-collapsed="false" style="--inventory-sidebar-runtime:236px"><aside id="inventorySidebar" class="sidebar inventory-sidebar pulse-sidebar"><div class="brand"><a class="brand-mark" href="/">S</a><div class="brand-copy"><div class="brand-name">SESCCO MS</div><div class="brand-sub">Project Pulse</div></div><button class="inventory-sidebar__collapse" data-inventory-sidebar-collapse>‹</button><button class="pulse-mobile-close" data-pulse-mobile-close>×</button></div><nav class="nav inventory-sidebar__nav"><div class="nav-group inventory-nav-group"><div class="nav-label">Workspace</div>''' + ''.join(f'<a class="nav-link" href="/">{ICON}<span>{x}</span></a>' for x in ['Overview','Projects','My works','Approvals','Company financials','Reports']) + '''</div><div class="nav-group inventory-nav-group pulse-project-nav"><div class="nav-label">Current project</div><details class="pulse-project-switcher" data-pulse-project-switcher data-search-url="/search"><summary>''' + ICON + '''<span class="pulse-switcher-copy"><strong>EPCC Water Tank</strong><small>EPCC</small></span><svg class="pulse-nav-chevron" viewBox="0 0 24 24"><path d="m7 10 5 5 5-5"/></svg></summary><div class="pulse-switcher-panel"><label for="pulse-project-search">Find project</label><input type="search" id="pulse-project-search" data-pulse-project-search><div class="pulse-switcher-results" data-pulse-project-results></div><p data-pulse-project-status class="pulse-switcher-status" role="status"></p><a href="/">All projects</a></div></details>''' + ''.join(f'<a class="nav-link {"active" if x=="Work Categories" else ""}" href="/">{ICON}<span>{x}</span></a>' for x in ['Project overview','Work Categories','All Works','Import Works','Financials','Project team','Project reports']) + '''</div></nav></aside><button class="pulse-mobile-backdrop" data-pulse-mobile-close hidden tabindex="-1"></button><main class="main" id="pulse-page-body"><header class="topbar inventory-topbar"><button class="menu-button" data-sidebar-toggle aria-expanded="false">Menu</button><nav class="pulse-topbar-context"><a href="/">Project Pulse</a><span>/</span><a href="/">EPCC</a><span class="pulse-current-separator">/</span><span class="pulse-topbar-current">Work Progress</span></nav></header><div class="content pulse-content" id="pulse-main"><nav class="pulse-section-tabs"><a aria-current="location" href="/">Work Categories</a><a href="/">All Works</a><a href="/">Import Works</a></nav><section class="pulse-page-head"><div><h1>Work Progress</h1><p>Review works and track completion.</p></div></section><section class="pulse-panel"><div class="pulse-table-wrap"><table class="pulse-table"><thead><tr><th>Project</th><th>Status</th></tr></thead><tbody><tr data-pulse-project-row><td><a class="pulse-project-row-link" href="/project/EPCC">EPCC Water Tank</a></td><td>Active</td></tr>''' + '<tr><td>Sample work</td><td>In progress</td></tr>'*70 + '''</tbody></table></div></section></div></main><button class="inventory-collapsed-rail-toggle" data-inventory-sidebar-rail-toggle>›</button></div>''' + ''.join(f'<script src="/static/{p}"></script>' for p in JS) + '</body></html>'

class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs): super().__init__(*args, directory=str(ROOT), **kwargs)
    def log_message(self, *args): pass
    def do_GET(self):
        parsed = urlsplit(self.path)
        if parsed.path == '/search':
            q = parse_qs(parsed.query).get('q',[''])[0].lower()
            rows = [{'code':'EPCC','name':'EPCC Water Tank','status':'active','url':'/project/EPCC'}, {'code':'RCC','name':'RCC Civil','status':'active','url':'/project/RCC'}, {'code':'HTML','name':'<img src=x onerror=alert(1)>','status':'active','url':'/project/HTML'}]
            data = json.dumps({'results':[r for r in rows if q in r['name'].lower() or q in r['code'].lower()], 'more':False}).encode()
            self.send_response(200); self.send_header('Content-Type','application/json'); self.end_headers(); self.wfile.write(data)
        elif parsed.path == '/' or parsed.path.startswith('/project/'):
            self.send_response(200); self.send_header('Content-Type','text/html; charset=utf-8'); self.end_headers(); self.wfile.write(FIXTURE.encode())
        else: super().do_GET()


def run():
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    url = f'http://127.0.0.1:{server.server_port}/'
    checks=[]
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path='/usr/bin/chromium',args=['--no-sandbox'])
            page=browser.new_page(viewport={'width':1440,'height':900}); errors=[]; page.on('pageerror',lambda e: errors.append(str(e)))
            page.goto(url)
            page.locator('[data-pulse-project-switcher] summary').click()
            page.locator('[data-pulse-project-results] a').first.wait_for()
            assert page.locator('[data-pulse-project-results] a').count()==3
            assert page.locator('[data-pulse-project-results] img').count()==0
            checks.append('Search opens and renders server text safely')
            page.locator('#pulse-project-search').fill('RCC'); page.wait_for_function("document.querySelector('[data-pulse-project-results]').innerText.includes('RCC Civil') && document.querySelectorAll('[data-pulse-project-results] a').length === 1")
            page.locator('#pulse-project-search').press('ArrowDown'); assert page.locator(':focus').inner_text().startswith('RCC Civil')
            page.keyboard.press('Escape'); assert not page.locator('[data-pulse-project-switcher]').evaluate('(e)=>e.open')
            checks.append('Search filter, keyboard selection and Escape')
            page.locator('[data-inventory-sidebar-collapse]').click(); assert page.locator('#inventoryAppShell').get_attribute('data-sidebar-collapsed')=='true'
            page.locator('[data-inventory-sidebar-rail-toggle]').click(); assert page.locator('#inventoryAppShell').get_attribute('data-sidebar-collapsed')=='false'
            checks.append('Desktop collapse and expand')
            page.locator('.pulse-table-wrap').evaluate('(e)=>e.scrollTop=300'); assert page.locator('.pulse-table th').first.evaluate("e=>getComputedStyle(e).position")=='sticky'
            checks.append('Scrollable table with sticky header')
            page.locator('.pulse-table-wrap').evaluate('(e)=>e.scrollTop=0'); page.locator('[data-pulse-project-row] td').last.click(); page.wait_for_url('**/project/EPCC')
            checks.append('Project row navigation')
            page.set_viewport_size({'width':390,'height':844}); page.goto(url)
            assert page.locator('#inventorySidebar').evaluate('(e)=>e.inert')
            page.locator('[data-sidebar-toggle]').click(); assert page.locator('[data-sidebar-toggle]').get_attribute('aria-expanded')=='true'
            assert page.locator('#pulse-page-body').evaluate('(e)=>e.inert')
            page.keyboard.press('Escape'); assert page.locator('[data-sidebar-toggle]').get_attribute('aria-expanded')=='false'
            assert page.locator('[data-sidebar-toggle]').evaluate('(e)=>document.activeElement===e')
            page.locator('[data-sidebar-toggle]').click(); page.locator('.pulse-mobile-close').click(); assert not page.locator('#pulse-page-body').evaluate('(e)=>e.inert')
            checks.append('Mobile drawer, inert background, Escape and focus restoration')
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            assert not errors,errors
            checks.append('No horizontal viewport overflow or JavaScript errors')
            browser.close()
    finally: server.shutdown(); server.server_close()
    print(json.dumps({'fixture_checks':checks,'count':len(checks)},indent=2))

if __name__=='__main__': run()
