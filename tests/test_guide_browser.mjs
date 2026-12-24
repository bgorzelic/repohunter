// Regression for the repository-specific guide and understandable controls.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdir } from 'node:fs/promises';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const url = process.env.REPOHUNTER_TEST_URL;
const library = process.env.REPOHUNTER_PLAYWRIGHT;

test('guide explains the loaded repo, stays visible and restores the user context',
  { skip: !url || !library }, async () => {
    assert.equal(new URL(url).hostname, '127.0.0.1');
    const { chromium } = await import(pathToFileURL(resolve(library)).href);
    const browser = await chromium.launch({headless: true,
      executablePath: process.env.CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
      args: ['--disable-background-networking']});
    try {
      const page = await browser.newPage({viewport: {width: 1440, height: 1000}});
      const errors = [];
      page.on('pageerror', e => errors.push(e.message));
      await page.route('**/*', r => new URL(r.request().url()).origin === new URL(url).origin
        ? r.continue() : r.abort());
      await page.goto(url);
      await page.waitForFunction(() => document.querySelector('#download')?.disabled === false);
      const repository = await page.locator('#repo-name').innerText();
      await page.locator('#search').fill('intelligence/src');
      const before = await page.evaluate(() => ({selected, filter, role, lens}));
      await page.locator('#tour').click();
      assert.ok((await page.locator('#tour-title').innerText()).includes(repository),
        'guide must identify the loaded repository, not hardcoded RepoHunter targets');
      assert.equal(await page.locator('#tour-title').evaluate(el => el === document.activeElement), true);
      assert.equal(await page.locator('#tour').getAttribute('aria-expanded'), 'true');
      const bounds = await page.locator('#tour-panel').boundingBox();
      assert.ok(bounds.y >= 0 && bounds.y < 1000, 'opened guide must be in the viewport');
      await page.locator('#tour-next').click();
      const second = await page.locator('#tour-title').innerText();
      assert.notEqual(second, repository);
      await page.locator('#tour-prev').click();
      assert.ok((await page.locator('#tour-title').innerText()).includes(repository));
      for (let i = 0; i < 10 && await page.locator('#tour-panel').isVisible(); i++)
        await page.locator('#tour-next').click();
      assert.equal(await page.locator('#tour-panel').isVisible(), false, 'guide must finish');
      assert.deepEqual(await page.evaluate(() => ({selected, filter, role, lens})), before);
      assert.equal(await page.locator('#tour').evaluate(el => el === document.activeElement), true);
      await page.click('#map-options > summary'); // file and colour settings start closed
      for (const id of ['role', 'lens', 'connections', 'large-untested']) {
        const help = await page.locator('#' + id).getAttribute('aria-describedby');
        assert.ok(help, id + ' needs a linked explanation');
        assert.ok(await page.locator('#' + help).isVisible());
      }
      const controls = await page.evaluate(() => ['role', 'lens', 'connections'].map(id =>
        document.getElementById(id).getBoundingClientRect().top));
      assert.ok(Math.max(...controls) - Math.min(...controls) < 4,
        'desktop controls must share a row, not leave a large blank column');
      assert.equal(await page.locator('#technical-evidence').getAttribute('open'), null);
      await page.click('#map-options > summary');
      await page.setViewportSize({width: 390, height: 844});
      assert.equal(await page.locator('#map-options').getAttribute('open'), null);
      assert.ok(await page.locator('#tour').isVisible(), 'guide must be available outside collapsed options');
      await page.locator('#tour').click();
      await page.keyboard.press('Escape');
      assert.equal(await page.locator('#tour-panel').isVisible(), false);
      assert.equal(await page.locator('#tour').evaluate(el => el === document.activeElement), true);
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
      const out = process.env.REPOHUNTER_SCREENSHOTS;
      if (out) {
        await mkdir(out, {recursive: true});
        await page.locator('#tour').click();
        await page.screenshot({path: resolve(out, 'guide-mobile.png'), fullPage: true});
        await page.setViewportSize({width: 1440, height: 1000});
        await page.locator('#tour-title').scrollIntoViewIfNeeded();
        await page.screenshot({path: resolve(out, 'guide-desktop.png'), fullPage: true});
      }
      assert.deepEqual(errors, []);
    } finally { await browser.close(); }
  });

test('guide handles an empty snapshot without inventing source targets',
  { skip: !url || !library }, async () => {
    const {chromium} = await import(pathToFileURL(resolve(library)).href);
    const browser = await chromium.launch({headless: true,
      executablePath: process.env.CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'});
    try {
      const page = await browser.newPage();
      await page.route('**/*', async r => {
        if (new URL(r.request().url()).origin !== new URL(url).origin) return r.abort();
        if (new URL(r.request().url()).pathname === '/api/map.json') {
          const response = await r.fetch();
          const graph = await response.json();
          Object.assign(graph, {repository: 'empty-example', nodes: [], edges: [], agent_scopes: {}});
          return r.fulfill({response, json: graph});
        }
        return r.continue();
      });
      await page.goto(url);
      await page.waitForFunction(() => document.querySelector('#download')?.disabled === false);
      await page.locator('#tour').click();
      assert.ok((await page.locator('#tour-title').innerText()).includes('empty-example'));
      await page.locator('#tour-next').click();
      assert.ok((await page.locator('#tour-copy').innerText()).includes('not inspected'));
      await page.locator('#tour-next').click();
      assert.equal(await page.locator('#tour-panel').isVisible(), false);
    } finally {await browser.close();}
  });
