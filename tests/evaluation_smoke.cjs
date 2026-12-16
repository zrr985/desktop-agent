// Run against an isolated server with a temporary report directory.
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright-core');
const assert = require('node:assert/strict');

(async () => {
  const browser = await chromium.launch({channel: 'msedge', headless: true});
  try {
    const page = await browser.newPage({viewport: {width: 1280, height: 900}});
    page.setDefaultTimeout(5000);
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    const submitted = [];
    page.on('request', r => {
      if (r.method()==='POST' && r.url().endsWith('/api/evals')) submitted.push(r.postDataJSON());
    });
    await page.goto(process.env.BASE_URL);
    await page.fill('#question', '保留我的问题');
    await page.click('a[href="#evaluate"]');
    await page.waitForSelector('#suite-list button');
    await page.click('#run-eval');
    await page.waitForSelector('#case-list button[data-index="3"]');
    await page.click('#case-list button[data-index="3"]');
    assert.match(await page.innerText('#case-detail'), /nav_071_report.md#2/);
    await page.keyboard.press('Escape');
    await page.click('a[href="#evaluate"]');
    await page.click('[data-suite="reports"]');
    await page.click('#run-eval');
    await page.waitForSelector('#cost-confirm[open]');
    assert.match(await page.innerText('#cost-confirm'), /24/);
    await page.keyboard.press('Escape');
    assert.deepEqual(submitted.map(r=>r.mode), ['offline']);
    await page.click('a[href="#reports"]');
    await page.reload();
    await page.waitForSelector('#case-list button');
    await page.setViewportSize({width:390,height:844});
    for(const id of ['reports','evaluate','ask']){
      await page.click('a[href="#'+id+'"]');
      await page.waitForTimeout(140);
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
    }
    await page.fill('#question','保留我的问题');
    await page.click('a[href="#reports"]');
    await page.click('a[href="#ask"]');
    assert.equal(await page.inputValue('#question'),'保留我的问题');
    assert.deepEqual(errors,[]);
    console.log("PASS offline run, evidence, budget confirmation, reload, narrow layout and question state");
  } finally {await browser.close();}
})().catch(err=>{console.error(err); process.exitCode=1;});
