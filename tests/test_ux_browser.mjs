// Regression for the compact header, 1-hop focus, bracket stepping and double-click blast radius.
// Opt-in like the other browser gates: set REPOHUNTER_TEST_URL (with a trailing slash) and
// REPOHUNTER_PLAYWRIGHT, run against a local explorer map of a repository with several files.
import test from 'node:test';
import assert from 'node:assert/strict';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const url = process.env.REPOHUNTER_TEST_URL;
const library = process.env.REPOHUNTER_PLAYWRIGHT;

async function open(chromium, viewport) {
  const browser = await chromium.launch({headless: true,
    executablePath: process.env.CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    args: ['--disable-background-networking']});
  const page = await browser.newPage({viewport});
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.route('**/*', r => new URL(r.request().url()).origin === new URL(url).origin
    ? r.continue() : r.abort());
  await page.goto(url);
  await page.waitForFunction(() => document.querySelector('#download')?.disabled === false);
  return {browser, page, errors};
}

const selectedId = page => page.locator('.file-row[aria-pressed="true"]').getAttribute('data-id');

test('the map starts above the fold on a laptop screen and the header stays compact',
  { skip: !url || !library }, async () => {
    assert.equal(new URL(url).hostname, '127.0.0.1');
    const { chromium } = await import(pathToFileURL(resolve(library)).href);
    const {browser, page, errors} = await open(chromium, {width: 1440, height: 900});
    try {
      const layout = await page.evaluate(() => {
        const map = document.querySelector('#map').getBoundingClientRect();
        return {top: map.top, visible: Math.min(innerHeight, map.bottom) - map.top,
          inBar: !!document.querySelector('.status-bar #scope-warning')
            && !!document.querySelector('.status-bar #gap-summary'),
          oldBanner: !!document.querySelector('.map-purpose'),
          sideScroll: document.documentElement.scrollWidth > innerWidth};
      });
      assert.ok(layout.visible >= 300,
        `only ${Math.round(layout.visible)}px of the map is above the fold (map top ${Math.round(layout.top)}px)`);
      assert.ok(layout.inBar, 'warning and gaps share one status bar');
      assert.equal(layout.oldBanner, false);
      assert.equal(layout.sideScroll, false);
      assert.ok((await page.locator('#scope-warning').innerText()).length > 20, 'warning text stays readable');
      // Option help is one line that follows focus, and the descriptions stay wired for assistive tech.
      await page.click('#map-options > summary'); // file and colour settings start closed
      await page.locator('#role').focus();
      assert.equal(await page.locator('#control-hint').innerText(),
        await page.locator('#role-help').evaluate(el => el.textContent));
      assert.equal(await page.locator('#role').getAttribute('aria-describedby'), 'role-help');
      const help = await page.locator('#role-help').boundingBox(); // visually hidden: kept in the DOM, 1px
      assert.ok(!help || (help.width <= 1 && help.height <= 1), 'static help paragraphs are no longer on screen');
      assert.deepEqual(errors, []);
    } finally {await browser.close();}
  });

