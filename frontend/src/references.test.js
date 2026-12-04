import assert from 'node:assert/strict';
import test from 'node:test';
import { messageReferences, pdfHref } from './references.js';

test('a source link opens the original PDF on the cited page', () => {
  assert.equal(pdfHref('abc-123', 7), '/api/documents/abc-123/file#page=7');
});

test('a library link and an invalid page omit the page fragment', () => {
  assert.equal(pdfHref('abc-123'), '/api/documents/abc-123/file');
  assert.equal(pdfHref('abc-123', -1), '/api/documents/abc-123/file');
});

test('the PDF identifier remains one URL path segment', () => {
  assert.equal(pdfHref('abc/def', 2), '/api/documents/abc%2Fdef/file#page=2');
});

test('closest passages are labelled separately from answer citations', () => {
  const passage = { number: 1, page: 2 };
  assert.deepEqual(messageReferences({ citations: [], closestPassages: [passage] }),
    { title: 'Closest passages', items: [passage] });
  assert.deepEqual(messageReferences({ citations: [passage] }),
    { title: 'Sources', items: [passage] });
});

