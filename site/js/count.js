// The site's counts (design/v0/v0.9.5.md): one hit per page view, naming the page's path and the page it came from,
// and one per click on a dataset's Download, naming the dataset and its version. The deployment's counter files them
// with stevenpenza.com's shared visits module: daily totals, and each browser once a day as a unique visitor by a
// salted hash it keeps under two days. Every browser is counted the same way, whatever Do Not Track or Global Privacy
// Control says, since nothing here follows anyone. The page sets no cookie and stores nothing. The request goes to the
// page's own origin, so the owner's spz_owner cookie, if this browser has one, goes with it and the owner isn't
// counted. Nothing is sent when the build hasn't turned counting on (config.json's count). viewHit is pure and tested
// by count.test.mjs; the sending is tested in the browser.

/**
 * Return the hit for a view of the page at path, reached from referrer ('' when none): what the counter files it under. Tested by count.test.mjs.
 */
export function viewHit(path, referrer) {
  return { kind: 'view', path, ref: referrer || '' };
}

/**
 * Send one hit to /api/hit on this origin, without waiting and without failing the page; same-origin, so the browser's own cookies for this site go with it. Tested in the browser by test_browser.py::test_counts_views_and_downloads.
 */
function send(hit) {
  fetch('/api/hit', { method: 'POST', keepalive: true, credentials: 'same-origin',
    headers: { 'content-type': 'application/json' }, body: JSON.stringify(hit) }).catch(() => {});
}

/**
 * Count this page's view, and every click on a Download link marked with its dataset and version, when the build turns counting on. Tested in the browser by test_browser.py::test_counts_views_and_downloads.
 */
async function init() {
  let cfg = {};
  try { cfg = await (await fetch('config.json')).json(); } catch { cfg = {}; }
  if (!cfg.count) return;
  if (document.body.dataset.page) send(viewHit(location.pathname, document.referrer));
  document.addEventListener('click', (e) => {
    const a = e.target.closest?.('a[data-count-dataset]');
    if (a) send({ kind: 'download', dataset: a.dataset.countDataset, version: a.dataset.countVersion });
  });
}

if (typeof document !== 'undefined') init();