test('inspector leads with a summary, 1-hop focus isolates neighbors, and stepping and double-click work',
  { skip: !url || !library }, async () => {
    const { chromium } = await import(pathToFileURL(resolve(library)).href);
    const {browser, page, errors} = await open(chromium, {width: 1440, height: 900});
    try {
      const evidence = await page.request.get(url + 'api/map.json').then(r => r.json());
      const target = evidence.nodes.find(n => n.id.endsWith('chat-engine.ts'))
        || evidence.nodes.find(n => evidence.edges.some(e => e.source === n.id || e.target === n.id));
      assert.ok(target, 'fixture needs a file with at least one connection');
      const neighbors = new Set([target.id]);
      for (const e of evidence.edges) {
        if (e.source === target.id) neighbors.add(e.target);
        if (e.target === target.id) neighbors.add(e.source);
      }
      await page.locator(`.file-row[data-id="${target.id}"]`).click();

      // Summary first, connections before the technical fingerprint, scope buttons below the inspector body.
      assert.match(await page.locator('#detail .summary').innerText(),
        /^Imported by \d+ files? · imports \d+ files? · (\d+ direct test files?|tests unknown)$/);
      const order = await page.evaluate(() => {
        const text = [...document.querySelectorAll('#detail h3, #detail dt')].map(el => el.textContent);
        const detail = document.querySelector('#detail').getBoundingClientRect();
        return {text, scopeTop: document.querySelector('.scope-tools').getBoundingClientRect().top,
          detailBottom: detail.bottom};
      });
      assert.ok(order.text.findIndex(t => t.startsWith('Direct importers')) >= 0);
      assert.ok(order.text.findIndex(t => t.startsWith('Direct importers')) < order.text.indexOf('Source fingerprint'));
      assert.ok(order.text.indexOf('Git XY') > order.text.findIndex(t => t.startsWith('Direct imports')));
      assert.ok(order.scopeTop >= order.detailBottom - 1, 'scope tools sit below the inspector body');

      // 1-hop focus: exactly the selection and its direct neighbors, restorable.
      const total = evidence.nodes.length;
      await page.locator('#focus-toggle').click();
      assert.equal(await page.locator('#focus-toggle').innerText(), 'Show whole map');
      assert.equal(await page.locator('#focus-toggle').getAttribute('aria-pressed'), 'true');
      assert.equal(await page.locator('#visible-count').innerText(), `${neighbors.size} files in view`);
      assert.equal(await page.locator('.file-row').count(), neighbors.size);
      await page.locator('#focus-toggle').click();
      assert.equal(await page.locator('#visible-count').innerText(), `${total} files in view`);
      assert.equal(await page.locator('#focus-toggle').innerText(), 'Focus 1-hop neighborhood');

      // [ and ] step through the visible files in list order and wrap.
      const ids = await page.locator('.file-row').evaluateAll(rows => rows.map(r => r.dataset.id));
      await page.locator(`.file-row[data-id="${ids[0]}"]`).click();
      await page.locator('#map').focus();
      await page.keyboard.press(']');
      assert.equal(await selectedId(page), ids[1]);
      await page.keyboard.press('[');
      assert.equal(await selectedId(page), ids[0]);
      await page.keyboard.press('[');
      assert.equal(await selectedId(page), ids.at(-1), 'stepping back from the first file wraps to the last');

      // B and double-click toggle the blast-radius view for the building under the pointer.
      await page.keyboard.press('b');
      assert.equal(await page.locator('#lens').inputValue(), 'blast');
      await page.keyboard.press('b');
      assert.equal(await page.locator('#lens').inputValue(), 'roles');
      const hit = await page.evaluate(() => {
        const top = projected[projected.length - 1]; // painted last, so never occluded
        const face = top.polygons[0], rect = document.querySelector('#map').getBoundingClientRect();
        return {id: top.node.id,
          x: rect.left + face.reduce((a, p) => a + p.x, 0) / face.length,
          y: rect.top + face.reduce((a, p) => a + p.y, 0) / face.length};
      });
      await page.mouse.dblclick(hit.x, hit.y);
      assert.equal(await selectedId(page), hit.id);
      assert.equal(await page.locator('#lens').inputValue(), 'blast');
      assert.deepEqual(errors, []);
    } finally {await browser.close();}
  });

test('improvement decisions and AI tasks follow the selected file and snapshot',
  { skip: !url || !library }, async () => {
    const {readFile} = await import('node:fs/promises');
    const {chromium} = await import(pathToFileURL(resolve(library)).href);
    const {browser, page, errors} = await open(chromium, {width: 390, height: 880});
    try {
      page.setDefaultTimeout(8000);
      const download = async selector => {
        const pending = page.waitForEvent('download');
        await page.click(selector);
        return readFile(await (await pending).path(), 'utf8');
      };
      await page.click('#more-menu > summary'); // Improvements sits in the header's More menu
      await page.click('#review-open');
      const first = await page.innerText('#review-path');
      assert.ok(first);
      assert.ok(await page.isDisabled('#plan-export'));
      await page.click('#plan-fix');
      const planned = await download('#plan-export');
      assert.ok(planned.includes(first) && planned.includes('## Planned'));
      await page.click('#diligence-open');
      assert.match(await page.innerText('#dd-report'), /LICENSE:5 · MIT/);
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      const brief = await download('#dd-save');
      assert.ok(brief.includes(first) && brief.includes('Planned') && brief.includes('Map digest'));
      assert.ok(brief.includes('resolved source-to-target references'));
      assert.ok(brief.includes('unresolved JS/TS import records'));
      assert.ok(brief.includes('distinct top-level names recorded outside the map'));
      assert.doesNotMatch(brief, /<script|<button/i);
      await page.keyboard.press('Escape');
      assert.ok(await page.isHidden('#diligence'));
      await page.click('#diligence-open');
      await page.locator('.dd-item button').first().click();
      assert.equal(await selectedId(page), first);
      await page.reload();
      await page.click('#more-menu > summary'); // Improvements sits in the header's More menu
      await page.click('#review-open');
      assert.match(await page.innerText('#review-count'), /1 planned/);
      await page.click('#plan-defer');
      assert.match(await page.innerText('#review-count'), /0 planned · 1 deferred/);
      await page.click('#plan-defer');
      assert.ok(await page.isDisabled('#plan-export'));
      await page.fill('#review-filter', 'no-such-path-383937');
      assert.equal(await page.locator('#suggestions button').count(), 0);
      await page.fill('#review-filter', '');
      await page.click('#review-map');
      assert.equal(await selectedId(page), first);
      assert.equal(await page.inputValue('#lens'), 'blast');
      await page.click('#file-task');
      await page.fill('#task-goal', 'Propose a regression test');
      for (const [key, heading] of [['build','Build Assignment'],['review','Review Assignment'],['explain','Owner Explanation']]) {
        await page.click('[data-assignment="' + key + '"]');
        const text = await page.inputValue('#task-text');
        assert.ok(text.includes(first) && text.includes(heading) && text.includes('Propose a regression test'));
        assert.equal(await download('#task-save'), text);
      }
      const scope = JSON.parse(await download('#task-scope'));
      assert.equal(scope.selected, first);
      assert.ok((await download('#review-export')).includes(scope.snapshot.head));
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      await page.goto(url + '?file=repohunter_explorer%2F__init__.py');
      await page.waitForSelector('#map[data-lens="blast"]');
      assert.equal(await selectedId(page), 'repohunter_explorer/__init__.py');
      assert.deepEqual(errors, []);
    } finally {await browser.close();}
  });

