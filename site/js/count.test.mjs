// Tests for the site's counts in the page. Run: node --test site/js/*.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { viewHit } from './count.js';
import { versionKind } from './versions.js';

// That the counter files these as views is tested beside it, in sos-site's infra/test/forge-agrees.test.mjs.
test('a view names its path and the page it came from, and every browser sends it alike', () => {
  assert.deepEqual(viewHit('/', ''), { kind: 'view', path: '/', ref: '' });
  assert.deepEqual(viewHit('/simulator.html', 'https://sos.stevenpenza.com/'),
    { kind: 'view', path: '/simulator.html', ref: 'https://sos.stevenpenza.com/' });
  assert.deepEqual(viewHit('/', undefined), { kind: 'view', path: '/', ref: '' });
});

// That these are the kinds the counter knows is tested beside the counter, in sos-site's infra/test (design/v0/v0.9.0.md).
test('a download\'s version is standard, another length or SOS labels', () => {
  const d = { lengths: [{ seconds: 20, default: true }, { seconds: 40, default: false }] };
  assert.equal(versionKind({ style: 'painted', length: d.lengths[0] }), 'standard');
  assert.equal(versionKind({ style: 'painted', length: d.lengths[1] }), 'length');
  assert.equal(versionKind({ style: 'labels', length: d.lengths[0] }), 'labels');
  assert.equal(versionKind({ style: 'painted', length: null }), 'standard');
});
