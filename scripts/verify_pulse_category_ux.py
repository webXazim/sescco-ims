"""Offline Chromium category-register interaction tests.
Uses actual notes template with sample values, shared production CSS/JS and
representative table/form markup. Does not exercise Django ORM or HTTP views.
"""
from pathlib import Path
from shutil import which
from playwright.sync_api import sync_playwright
from verify_pulse_context_navigation import load
from verify_pulse_table_ux import install, wheel_at

ROOT=Path(__file__).resolve().parents[1]

def fixture(n=5):
    form='''<form id="pulse-execution-form" data-execution-form class="pulse-execution-toolbar" novalidate><label><input type="checkbox" data-execution-all>Select page</label><label>Set selected percentage <input type="number" min="0" max="100" step=".01" data-execution-value></label><button type="button" class="btn" data-execution-fill>Apply to selected</button><button type="submit" class="btn btn-primary" data-execution-save>Save selected works</button><span data-execution-count></span></form>'''
    notes_template=(ROOT/'templates/project_pulse/category_notes_editor.html').read_text()
    rows=[]
    for i in range(n):
        qty=i==1; pk=i+1; title=f'Work {pk}: Pour and cure foundation blinding concrete'
        notes=notes_template.replace('{{ task.pk }}',str(pk)).replace('{{ task.title }}',title).replace('{{ task.issues }}','').replace('{{ task.remarks }}','Original remark').replace('{{ task.get_status_display }}','In progress')
        rows.append(f'''<tr data-execution-row data-method="{'quantity' if qty else 'percentage'}"><td class="pulse-category-select-col"><input type="checkbox" form="pulse-execution-form" name="selected" value="{pk}" data-execution-select><input type="hidden" form="pulse-execution-form" name="token_{pk}" value="test-token-{pk}"></td><td class="pulse-serial-col">2.{pk}</td><td class="pulse-work-description"><strong>{title}</strong></td><td>m³</td><td class="pulse-number-col">100</td><td class="pulse-category-progress-cell"><div class="pulse-category-value"><input form="pulse-execution-form" type="number" name="value_{pk}" min="0" {'step=".0001"' if qty else 'max="100" step=".01"'} value="20" required data-execution-measurement><small>{'m³ done' if qty else '%'}</small></div><div class="pulse-progress-inline"><small>Saved: 20%</small><div class="pulse-progress-track"><div class="pulse-progress-fill" style="width:20%"></div></div></div></td><td><span class="pulse-status">In progress</span></td><td class="pulse-category-notes-cell"><div class="pulse-category-notes-preview" data-notes-preview><span>Remark: Original remark</span></div>{notes}</td><td><div class="pulse-row-actions pulse-category-actions"><a href="#" class="pulse-text-link">History</a><a href="#" class="pulse-text-link">Edit</a><a href="#" class="pulse-text-link">Expenses</a></div></td></tr>''')
    header=''.join(f'<th>{h}</th>' for h in ['SN','Work','Unit','Planned qty','Completion','Status','Notes','Actions'])
    return '<div class="pulse-category-page"><section class="pulse-page-head pulse-category-heading"><h1>Foundation</h1></section><section class="pulse-panel pulse-category-register">'+form+'<div id="category-register" class="pulse-table-wrap pulse-category-table-wrap"><table class="pulse-table pulse-works-table pulse-category-work-table"><thead><tr><th class="pulse-category-select-col"></th>'+header+'</tr></thead><tbody>'+''.join(rows)+'</tbody></table></div></section></div>'