test('visual comparison distinguishes snapshot changes from working-tree status and resets',
  { skip: !url || !library }, async () => {
    const { chromium } = await import(pathToFileURL(resolve(library)).href);
    const {browser, page, errors} = await open(chromium, {width: 390, height: 844});
    try {
      const map = await page.request.get(url + 'api/map.json').then(r => r.json());
      const [changed, added] = map.nodes.filter(n => n.sha256);
      assert.ok(changed && added);
      changed.sha256 = changed.sha256 === 'a'.repeat(64) ? 'b'.repeat(64) : 'a'.repeat(64);
      map.nodes = map.nodes.filter(n => n !== added);
      map.nodes.push({id: '<b>removed</b>', sha256: 'f'.repeat(64)});
      const upload = data => page.locator('#compare-file').setInputFiles({
        name: 'earlier.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(data)),
      });
      await upload(map);
      await page.locator('.visual-diff').waitFor();
      assert.deepEqual((await page.locator('.diff-stats strong').allTextContents()).slice(0, 3),
        ['1', '1', '1']);
      assert.equal(await page.locator('.compare-list b').count(), 0);
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
      await page.getByRole('button', {name: 'Show changes on map'}).click();
      await page.locator('#map[data-lens="changes"]').waitFor();
      assert.equal(await selectedId(page), changed.id);
      await page.locator('#compare-clear').click();
      assert.equal(await page.locator('#lens').inputValue(), 'roles');
      assert.equal(await page.locator('#changes-option').evaluate(option => option.disabled), true);
      await upload(map);
      await page.locator('.visual-diff').waitFor();
      await upload({schema: 'repohunter.map.v1', nodes: [changed, changed]});
      await page.locator('.visual-diff').waitFor({state: 'detached'});
      assert.deepEqual(errors, []);
    } finally { await browser.close(); }
  });

test('the homepage and public explorer start with a usable release diff',
  { skip: !url || !library }, async () => {
    const { chromium } = await import(pathToFileURL(resolve(library)).href);
    const {browser, page, errors} = await open(chromium, {width: 390, height: 844});
    try {
      // Exercise the committed static site in isolation from the checkout server and analytics.
      const origin = new URL(url).origin;
      await page.route(origin + '/**', route => {
        const pathname = new URL(route.request().url()).pathname;
        if (!/^\/(explorer\/)?([a-z-]+\.(js|css)|api\/(map|baseline)\.json)?$/.test(pathname))
          return route.abort();
        return route.fulfill({path: resolve('site' + pathname + (pathname.endsWith('/') ? 'index.html' : ''))});
      });
      for (const path of ['/', '/explorer/']) {
        await page.goto(origin + path);
        await page.locator('#map[data-lens="changes"]').waitFor({timeout: 8000});
        // The homepage leads with the repo check, so its box is what must sit above the fold there;
        // the map follows it. The explorer page still opens on the map.
        assert.ok((await page.locator(path === '/' ? '#q' : '#map').boundingBox()).y < 700);
        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
        const file = page.locator(path === '/' ? '#selection' : '#detail code').first();
        const before = await file.innerText();
        await page.locator('#next-change').click();
        assert.notEqual(await file.innerText(), before);
        assert.match(await page.locator('#changed-count').innerText(), /^[1-9]\d* changed$/);
      }
      await page.click('#diligence-open');
      assert.ok(await page.isHidden('main'), 'mobile brief hides the map');
      await page.emulateMedia({media: 'print'});
      assert.ok(await page.isHidden('main'), 'PDF excludes the underlying diff');
      await page.emulateMedia({media: 'screen'});
      await page.click('#dd-back');
      await page.locator('#compare-clear').click();
      assert.ok(await page.locator('#release-diff').isHidden());
      // An explicit upload wins even if the built-in comparison arrives afterwards.
      const waiting = page.waitForRequest('**/api/baseline.json');
      let resume;
      const blocked = new Promise(resolve => { resume = resolve; });
      await page.route('**/api/baseline.json', async route => {
        await blocked;
        await route.fulfill({path: resolve('site/explorer/api/baseline.json')});
      });
      await page.reload({waitUntil: 'domcontentloaded'});
      await waiting;
      await page.locator('#compare-file').setInputFiles(resolve('site/explorer/api/map.json'));
      await page.getByText('0 differences', {exact: true}).waitFor();
      resume();
      await page.locator('#review-open:enabled').waitFor({state: 'attached'}); // inside the closed More menu
      assert.equal(await page.locator('#compare-count').innerText(), '0 differences');
      assert.ok(await page.locator('#release-diff').isHidden());
      assert.deepEqual(errors, []);
    } finally { await browser.close(); }
  });
