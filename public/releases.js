// Reads the newest release from GitHub. Release text is untrusted: it is only ever returned as
// plain strings, and the page shows them with textContent.
(function (root) {
  'use strict';
  var FRESH_MS = 10 * 60 * 1000;

  function validRepo(repo) { return typeof repo === 'string' && /^[\w-]+\/[\w.-]+$/.test(repo); }

  // "crowbar-cruiser-spoiler-3.mp4" is shown as "Spoiler 3".
  function videoName(file) {
    var words = file.replace(/\.mp4$/i, '').replace(/^crowbar-cruiser-/i, '').replace(/[-_.]+/g, ' ').trim().slice(0, 40);
    words = words.replace(/\b(\d+)s\b/, '($1 seconds)');
    return words.charAt(0).toUpperCase() + words.slice(1);
  }

  function parseRelease(json, repo) {
    if (!json || json.draft || json.prerelease || !Array.isArray(json.assets)) return null;
    var prefix = ('https://github.com/' + repo + '/releases/download/').toLowerCase();
    var ours = json.assets.filter(function (a) {
      return a && typeof a.name === 'string' && a.size > 0 &&
        typeof a.browser_download_url === 'string' &&
        a.browser_download_url.toLowerCase().indexOf(prefix) === 0;
    });
    var apk = ours.filter(function (a) { return /\.apk$/i.test(a.name); })[0];
    if (!apk) return null;
    var body = typeof json.body === 'string' ? json.body.slice(0, 4000) : '';
    var digest = /^sha256:([0-9a-f]{64})$/i.exec(apk.digest || '') ||
      /SHA-?256[^0-9a-f\n]{0,20}([0-9a-f]{64})(?![0-9a-f])/i.exec(body);
    var date = new Date(json.published_at || '');
    var two = function (n) { return (n < 10 ? '0' : '') + n; };
    return {
      version: String(json.tag_name || '').replace(/^v/i, '').slice(0, 20),
      date: isNaN(date) ? '' : two(date.getUTCDate()) + '/' + two(date.getUTCMonth() + 1) + '/' + date.getUTCFullYear(),
      size: Math.round(apk.size / 1e6) + ' MB',
      downloads: Number(apk.download_count) > 0 ? Math.floor(Number(apk.download_count)) : 0,
      videos: ours.filter(function (a) { return /\.mp4$/i.test(a.name); }).slice(0, 20).map(function (a) {
        return { name: videoName(a.name), size: Math.max(1, Math.round(a.size / 1e6)) + ' MB', url: a.browser_download_url };
      }),
      sha256: digest ? digest[1].toLowerCase() : '',
      notes: body.split(/\r?\n/).map(function (l) { return l.trim(); })
        .filter(function (l) { return l && !/SHA-?256/i.test(l); }),
      url: apk.browser_download_url
    };
  }

  // Answers {state: 'ok', release} | {state: 'none'} | {state: 'error'}.
  async function latest(opts) {
    var repo = opts.repo, storage = opts.storage, now = opts.now || Date.now;
    if (!validRepo(repo)) return { state: 'none' };
    var key = 'rr-release:' + repo, saved = null;
    try { saved = JSON.parse(storage.getItem(key)); } catch (e) { saved = null; }
    var answer = function (json) {
      var release = parseRelease(json, repo);
      return release ? { state: 'ok', release: release } : { state: 'none' };
    };
    var keep = function (entry) { try { storage.setItem(key, JSON.stringify(entry)); } catch (e) { /* private mode */ } };
    var fallback = function () { return saved && saved.json ? answer(saved.json) : { state: 'error' }; };

    if (saved && now() - saved.at < FRESH_MS) return answer(saved.json);
    if (saved && saved.until && now() < saved.until) return fallback(); // told to wait: do not ask again

    try {
      var res = await opts.fetch('https://api.github.com/repos/' + repo + '/releases/latest',
        { headers: { Accept: 'application/vnd.github+json' } });
      if (res.status === 404) { keep({ at: now(), json: null }); return { state: 'none' }; }
      if (res.status === 403 || res.status === 429) {
        var reset = Number(res.headers && res.headers.get('x-ratelimit-reset')) * 1000;
        keep({ at: 0, json: saved && saved.json, until: reset > now() ? reset : now() + FRESH_MS });
        return fallback();
      }
      if (!res.ok) return fallback();
      var json = await res.json();
      keep({ at: now(), json: json });
      return answer(json);
    } catch (e) {
      return fallback();
    }
  }

  var api = { latest: latest, parseRelease: parseRelease, validRepo: validRepo };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.RRReleases = api;
})(this);
