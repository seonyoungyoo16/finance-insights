"""Real browser integration with a controlled API boundary; no paid model calls."""
import asyncio,json
from pathlib import Path
from playwright.async_api import async_playwright

async def main():
    target=Path('qa');target.mkdir(exist_ok=True)
    calls=[]
    async with async_playwright() as p:
        browser=await p.chromium.launch(channel='msedge',headless=True)
        context=await browser.new_context(viewport={'width':1440,'height':1000},locale='ko-KR')
        async def api(route):
            request=route.request
            if request.method=='OPTIONS':
                return await route.fulfill(status=204,headers={'Access-Control-Allow-Origin':'*','Access-Control-Allow-Headers':'authorization,content-type','Access-Control-Allow-Methods':'POST,OPTIONS'})
            if request.url.endswith('/v1/connect'):
                return await route.fulfill(status=200 if request.headers.get('authorization')=='Bearer browser-test-code' else 401,headers={'Access-Control-Allow-Origin':'*'},json={'ok':True})
            row=json.loads(request.post_data);calls.append(row['url'])
            await asyncio.sleep(.1)
            await route.fulfill(status=200,headers={'Access-Control-Allow-Origin':'*'},json={'url':row['url'],'workState':'done','summary':'기관은 새 서비스의 시범 운영을 준비하고 있습니다. 도입 범위와 적용 시점은 추가 검토할 예정입니다.','summarySentenceCount':2,'summaryMethod':'test-boundary'})
        await context.route('https://finance-insights-api-sy16.onrender.com/**',api)
        page=await context.new_page();errors=[]
        page.on('pageerror',lambda error:errors.append(str(error)))
        await page.goto('http://127.0.0.1:8782/',wait_until='networkidle')
        await page.get_by_role('tab',name='전체 자료',exact=True).click()
        await page.locator('#material-state').select_option('pending')
        await page.wait_for_timeout(300)
        assert not calls,'Unauthenticated browsing started summaries'
        await page.locator('#summary-code').fill('wrong-test-code')
        await page.locator('#summary-connect-form [type=submit]').click()
        await page.get_by_text('연결 코드가 맞지 않습니다.',exact=False).wait_for()
        assert not calls
        await page.locator('#summary-code').fill('browser-test-code')
        await page.locator('#summary-connect-form [type=submit]').click()
        await page.wait_for_function("document.querySelectorAll('#finance-items .finance-summary').length===10",timeout=15000)
        assert len(calls)==10,(len(calls),calls)
        assert await page.locator('#finance-items article').count()==10
        urls=await page.locator('#finance-items article').evaluate_all('(els)=>els.map(e=>e.dataset.url)')
        await page.screenshot(path=str(target/'library-desktop.png'),full_page=True)
        # Read the completed summaries through the ready filter, then reload to verify IndexedDB.
        await page.locator('#material-state').select_option('ready')
        await page.reload(wait_until='networkidle')
        await page.get_by_role('tab',name='전체 자료',exact=True).click()
        await page.locator('#material-query').fill('기관은 새 서비스의 시범 운영')
        await page.wait_for_function("document.querySelector('.finance-count').textContent.includes('10건')")
        assert await page.locator('#finance-items .finance-summary').count()==10
        assert len(calls)==10,'Cache reuse made a new model request'
        await page.locator('#summary-disconnect').click()
        assert await page.evaluate("localStorage.getItem('finance-summary-code')") is None
        await page.locator('.finance-reset').click()
        await page.locator('#next-page').click()
        await page.wait_for_function("document.querySelector('#pagination-label').textContent.startsWith('2 /')")
        assert await page.locator('#finance-items article').count()==10
        await page.set_viewport_size({'width':390,'height':844})
        await page.screenshot(path=str(target/'library-mobile.png'),full_page=True)
        assert await page.evaluate('document.documentElement.scrollWidth<=innerWidth'),'Mobile horizontal overflow'
        assert not errors,errors
        await browser.close()
    result={'ok':True,'apiBoundary':'controlled responses, no paid calls','summaryRequests':len(calls),'pageSize':10,'connectionForm':True,'unauthenticatedCalls':0,'disconnectClearsCode':True,'indexedDBReuse':True,'desktop':1440,'mobile':390,'javascriptErrors':errors}
    (target/'browser-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=False))

asyncio.run(main())
