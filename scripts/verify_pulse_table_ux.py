"""Real Chromium wheel/keyboard checks using current CSS and JS, no Django DB.
Run: python scripts/verify_pulse_table_ux.py (requires Playwright + Chromium).
"""
from pathlib import Path
from shutil import which
from playwright.sync_api import sync_playwright
from verify_pulse_context_navigation import load

ROOT = Path(__file__).resolve().parents[1]

def table(n, ident='table', wide=False):
    return f'<div class="pulse-table-wrap" id="{ident}"><table class="pulse-table" {"style=\"min-width:1600px\"" if wide else ""}><thead><tr><th>Work</th><th>Progress</th></tr></thead><tbody>' + ''.join(f'<tr><td>Work {i}</td><td>{i}%</td></tr>' for i in range(n)) + '</tbody></table></div>'

# Use the actual form-associated fields outside the form, as in execution_cell.html.
def editor():
    form = '''<form id="pulse-execution-form" data-execution-form class="pulse-execution-toolbar" novalidate><label><input type="checkbox" data-execution-all>Select page</label><input type="number" min="0" max="100" step=".01" data-execution-value><button type="button" data-execution-fill>Apply to selected</button><button type="submit" data-execution-save>Save selected works</button><span data-execution-count></span></form>'''
    rows = []
    for i, method in enumerate(('percentage','quantity','percentage')):
        max_attr = 'max="100"' if method == 'percentage' else ''
        rows.append(f'''<tr><td>Work {i}</td><td><div data-execution-row data-method="{method}" class="pulse-inline-edit"><input form="pulse-execution-form" type="checkbox" name="selected" value="{i+1}" data-execution-select><input id="value-{i}" form="pulse-execution-form" type="number" min="0" {max_attr} step=".01" value="20" data-execution-measurement><details><summary>Notes</summary><textarea form="pulse-execution-form">Original</textarea><select form="pulse-execution-form"><option value="keep">Keep</option><option value="blocked">Blocked</option></select></details></div></td></tr>''')
    return form+'<div class="pulse-table-wrap"><table class="pulse-table"><thead><tr><th>Work</th><th>Progress</th></tr></thead><tbody>'+''.join(rows)+'</tbody></table></div>'

def install(page, content, editing=False):
    page.locator('#pulse-main').evaluate('(el,html)=>{el.innerHTML=html}', '<section class="pulse-panel">'+content+'</section><div style="height:1300px">More page content</div>')
    for path in ['platform/js/prevent-wheel-value-changes.js','project_pulse/js/table-ux.js'] + (['project_pulse/js/execution.js'] if editing else []):
        page.add_script_tag(content=(ROOT/'static'/path).read_text())
    page.evaluate('window.scrollTo(0,0)')
    page.wait_for_timeout(100)

def wheel_at(page, selector, dx=0, dy=440, point=None):
    rect=page.locator(selector).bounding_box()
    assert rect, selector
    x,y=point or (rect['x']+min(160,rect['width']/2),min(rect['y']+100,page.viewport_size['height']-30))
    page.mouse.move(x,y); page.mouse.wheel(dx,dy); page.wait_for_timeout(300)

