// Optional developer check: PLAYWRIGHT_MODULE can point to an external playwright-core install.
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright-core');
const assert = require('node:assert/strict');
const path = require('node:path');

(async () => {
  const browser = await chromium.launch({channel: 'msedge', headless: true});
  try {
    const page = await browser.newPage({viewport: {width: 1280, height: 1100}});
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(process.env.BASE_URL || 'http://127.0.0.1:8026/');
    await page.waitForFunction(() => !document.querySelector('#check-config').disabled);
    let modelRequests = 0;
    await page.route('**/ask', route => {modelRequests++; return route.abort();});
    await page.click('#preview');
    await page.waitForFunction(() => document.querySelector('#status').textContent.includes('预览完成'));
    assert.match(await page.locator('#tool-data').innerText(), /可整理\s+4/);
    assert.equal(modelRequests, 0);
    if (process.env.SCREENSHOT_PATH) await page.screenshot({path: path.resolve(process.env.SCREENSHOT_PATH), fullPage: true});
    console.log('PASS actual offline preview without model request');

    await page.route('**/model-status', route => route.fulfill({json: {configured: false, message: '缺少 DASHSCOPE_API_KEY'}}));
    await page.click('#check-config');
    await page.waitForFunction(() => document.querySelector('#model-status').dataset.state === 'missing');
    console.log('PASS missing configuration');
    await page.unroute('**/model-status');
    await page.route('**/model-status', route => route.fulfill({status: 500, json: {}}));
    await page.click('#check-config');
    await page.waitForFunction(() => document.querySelector('#model-status').dataset.state === 'unknown');
    console.log('PASS failed status check');
    await page.unroute('**/model-status');
    await page.route('**/model-status', route => route.fulfill({json: {configured: true, message: '模型配置已填写，实际连接情况需提问验证'}}));
    await page.click('#check-config');
    await page.waitForFunction(() => document.querySelector('#model-status').dataset.state === 'configured');
    console.log('PASS configuration recheck');

    await page.click('[data-question*="DOC-001"]');
    assert.match(await page.locator('#question').inputValue(), /DOC-001/);
    await page.unroute('**/ask');
    const chunk = {chunk_id: 'sample#1', text: '<script>unsafe()</script> 原文 81%'};
    await page.route('**/ask', route => route.fulfill({headers: {'X-Request-ID': 'smoke-success'}, json: {
      answer: '**81%**，依据 `sample#1`。<img src=x onerror="window.injected=true">',
      tool_results: [{evidence: [chunk]}, {evidence: [chunk]}],
    }}));
    await page.click('#send');
    await page.waitForFunction(() => document.querySelector('#status').textContent === '查询完成');
    assert.equal(await page.locator('#answer strong').innerText(), '81%');
    assert.equal(await page.locator('#answer code').innerText(), 'sample#1');
    assert.equal(await page.locator('#answer img').count(), 0);
    assert.equal(await page.locator('#sources details').count(), 1);
    assert.match(await page.locator('#request-info').innerText(), /smoke-success/);
    await page.locator('#sources summary').click();
    assert.match(await page.locator('#sources p').innerText(), /<script>/);
    assert.equal(await page.evaluate(() => window.injected), undefined);
    console.log('PASS formatted answer, literal HTML, evidence deduplication and request ID');

    await page.unroute('**/ask');
    await page.route('**/ask', route => route.fulfill({json: {answer: '文档大小为 19 字节。', tool_results: [{document_id: 'DOC-001', found: true, record: {filename: '实验记录.pdf', extension: '.pdf', size_bytes: 19}}]}}));
    await page.click('#send');
    await page.waitForFunction(() => document.querySelector('#tool-data').textContent.includes('19 字节'));
    console.log('PASS document metadata');

    await page.unroute('**/ask');
    await page.route('**/ask', route => route.fulfill({status: 502, headers: {'X-Request-ID': 'smoke-error'}, json: {detail: '模型服务请求失败'}}));
    const original = await page.locator('#question').inputValue();
    await page.click('#send');
    await page.waitForFunction(() => document.querySelector('#status').className === 'error');
    assert.match(await page.locator('#status').innerText(), /502/);
    assert.match(await page.locator('#request-info').innerText(), /smoke-error/);
    assert.equal(await page.locator('#question').inputValue(), original);
    assert.equal(await page.locator('#send').isEnabled(), true);
    assert.equal(await page.locator('#result').isVisible(), false);
    console.log('PASS failed query preserves question, hides stale result and restores controls');

    await page.setViewportSize({width: 390, height: 844});
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
    assert.deepEqual(errors, []);
    console.log('PASS mobile layout and no page errors');
  } finally {
    await browser.close();
  }
})().catch(error => {console.error(error); process.exitCode = 1;});