def run():
    checks=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=which('chromium'),args=['--no-sandbox'])
        page,errors=load(browser)
        install(page,fixture(),True)
        rows=page.locator('[data-execution-row]'); first=rows.nth(0); dialog=first.locator('dialog'); button=first.locator('[data-notes-open]')
        height=first.bounding_box()['height']; assert height < 110,height
        assert not dialog.is_visible()
        assert page.locator('#category-register').evaluate('e=>e.scrollHeight-e.clientHeight')<=2
        checks.append(f'Five compact rows, notes closed; first row {height:.0f}px; no inner vertical scrolling')
        button.click(); assert dialog.is_visible(); assert first.bounding_box()['height']==height
        dialog.locator('[data-notes-issues]').fill('Temporary issue'); dialog.locator('[data-notes-status]').select_option('blocked')
        assert not first.locator('[data-execution-select]').is_checked()
        dialog.locator('[data-notes-cancel]').last.click(); assert not dialog.is_visible()
        assert dialog.locator('[data-notes-issues]').input_value()=='' and dialog.locator('[data-notes-status]').input_value()=='keep'
        assert page.locator('[data-execution-count]').inner_text()=='0 of 5 selected · 0 edited'
        checks.append('Cancel restores prior values without marking the row edited')
        button.click(); dialog.locator('[data-notes-remarks]').fill('Escape draft'); page.keyboard.press('Escape')
        assert not dialog.is_visible() and dialog.locator('[data-notes-remarks]').input_value()=='Original remark'
        checks.append('Escape cancels draft and returns to compact row')
        button.click(); dialog.locator('[data-notes-issues]').fill('<b>Inspection pending</b>'); dialog.locator('[data-notes-remarks]').fill('Measured 40 m3'); dialog.locator('[data-notes-status]').select_option('blocked'); dialog.locator('[data-notes-apply]').click()
        assert not dialog.is_visible() and first.locator('[data-execution-select]').is_checked()
        assert 'Unsaved notes' in first.locator('[data-notes-preview]').inner_text(); assert first.locator('[data-notes-preview] b').count()==0
        assert page.locator('[data-execution-count]').inner_text()=='1 of 5 selected · 1 edited'
        checks.append('Apply stages notes, status and selection; preview is text-safe')
        button.click(); dialog.locator('[data-notes-issues]').fill('discard this'); page.keyboard.press('Escape')
        assert dialog.locator('[data-notes-issues]').input_value()=='<b>Inspection pending</b>'
        assert first.locator('[data-execution-select]').is_checked()
        checks.append('Cancel after prior Apply preserves staged notes')
        page.locator('[data-execution-all]').check(); page.locator('[data-execution-value]').fill('45.5'); page.locator('[data-execution-fill]').click()
        assert first.locator('[data-execution-measurement]').input_value()=='45.5' and rows.nth(1).locator('[data-execution-measurement]').input_value()=='20'
        checks.append('Bulk percentage excludes quantity rows')
        payload=page.locator('[data-execution-form]').evaluate('e=>Object.fromEntries(new FormData(e))')
        assert payload['issues_1']=='<b>Inspection pending</b>' and payload['remarks_1']=='Measured 40 m3' and payload['status_1']=='blocked' and payload['token_1']=='test-token-1' and payload['value_1']=='45.5'
        checks.append('Closed dialog fields and signed-token slot included in form payload')
        target=first.locator('[data-execution-measurement]');target.focus();r=target.bounding_box();wheel_at(page,'#category-register',point=(r['x']+10,r['y']+10));assert target.input_value()=='45.5' and page.evaluate('scrollY')>0
        checks.append('Focused input wheel scrolls page without changing percentage')
        assert not errors, errors
        page.close()
        page,errors=load(browser,viewport={'width':390,'height':844});install(page,fixture(15),True)
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth');assert page.locator('#category-register').evaluate('e=>e.scrollHeight-e.clientHeight')<=2
        page.locator('[data-notes-open]').first.click();d=page.locator('dialog[open]');r=d.bounding_box();assert r['width']<=390 and r['height']<=844
        d.locator('[data-notes-cancel]').last.click();assert not errors,errors
        checks.append('Mobile horizontal containment and viewport-sized notes dialog')
        page.close();browser.close()
    for check in checks: print('PASS',check)
    print(f'{len(checks)} category UX browser checks passed.')

if __name__=='__main__':run()
