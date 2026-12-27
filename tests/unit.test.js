// node --test tests/unit.test.js      RR_SITE points it at a copy of the site (used by mutants.py)
'use strict';
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const site = process.env.RR_SITE || path.join(__dirname, '..');
const pub = (f) => path.join(site, 'public', f);
const read = (f) => fs.readFileSync(path.join(site, f), 'utf8');
const sample = (n) => JSON.parse(fs.readFileSync(path.join(__dirname, 'samples', 'release-' + n + '.json'), 'utf8'));
const R = require(pub('releases.js'));
const B = require(pub('backend.js'));
const REPO = 'sample-owner/sample-repo';

const memory = () => { const m = {}; return { getItem: (k) => m[k] ?? null, setItem: (k, v) => { m[k] = v; } }; };
const reply = (status, body, headers = {}) => ({ status, ok: status < 300, json: async () => body, headers: { get: (h) => headers[h] ?? null } });
const fake = (...replies) => { const f = async () => { f.calls++; const r = replies.shift(); if (r instanceof Error) throw r; return r; }; f.calls = 0; return f; };
const offline = () => new TypeError('Failed to fetch');
const limited = (h) => reply(403, sample('rate-limited').body, h);

test('a normal release is read', () => {
  const r = R.parseRelease(sample('normal'), REPO);
  assert.deepStrictEqual([r.version, r.date, r.size, r.sha256], ['9.8.7', '03/02/2027', '117 MB', '1'.repeat(64)]);
  assert.deepStrictEqual(r.notes, ['## Sample notes', '- A sample change', '- Another one']);
  assert.match(r.url, /^https:\/\/github\.com\/sample-owner\/sample-repo\/releases\/download\//);
});

test('the downloads are counted and the videos listed', () => {
  const r = R.parseRelease(sample('normal'), REPO);
  assert.strictEqual(r.downloads, 1234);
  assert.deepStrictEqual(r.videos.map((v) => [v.name, v.size]), [['Promo (60 seconds)', '41 MB'], ['Spoiler 3', '9 MB']]);
});

test('only videos from this repository are listed, and a nonsense count is nought', () => {
  const r = R.parseRelease(sample('hostile'), REPO);
  assert.strictEqual(r.videos.length, 1);
  assert.match(r.videos[0].url, /^https:\/\/github\.com\/sample-owner\/sample-repo\//);
  assert.strictEqual(r.downloads, 0);
});

test('the old name is only in the note for people who have the old copy', () => {
  for (const f of ['public/app.js', 'public/releases.js', 'public/config.js', 'public/style.css', 'README.md', 'tools/release.ps1'])
    assert.doesNotMatch(read(f), /redline[ _-]?riot/i, f);
  assert.strictEqual((read('public/index.html').match(/redline riot/gi) || []).length, 1);
});

test('only an APK from this repository on GitHub is offered', () => {
  const r = R.parseRelease(sample('hostile'), REPO);
  assert.strictEqual(r.url, 'https://github.com/sample-owner/sample-repo/releases/download/v1.0/CrowbarCruiser-1.0.apk');
  assert.strictEqual(r.sha256, '');
  const bad = sample('hostile');
  bad.assets = bad.assets.slice(0, 2);
  assert.strictEqual(R.parseRelease(bad, REPO), null);
});

test('drafts, pre-releases and releases without an APK are not offered', () => {
  assert.strictEqual(R.parseRelease({ ...sample('normal'), draft: true }, REPO), null);
  assert.strictEqual(R.parseRelease({ ...sample('normal'), prerelease: true }, REPO), null);
  assert.strictEqual(R.parseRelease({ ...sample('normal'), assets: [] }, REPO), null);
});

test('no repository set: nothing is asked', async () => {
  const f = fake();
  assert.deepStrictEqual(await R.latest({ repo: '', fetch: f, storage: memory() }), { state: 'none' });
  assert.strictEqual(f.calls, 0);
});

test('no release, rate limited and offline', async () => {
  const ask = (r) => R.latest({ repo: REPO, fetch: fake(r), storage: memory() });
  assert.strictEqual((await ask(reply(404, sample('no-release').body))).state, 'none');
  assert.strictEqual((await ask(limited())).state, 'error');
  assert.strictEqual((await ask(offline())).state, 'error');
  assert.strictEqual((await ask(reply(500, {}))).state, 'error');
});

test('the answer is kept for ten minutes, and the last good one is used when asking fails', async () => {
  const storage = memory();
  let now = 1_000_000;
  const f = fake(reply(200, sample('normal')), offline(), limited());
  const ask = () => R.latest({ repo: REPO, fetch: f, storage, now: () => now });
  await ask(); now += 9 * 60e3; await ask();
  assert.strictEqual(f.calls, 1, 'asked again too soon');
  now += 2 * 60e3;
  assert.strictEqual((await ask()).release.version, '9.8.7', 'lost the release when offline');
  assert.strictEqual((await ask()).release.version, '9.8.7', 'lost the release when rate limited');
});

test('after being rate limited it waits for the time GitHub gives', async () => {
  const storage = memory();
  let now = 1_000_000;
  const f = fake(limited({ 'x-ratelimit-reset': String((now + 30 * 60e3) / 1000) }), reply(200, sample('normal')));
  const ask = () => R.latest({ repo: REPO, fetch: f, storage, now: () => now });
  await ask(); now += 20 * 60e3; await ask();
  assert.strictEqual(f.calls, 1);
  now += 11 * 60e3;
  assert.strictEqual((await ask()).state, 'ok');
});

const jwt = (role) => 'x.' + Buffer.from(JSON.stringify({ role })).toString('base64url') + '.y';

test('a secret key is never accepted', () => {
  assert.ok(B.publicKey('sb_publishable_sample'));
  assert.ok(B.publicKey(jwt('anon')));
  for (const k of ['sb_secret_sample', jwt('service_role'), '', 'anything']) assert.ok(!B.publicKey(k), k);
  assert.ok(!B.configured({ supabaseUrl: '', supabaseKey: '' }));
  assert.ok(!B.configured({ supabaseUrl: 'https://evil.example', supabaseKey: 'sb_publishable_sample' }));
});

test('calls go to the rr schema', async () => {
  let seen;
  await B.call({ supabaseUrl: 'https://abc.supabase.co/', supabaseKey: 'sb_publishable_sample' }, 'vote', { p_idea: 'x' },
    async (url, o) => { seen = { url, ...o }; return reply(200, 1); });
  assert.strictEqual(seen.url, 'https://abc.supabase.co/rest/v1/rpc/vote');
  assert.strictEqual(seen.headers['Content-Profile'], 'rr');
  assert.strictEqual(seen.headers['Accept-Profile'], 'rr');
  assert.strictEqual(seen.headers.Authorization, undefined);
});

// ---- The SQL, read as text. This does not run it: run_rules_test.py does that. ----
const code = (f) => read(f).replace(/--.*$/gm, '');
const migration = () => code('supabase/migrations/0001_rr.sql') + code('supabase/migrations/0002_visitors.sql');

test('the migration names nothing outside the rr schema', () => {
  const sql = migration();
  assert.doesNotMatch(sql, /\bpublic\.\w/i);
  const made = [...sql.matchAll(/\b(?:create|alter)\s+(?:or replace\s+)?(?:table|function|view|sequence|type|index|trigger)\s+([\w.]+)/gi)];
  assert.ok(made.length >= 12);
  for (const m of made) assert.match(m[1], /^rr\./, m[0]);
  for (const m of sql.matchAll(/\b(?:grant|revoke)\b[^;]*;/gi)) assert.match(m[0], /\b(schema rr\b|function rr\.|on rr\.)/i, m[0]);
  assert.doesNotMatch(sql, /alter default privileges|create extension/i);
});

test('the rollback names every object the migration makes, only those, and never cascades', () => {
  const undo = code('supabase/rollback/rollback_rr.sql');
  const made = [...migration().matchAll(/create (table|function|schema) ([\w.]+)/gi)].map((m) => (m[1] + ' ' + m[2]).toLowerCase()).sort();
  const gone = [...undo.matchAll(/drop (table|function|schema) if exists ([\w.]+)/gi)].map((m) => (m[1] + ' ' + m[2]).toLowerCase()).sort();
  assert.deepStrictEqual(gone, made);
  assert.doesNotMatch(undo, /cascade/i);
  assert.strictEqual((undo.match(/\bdrop\b/gi) || []).length, made.length);
});

// ---- The published folder ----
const files = () => fs.readdirSync(path.join(site, 'public'), { recursive: true })
  .map((f) => pub(String(f))).filter((f) => fs.statSync(f).isFile());

test('the whole site is under 5 MB', () => {
  const total = files().filter((f) => !/[\\/]video[\\/]/.test(f)).reduce((n, f) => n + fs.statSync(f).size, 0);
  assert.ok(total < 5 * 1024 * 1024, total + ' bytes');
});

test('nothing private, no secret key, no outside fonts or trackers, no picture metadata', () => {
  const who = [os.userInfo().username, os.hostname()].filter((s) => s.length > 3);
  for (const f of files()) {
    const bytes = fs.readFileSync(f).toString('latin1');
    if (/\.(webp|jpg)$/.test(f)) assert.doesNotMatch(bytes, /Exif\0|http:\/\/ns\.adobe\.com|EXIF|XMP |ICCP/, f + ' carries metadata');
    if (!/\.(html|js|css|svg)$/.test(f)) continue;
    const text = fs.readFileSync(f, 'utf8');
    assert.doesNotMatch(text, /sb_secret_\w{6,}|eyJ[\w-]{20,}\.eyJ/, f + ' holds a key');
    assert.doesNotMatch(text, /(?<![A-Za-z])[A-Za-z]:\\|\/Users\/|@[\w-]+\.(com|co\.uk)\b|\bClaude\b/, f + ' holds something private');
    // the public repository's owner is part of the page's own address: allowed in the one repo line of config.js, nowhere else
    const said = /[\\/]config\.js$/.test(f) ? text.replace(/^(\s*repo: ')[\w-]+\//m, '$1') : text;
    for (const w of who) assert.ok(!said.toLowerCase().includes(w.toLowerCase()), f + ' names this computer or its user');
    const ours = /[\\/]config\.js$/.test(f) ? /^https:\/\/[a-z]{20}\.supabase\.co$/ : /^$/; // the page's own backend, named in that one file
    for (const m of text.matchAll(/https?:\/\/[^\s'")<;]+/g)) {
      if (ours.test(m[0])) continue;
      assert.match(m[0], /^(https:\/\/(api\.github\.com|github\.com\/|\*\.supabase\.co|xxxx\.supabase\.co)|http:\/\/www\.w3\.org)/, f + ': ' + m[0]);
    }
  }
});

test('text colours meet 4.5 to 1 (3 to 1 for the large red wordmark)', () => {
  const css = read('public/style.css');
  const v = (name) => css.match(new RegExp('--' + name + ':\\s*(#[0-9A-Fa-f]{6})'))[1];
  const lum = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4))
    .reduce((n, c, i) => n + c * [0.2126, 0.7152, 0.0722][i], 0);
  const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
  for (const ground of [v('asphalt'), v('kerb')]) {
    for (const name of ['paint', 'hazard', 'worn']) assert.ok(ratio(v(name), ground) >= 4.5, name + ' on ' + ground);
  }
  assert.ok(ratio(v('asphalt'), v('hazard')) >= 4.5);
  assert.ok(ratio(v('paint'), v('sign')) >= 4.5);
  assert.ok(ratio(v('hazard'), v('sign')) >= 4.5);
  assert.ok(ratio('#FF8A7D', v('asphalt')) >= 4.5);
  assert.ok(ratio(v('hot'), v('asphalt')) >= 3);
});

// ---- How the game is presented (26/12/2026). The two skid samples stay, so they are credited. ----
const CLAIM = 'A hobby experiment, made with AI for fun: the code, 3D models, music, pictures and sounds.';
const EXCEPT = 'Not made with AI: Adam Thomas\'s guitar on the song Shimmer Drop (remixed with Google Flow Music), the lettering (Big Shoulders fonts, SIL Open Font Licence) and two free Pixabay samples in the skid sounds.';

test('the page says it was made with AI, credits the lettering beside it, and says so in the share text', () => {
  const html = read('public/index.html');
  assert.ok(html.includes(CLAIM), 'the statement is missing');
  assert.ok(html.indexOf(CLAIM) < html.indexOf('id="dl-checking"'), 'the statement is not near the top');
  assert.ok(html.includes(EXCEPT), 'the lettering is not credited');
  for (const name of ['name="description"', 'property="og:description"']) {
    assert.match(html, new RegExp(name + ' content="[^"]*made with AI'), name);
  }
});

test('"What this is" is there, and nothing claims more', () => {
  const html = read('public/index.html');
  for (const words of ['What this is', 'inspired by a handful of games', "not meant to be a copy of anyone's work", 'href="#say">feedback form']) {
    assert.ok(html.includes(words), words);
  }
  const all = html + read('README.md');
  assert.doesNotMatch(all, /\bstudios?\b|hand.?made|crafted|developed by|our team|completely AI|every part|nothing copied|mailto:/i);
});

test('the two skid samples are credited wherever the statement is', () => {
  for (const f of ['public/index.html', 'README.md', 'tools/release.ps1']) {
    for (const words of ['"Rubber Tire Screech 7" by floraphonic', '"Wet Squelch Impact" by Universfield']) {
      assert.ok(read(f).includes(words), f + ' ' + words);
    }
  }
});

test('the README and the release notes say the same', () => {
  for (const f of ['README.md', 'tools/release.ps1']) {
    const text = read(f).replaceAll("''", "'"); // PowerShell doubles an apostrophe
    assert.ok(text.includes(CLAIM) && text.includes(EXCEPT), f);
  }
});
