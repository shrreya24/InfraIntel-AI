import assert from 'node:assert/strict';
import test from 'node:test';
import { createApi } from './api.js';

test('hosted request sends bearer to configured API with no cookies', async (t) => {
  const fetch = t.mock.method(globalThis, 'fetch', async () => Response.json([]));
  assert.deepEqual(await createApi('https://example.onrender.com', 'test-session')('/documents'), []);
  const [url, options] = fetch.mock.calls[0].arguments;
  assert.equal(url, 'https://example.onrender.com/api/documents');
  assert.equal(options.headers.get('Authorization'), 'Bearer test-session');
  assert.equal(options.credentials, 'omit');
  assert.equal(options.cache, 'no-store');
});

test('an expired hosted session clears the caller state', async (t) => {
  t.mock.method(globalThis, 'fetch', async () => Response.json({ detail: 'Sign in again.' }, { status: 401 }));
  const clear = t.mock.fn();
  await assert.rejects(createApi('https://example.onrender.com', 'test-session', clear)('/documents'), /Sign in again/);
  assert.equal(clear.mock.callCount(), 1);
});

test('local JSON and protected PDF requests use their normal response types', async (t) => {
  const fetch = t.mock.method(globalThis, 'fetch', async (url) =>
    url === '/api/documents'
      ? Response.json([])
      : new Response('%PDF-example', { headers: { 'Content-Type': 'application/pdf' } }));
  assert.deepEqual(await createApi('')('/documents'), []);
  assert.equal(fetch.mock.calls[0].arguments[1].headers.get('Authorization'), null);
  const file = await createApi('https://example.onrender.com', 'test-session')('/documents/test/file', {}, { blob: true });
  assert.equal(file.type, 'application/pdf');
  assert.equal(await file.text(), '%PDF-example');
});