def run():
    checks=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=which('chromium') or which('chromium-browser'),args=['--no-sandbox'])
        page, errors=load(browser)
        install(page,table(3))
        wheel_at(page,'#table'); assert page.evaluate('scrollY') > 0
        checks.append('Short table: wheel scrolls page')
        assert not errors, errors; page.close()
        page, errors=load(browser)
        install(page,table(65,wide=True))
        wheel_at(page,'#table'); assert page.locator('#table').evaluate('e=>e.scrollTop') > 0
        page.locator('#table').evaluate('e=>e.scrollTop=e.scrollHeight')
        page.evaluate('window.scrollTo(0,0)'); wheel_at(page,'#table'); assert page.evaluate('scrollY')>0
        checks.append('Long table: wheel scrolls table then chains to page at bottom')
        page.evaluate('window.scrollTo(0,0)'); page.locator('#table').evaluate('e=>e.scrollTop=0'); wheel_at(page,'#table',dx=400,dy=0)
        assert page.locator('#table').evaluate('e=>e.scrollLeft') > 0
        assert page.locator('#table').get_attribute('tabindex')=='0'
        checks.append('Wide table: horizontal wheel and keyboard focus')
        assert not errors,errors;page.close()
        page,errors=load(browser)
        nested='<div class="pulse-table-wrap" id="outer"><table class="pulse-table pulse-work-category-table"><tbody><tr><td>Category</td></tr><tr><td class="pulse-expanded-cell"><section class="pulse-expanded-works">'+table(55,'inner')+'</section></td></tr></tbody></table></div>'
        install(page,nested)
        assert page.locator('#outer').evaluate('e=>e.scrollHeight-e.clientHeight')<=2
        assert page.locator('#inner').evaluate('e=>e.scrollHeight-e.clientHeight')<=2
        wheel_at(page,'#inner');assert page.evaluate('scrollY')>0
        checks.append('Expanded category: no nested vertical scroll trap')
        assert not errors,errors;page.close()
        page,errors=load(browser,viewport={'width':390,'height':844})
        install(page,table(65,wide=True)); assert page.locator('#table').evaluate('e=>e.scrollHeight-e.clientHeight')<=2
        wheel_at(page,'#table'); assert page.evaluate('scrollY')>0
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        checks.append('Mobile: page scrolling and contained wide table')
        assert not errors,errors;page.close()
        page,errors=load(browser)
        install(page,editor(),True)
        target=page.locator('#value-0'); target.focus(); rect=target.bounding_box()
        wheel_at(page,'#value-0',point=(rect['x']+10,rect['y']+10))
        assert target.input_value()=='20';assert page.evaluate('scrollY')>0
        checks.append('Focused number: wheel preserves value and moves page')
        page.evaluate('window.scrollTo(0,0)'); page.locator('[data-execution-all]').check(); page.locator('[data-execution-value]').fill('45.5'); page.locator('[data-execution-fill]').click()
        assert target.input_value()=='45.5' and page.locator('#value-1').input_value()=='20' and page.locator('#value-2').input_value()=='45.5'
        assert page.locator('tr.pulse-edit-selected').count()==3
        assert page.locator('[data-execution-count]').inner_text()=='3 of 3 selected · 2 edited'
        checks.append('Bulk selection: quantity works unaffected, selection and edited count accurate')
        page.evaluate('window.scrollTo(0,900)');page.wait_for_timeout(200);assert page.locator('.pulse-edit-dock').is_visible()
        page.locator('.pulse-edit-dock button').focus(); assert page.locator('.pulse-edit-dock button').evaluate('e=>e===document.activeElement')
        page.evaluate('window.scrollTo(0,0)');page.wait_for_timeout(200);assert not page.locator('.pulse-edit-dock').is_visible()
        checks.append('Selected rows: floating Save appears only when original toolbar is offscreen')
        page.locator('[data-execution-select]').nth(0).uncheck();assert page.locator('tr.pulse-edit-dirty:not(.pulse-edit-selected)').count()==1
        page.locator('#value-2').fill('101'); page.locator('[data-execution-save]').click(); assert page.locator('#value-2').evaluate('e=>e===document.activeElement')
        checks.append('Unselected edited row highlighted; invalid selected percentage prevents submit')
        page.locator('#value-2').fill('45.5'); page.evaluate("document.querySelector('[data-execution-form]').addEventListener('submit',e=>{e.preventDefault(); window.payload=[...new FormData(e.target).getAll('selected')];})")
        dialogs=[];page.on('dialog',lambda d:(dialogs.append(d.message),d.accept()))
        page.locator('[data-execution-save]').click();assert page.evaluate('window.payload')==['2','3'];assert 'edited but unselected' in dialogs[-1]
        checks.append('Save submits only chosen IDs and warns about omitted edits')
        assert not errors,errors;page.close()
        browser.close()
    for name in checks: print('PASS',name)
    print(f'{len(checks)} table and editing browser checks passed.')

if __name__=='__main__':run()
