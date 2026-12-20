// The launch-count endpoint: only fixed words from the site's own origin are stored.
import test from 'node:test';
import assert from 'node:assert/strict';
import { copyFileSync, mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { pathToFileURL, fileURLToPath } from 'node:url';

// The worker is an ES module in a .js file; load a .mjs copy so any Node version reads it as one.
const copy = join(mkdtempSync(join(tmpdir(), 'rh-worker-')), 'worker.mjs');
copyFileSync(fileURLToPath(new URL('../worker/badge-worker.js', import.meta.url)), copy);
const worker = (await import(pathToFileURL(copy).href)).default;

function post(body, origin = 'https://repohunter.dev') {
  return new Request('https://img.repohunter.dev/e', { method: 'POST', headers: { origin },
    body: typeof body === 'string' ? body : JSON.stringify(body) });
}
async function send(body, origin) {
  const points = [];
  const env = { EVENTS: { writeDataPoint: (p) => points.push(p) } };
  const res = await worker.fetch(post(body, origin), env, { waitUntil() {} });
  return { status: res.status, points };
}

test('stores an allowlisted event with page, creator code and detail', async () => {
  const r = await send({ e: 'check', p: '/start', v: 'fireship', d: 'GO' });
  assert.equal(r.status, 204);
  assert.deepEqual(r.points, [{ blobs: ['check', '/start', 'fireship', 'GO'], doubles: [1], indexes: ['check'] }]);
});

test('a report address is stored without the repository name', async () => {
  const r = await send({ e: 'view', p: '/r/ollama/ollama', v: '', d: '' });
  assert.equal(r.status, 204);
  assert.equal(r.points[0].blobs[1], '/r');
});

test('rejects free text, unknown events and other origins', async () => {
  for (const body of [
    { e: 'check', p: '/start', v: '', d: 'ollama/ollama' },
    { e: 'search', p: '/', v: '', d: '' },
    { e: 'view', p: '/start?q=secret', v: '', d: '' },
    { e: 'view', p: '/', v: 'someone@example.com', d: '' },
    { e: '__proto__', p: '/', v: '', d: '' },
    'not json',
  ]) {
    const r = await send(body);
    assert.equal(r.status, 400, JSON.stringify(body));
    assert.equal(r.points.length, 0);
  }
  const other = await send({ e: 'view', p: '/', v: '', d: '' }, 'https://evil.example');
  assert.equal(other.status, 403);
  assert.equal(other.points.length, 0);
});

test('works with no dataset bound, and other POSTs stay refused', async () => {
  const res = await worker.fetch(post({ e: 'view', p: '/', v: '', d: '' }), {}, { waitUntil() {} });
  assert.equal(res.status, 204);
  const bad = await worker.fetch(new Request('https://img.repohunter.dev/badge/a/b.svg', { method: 'POST' }), {}, { waitUntil() {} });
  assert.equal(bad.status, 405);
});
