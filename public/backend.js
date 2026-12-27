// Talks to the three database functions in the rr schema, and nothing else.
(function (root) {
  'use strict';

  // Only a publishable key or an "anon" token may be used. Anything stronger is refused here.
  function publicKey(key) {
    if (typeof key !== 'string') return false;
    if (/^sb_publishable_[\w-]+$/.test(key)) return true;
    var part = key.split('.')[1];
    if (!part) return false;
    try { return JSON.parse(atob(part.replace(/-/g, '+').replace(/_/g, '/'))).role === 'anon'; }
    catch (e) { return false; }
  }

  function configured(cfg) {
    return !!cfg && /^https:\/\/[a-z0-9-]+\.supabase\.co\/?$/.test(cfg.supabaseUrl || '') && publicKey(cfg.supabaseKey);
  }

  async function call(cfg, fn, args, fetcher) {
    var headers = { 'Content-Type': 'application/json', apikey: cfg.supabaseKey,
      'Accept-Profile': 'rr', 'Content-Profile': 'rr' };
    if (cfg.supabaseKey.indexOf('sb_') !== 0) headers.Authorization = 'Bearer ' + cfg.supabaseKey;
    try {
      var res = await fetcher(cfg.supabaseUrl.replace(/\/$/, '') + '/rest/v1/rpc/' + fn,
        { method: 'POST', headers: headers, body: JSON.stringify(args || {}) });
      var data = await res.json().catch(function () { return null; });
      if (res.ok) return { ok: true, data: data };
      return { ok: false, reason: data && data.message === 'rr_rate_limited' ? 'rate' : 'other' };
    } catch (e) {
      return { ok: false, reason: 'offline' };
    }
  }

  var api = { publicKey: publicKey, configured: configured, call: call };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.RRBackend = api;
})(this);
