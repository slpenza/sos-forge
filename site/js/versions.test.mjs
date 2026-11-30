// Tests for choosing a dataset version. Run: node --test site/js/*.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { STYLES, defaultStyle, labelsShown, lengthOption, pickVersion, simulatorHref } from './versions.js';

const file = (n) => ({ label: n, url: `https://example.com/${n}` });
const D = {
  slug: 'gr', preview: 'datasets/gr/preview.mp4', labels: 'datasets/gr/labels.txt', downloads: [file('gr_4k.zip'), file('gr_4k_h264.zip')],
  lengths: [
    { seconds: 40, default: true, downloads: [file('gr_4k.zip'), file('gr_4k_h264.zip')], labels: file('gr_labels_4k.zip'),
      previews: { painted: { video: 'datasets/gr/preview.mp4', labels: 'datasets/gr/labels.txt' },
        labels: { video: 'datasets/gr/labels/preview.mp4', labels: 'datasets/gr/labels/labels.txt' } } },
    { seconds: 101, default: false, downloads: [file('gr_101s_4k.zip')], labels: file('gr_101s_labels_4k.zip'),
      previews: { painted: { video: 'datasets/gr/101s/preview.mp4', labels: 'datasets/gr/101s/labels.txt' },
        labels: { video: 'datasets/gr/101s_labels/preview.mp4', labels: 'datasets/gr/101s_labels/labels.txt' } } },
  ],
};

test('the default version is the default length in SOS labels, and painted text is the choice', () => {
  const v = pickVersion(D);
  assert.equal(v.length.seconds, 40);
  assert.equal(v.style, 'labels');
  assert.equal(v.video, 'datasets/gr/labels/preview.mp4');
  assert.deepEqual(v.downloads.map((x) => x.label), ['gr_labels_4k.zip']);
  assert.ok(v.isDefault);
  assert.equal(simulatorHref('gr', v), 'simulator.html?d=gr');
  const p = pickVersion(D, 40, 'painted');
  assert.equal(p.style, 'painted');
  assert.equal(p.video, 'datasets/gr/preview.mp4');
  assert.deepEqual(p.downloads.map((x) => x.label), ['gr_4k.zip', 'gr_4k_h264.zip']);
  assert.ok(!p.isDefault);
  assert.equal(simulatorHref('gr', p), 'simulator.html?d=gr&text=painted');
  assert.deepEqual(STYLES.map((x) => x.value), ['labels', 'painted'], 'the picker lists the default first');
  assert.equal(defaultStyle(D.lengths[0]), 'labels');
  assert.equal(defaultStyle({ seconds: 40 }), 'painted');
  assert.equal(defaultStyle(null), 'painted');
});

test('a length and style pick their own preview, labels, download and link; seconds may be a string', () => {
  const v = pickVersion(D, '101', 'labels');
  assert.equal(v.video, 'datasets/gr/101s_labels/preview.mp4');
  assert.equal(v.labels, 'datasets/gr/101s_labels/labels.txt');
  assert.deepEqual(v.downloads.map((x) => x.label), ['gr_101s_labels_4k.zip']);
  assert.ok(!v.isDefault);
  assert.equal(simulatorHref('gr', v), 'simulator.html?d=gr&s=101');
  assert.equal(simulatorHref('gr', pickVersion(D, '101', 'painted')), 'simulator.html?d=gr&s=101&text=painted');
});

test('unknown lengths and styles fall back to the default; a dataset without lengths uses its own preview', () => {
  const v = pickVersion(D, 7, 'neon');
  assert.equal(v.length.seconds, 40);
  assert.equal(v.style, 'labels');
  const unlabelled = { ...D, lengths: [{ ...D.lengths[0], labels: null }] };
  assert.equal(pickVersion(unlabelled).style, 'painted', 'painted where a length has no labels');
  assert.equal(pickVersion(unlabelled, 40, 'labels').style, 'painted');
  const still = { slug: 's', preview: 'datasets/s/preview.jpg', labels: null, downloads: [file('s_4k.zip')] };
  const w = pickVersion(still, 101, 'labels');
  assert.equal(w.length, null);
  assert.equal(w.style, 'painted');
  assert.equal(w.video, 'datasets/s/preview.jpg');
  assert.deepEqual(w.downloads.map((x) => x.label), ['s_4k.zip']);
  assert.equal(simulatorHref('s', w), 'simulator.html?d=s');
});

test('length options show the pace when the dataset has a step', () => {
  assert.equal(lengthOption(101, { unit: 'year', count: 202 }), '1 min 41 s · 0.5 s/year');
  assert.equal(lengthOption(36, null), '36 s');
});

test('labels show as the picked text says, and as the playlist says when there is no choice', () => {
  assert.equal(labelsShown(pickVersion(D)), true);
  assert.equal(labelsShown(pickVersion(D, 40, 'painted')), false);
  const only = { ...D, lengths: D.lengths.map(({ labels, previews, ...l }) => ({ ...l, previews: { painted: previews.painted } })) };
  assert.equal(labelsShown(pickVersion(only)), undefined, 'a dataset with one text style leaves it to labelvisible');
  assert.equal(labelsShown(pickVersion({ slug: 'x', preview: 'p.mp4', downloads: [] })), undefined);
});
