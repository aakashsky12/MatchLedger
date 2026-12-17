"""Run from repository root after npm run build. Needs Playwright, Chromium, reportlab."""
import os, tempfile, threading, time
from pathlib import Path

import uvicorn
from playwright.sync_api import sync_playwright
from reportlab.pdfgen.canvas import Canvas


def smoke(page, tmp):
    page.set_default_timeout(5500)
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('console', lambda m: print(m.text[:180]) if m.type == 'error' else None)
    def click(name):
        page.get_by_text(name, exact=True).first.click()
    def see(name):
        page.get_by_text(name, exact=True).first.wait_for()
    def check(name):
        page.wait_for_timeout(400)
        if os.getenv('CAPTURE'):
            page.screenshot(path=str(tmp.parent/(name+'.png')))
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), name
        if os.getenv('AXE'):
            page.add_script_tag(path=os.environ['AXE'])
            issues=page.evaluate("""async () => (await axe.run(document, {
              runOnly: {type:'tag',values:['wcag2a','wcag2aa','wcag21aa','wcag22aa']}
            })).violations.map(v=>[v.id,v.nodes[0].target,v.nodes[0].failureSummary])""")
            assert not issues, (name, issues)
        assert not errors, errors
        print(name, 'ok', flush=True)
    def login(email):
        page.fill('[name=email]', email)
        page.fill('[name=password]', 'example-pass-9876')
        page.locator('form button').first.click()
        see('Reconciliation overview')
    def files(*names):
        for i, name in enumerate(names):
            page.locator('input[type=file]').nth(i).set_input_files(name)
    page.goto('http://127.0.0.1:8318/')
    click('Simulate delivery of the remaining 10 →')
    see('All quantities match')
    check('landing')
    click('Get started')
    login('admin@example.org')
    check('setup')
    click('New import')
    files('orders.csv','receipts.csv','invoices.csv')
    click('Reconcile invoices')
    see('INV-1048')
    check('three')
    page.get_by_label('Search invoices').fill('1045')
    see('INV-1045')
    assert page.locator('tbody tr').count()==1
    page.locator('tbody input').first.check()
    with page.expect_download() as d:
        click('Export 1')
    assert len(d.value.path().read_text().splitlines())==3
    click('INV-1045')
    see('Review decision')
    assert page.locator('table').count()==2
    click('Reject')
    see('Enter a reason for this decision.')
    page.get_by_label('Reviewer comment').fill('Check packing slip')
    click('Reject')
    see('Check packing slip')
    check('review')
    click('Overview')
    see('Match breakdown')
    check('dashboard')
    click('Settings')
    page.fill('[name=price_tolerance_percent]','1.25')
    click('Save rules')
    see('Rules saved for future imports')
    page.fill('[name=email]', 'reviewer@example.org')
    page.fill('[name=password]', 'example-pass-9876')
    click('Create user')
    see('reviewer@example.org added')
    page.reload()
    see('Match rules')
    assert page.get_by_role('spinbutton').first.input_value()=='1.25'
    click('Add threshold')
    page.get_by_label('From ₹').fill('16000')
    page.get_by_label('Step 1').select_option(label='admin@example.org')
    page.get_by_label('Step 2').select_option(label='reviewer@example.org')
    click('Save approval rules')
    see('Approval rules saved')
    check('policy')
    click('Use dark theme')
    click('Upload')
    click('Combined CSV')
    files('sample.csv')
    click('Reconcile invoices')
    see('Possible duplicate')
    click('INV-1045')
    click('Approve')
    see('Enter a reason for this decision.')
    page.get_by_label('Reviewer comment').fill('Checked both copies')
    click('Approve')
    see('Checked both copies')
    see('1 of 2 steps approved')
    assert page.get_by_role('button',name='Approve',exact=True).is_disabled()
    click('Invoices')
    see('Awaiting second approval (1/2)')
    click('Vendors')
    click('Beacon Office')
    see('Invoice history')
    check('vendor')
    page.locator('nav a').filter(has_text='Notifications').click()
    see('My inbox')
    click('Mark as read')
    see('Read')
    click('Sign out')
    login('reviewer@example.org')
    page.locator('nav a').filter(has_text='Notifications').click()
    click('Review requested · INV-1045')
    see('Your turn to review')
    page.get_by_label('Reviewer comment').fill('Second reviewer confirmed')
    click('Approve')
    see('Approval complete')
    check('final-decision')
    click('Settings')
    see('Appearance')
    assert not page.get_by_role('spinbutton').count()
    click('Upload')
    assert not page.get_by_text('Combined CSV').count()
    for scanned in [False, True]:
        path=tmp/('scan.pdf' if scanned else 'invoice.pdf')
        c=Canvas(str(path))
        if scanned:
            from PIL import Image, ImageDraw, ImageFont
            im=Image.new('RGB',(1200,360),'white')
            ImageDraw.Draw(im).text((25,50),'Invoice number 123456   Total 50200',font=ImageFont.truetype('DejaVuSans.ttf',48),fill='black')
            c.drawInlineImage(im,20,400,550,165)
        else:
            c.drawString(50,700,'Vendor: Beacon Office')
            c.drawString(50,670,'Invoice number: 123456')
            c.drawString(50,640,'Date: 2026-12-17')
            c.drawString(50,610,'Desk Lamp 2 500 1000')
            c.drawString(50,580,'GST: 180')
            c.drawString(50,550,'Grand Total: 1180')
        c.save()
        files(path)
        see(path.name)
        click('Extract text')
        page.get_by_text('Review extracted text').wait_for(timeout=65000)
        page.locator('[name=Vendor]').wait_for(timeout=105000)
        assert '123456' in page.locator('textarea').input_value()
        if os.getenv('ML_LOCAL_AI'):
            see('Local AI + source checks')
        else:
            see('Label suggestions only')
        if not scanned:
            assert page.get_by_label('Amount (₹)',exact=True).input_value()=='1000'
            click('Add item')
            page.get_by_label('Remove item 2').click()
            page.set_viewport_size({'width':390,'height':844})
            check('mobile-draft')
            page.set_viewport_size({'width':1440,'height':960})
        page.fill('[name=Vendor]','Corrected')
        with page.expect_download() as d:
            click('Download reviewed fields')
        assert 'Corrected' in d.value.path().read_text()
        check('ocr' if scanned else 'pdf')
    click('Overview')
    see('Match breakdown')
    check('dark')
    for width in (1024,390):
        page.set_viewport_size({'width':width,'height':850})
        check('overview'+str(width))
    page.get_by_label('Open navigation').click()
    click('Invoices')
    see('INV-1048')
    check('mobile-list')
    click('INV-1048')
    see('Review decision')
    click('Explain this discrepancy')
    page.get_by_text('The supplier billed for 500 units',exact=False).wait_for()
    check('mobile-detail')

    page.set_viewport_size({'width':1440,'height':960})
    click('Sign out')
    login('admin@example.org')
    for filename, expected in [
        ('demo/phase5-first.csv', 'INV-LAP-CORRECT'),
        ('demo/phase5-second.csv', 'INV-LAP-SPLIT-B'),
    ]:
        click('Upload')
        click('Combined CSV')
        files(filename)
        click('Reconcile invoices')
        see(expected)
    click('INV-LAP-SPLIT-B')
    see('Combined billing exceeds supply')
    assert page.get_by_role('button', name='Approve', exact=True).is_disabled()
    check('combined-billing')
    click('Record a later delivery')
    page.get_by_label('Goods receipt reference').fill('GR-LAP-BROWSER')
    page.get_by_label('Total units received').fill('100')
    click('Save delivery')
    see('Delivery recorded. Matching updated.')
    see('Originally recorded as 90')
    check('later-delivery')
    click('Invoices')
    page.get_by_label('Filter batch').select_option('')
    click('INV-LAP-CORRECT')
    click('Replace with a corrected bill')
    page.get_by_label('Corrected quantity').fill('90')
    page.get_by_label('Reason for correction').fill('Supplier billed only the units delivered')
    click('Save corrected bill')
    see('Corrected bill')
    check('corrected-bill')
    click('Open original bill →')
    see('Bill replaced')
    assert page.get_by_role('button', name='Approve', exact=True).is_disabled()
    check('original-bill')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        os.environ['LEDGER_DB']=tmp+'/test.sqlite3'
        for key in ('DATABASE_URL','POSTGRES_HOST'):
            os.environ.pop(key,None)
        if os.getenv('ML_TEST_POSTGRES'):
            os.environ['DATABASE_URL']=os.environ['ML_TEST_POSTGRES']
        server=uvicorn.Server(uvicorn.Config('main:app',port=8318,log_level='error'))
        worker=threading.Thread(target=server.run,daemon=True)
        worker.start()
        for _ in range(100):
            if server.started: break
            time.sleep(.05)
        assert server.started
        browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM'))
        page=browser.new_page(viewport={'width':1440,'height':960})
        try:
            smoke(page,Path(tmp))
        except Exception:
            print(page.locator('body').inner_text()[:800])
            raise
        finally:
            browser.close()
            server.should_exit=True
            worker.join(3)
