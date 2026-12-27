(function () {
  'use strict';
  var cfg = window.RR_CONFIG || {};
  var $ = function (id) { return document.getElementById(id); };
  var el = function (tag, text, cls) {
    var n = document.createElement(tag);
    if (text != null) n.textContent = text;
    if (cls) n.className = cls;
    return n;
  };
  var memory = {};
  var store = {
    getItem: function (k) { try { return localStorage.getItem(k); } catch (e) { return memory[k] || null; } },
    setItem: function (k, v) { try { localStorage.setItem(k, v); } catch (e) { memory[k] = v; } }
  };
  var fetcher = function (url, options) { return window.fetch(url, options); };

  // ---- Download ----
  function showRelease(result) {
    var ok = result.state === 'ok';
    $('dl-checking').hidden = true;
    $('dl-ready').hidden = !ok;
    $('dl-soon').hidden = ok;
    if (!ok) {
      if (result.state === 'error') {
        $('dl-releases').href = 'https://github.com/' + cfg.repo + '/releases';
        $('dl-error').hidden = false;
      }
      return;
    }
    var r = result.release;
    $('dl-button').href = r.url;
    $('dl-version').textContent = r.version;
    $('dl-date').textContent = r.date;
    $('dl-size').textContent = r.size;
    $('dl-count').textContent = r.downloads.toLocaleString('en-GB');
    showVideos(r);
    $('dl-sha-box').hidden = !r.sha256;
    $('dl-sha').textContent = r.sha256;
    if (!$('fb-version').value) $('fb-version').value = r.version;
    if (r.notes.length) {
      r.notes.forEach(function (line) {
        $('notes-list').appendChild(el('li', line.replace(/^([-*]|#+)\s*/, ''), /^#/.test(line) ? 'sub' : ''));
      });
      $('notes-title').textContent = 'New in ' + r.version;
      $('notes').hidden = false;
    }
  }
  RRReleases.latest({ repo: cfg.repo, fetch: fetcher, storage: store }).then(showRelease);

  // ---- Videos ----
  // The promo sits on this page under its version number, so an old one can never be shown beside a new game.
  function showVideos(r) {
    if (/^\d+(\.\d+){1,3}$/.test(r.version)) {
      var film = $('trailer-video');
      film.addEventListener('loadedmetadata', function () { $('trailer').hidden = false; });
      film.src = 'video/promo-' + r.version + '.mp4';
    }
    r.videos.forEach(function (v) {
      var li = el('li'), a = el('a', v.name);
      a.href = v.url;
      li.append(a, ' ', el('span', v.size));
      $('videos-list').appendChild(li);
    });
    $('videos').hidden = !r.videos.length;
  }

  // ---- Feedback and votes ----
  if (!RRBackend.configured(cfg)) return; // the page already says "opens with the first release"

  // ---- Visitors ---- one count for each browser each day; the browser remembers the day, nothing about it is sent.
  var today = new Date().toISOString().slice(0, 10), fresh = store.getItem('rr-visit') !== today;
  RRBackend.call(cfg, 'visit', { p_new: fresh }, fetcher).then(function (res) {
    if (!res.ok || !(Number(res.data) > 0)) return;
    if (fresh) store.setItem('rr-visit', today);
    $('visits-count').textContent = Number(res.data).toLocaleString('en-GB');
    $('visits').hidden = false;
  });

  var say = function (node, text, bad) { node.textContent = text; node.classList.toggle('bad', !!bad); };
  var excuse = function (reason) {
    return reason === 'rate' ? 'Too many just now. Try again in an hour.'
      : reason === 'offline' ? 'No connection. Nothing was sent; try again when you are online.'
      : 'That did not go through. Try again in a little while.';
  };

  $('fb-closed').hidden = true;
  var form = $('fb-form');
  form.hidden = false;
  form.addEventListener('submit', async function (e) {
    e.preventDefault();
    var message = $('fb-message').value.trim();
    var status = $('fb-status');
    if (message.length < 3) { say(status, 'Write a few words first.', true); $('fb-message').focus(); return; }
    var send = $('fb-send');
    send.disabled = true;
    say(status, 'Sending…');
    var res = await RRBackend.call(cfg, 'send_feedback', {
      p_kind: form.elements.kind.value, p_message: message, p_name: $('fb-name').value,
      p_phone: $('fb-phone').value, p_version: $('fb-version').value, p_website: $('fb-website').value
    }, fetcher);
    send.disabled = false;
    if (res.ok) { $('fb-message').value = ''; say(status, 'Sent. Thank you.'); }
    else say(status, excuse(res.reason), true);
  });

  function voter() {
    var id = store.getItem('rr-voter');
    if (!id) {
      var b = crypto.getRandomValues(new Uint8Array(16));
      b[6] = (b[6] & 15) | 64; b[8] = (b[8] & 63) | 128;
      var h = Array.from(b, function (x) { return (x + 256).toString(16).slice(1); }).join('');
      id = h.slice(0, 8) + '-' + h.slice(8, 12) + '-' + h.slice(12, 16) + '-' + h.slice(16, 20) + '-' + h.slice(20);
      store.setItem('rr-voter', id);
    }
    return id;
  }
  function voted() {
    try { return JSON.parse(store.getItem('rr-voted')) || []; } catch (e) { return []; }
  }

  function ideaRow(idea) {
    var li = el('li', null, 'idea');
    var words = el('div');
    words.appendChild(el('h3', idea.title));
    if (idea.detail) words.appendChild(el('p', idea.detail));
    var count = el('span', String(idea.votes), 'count');
    var unit = el('span', Number(idea.votes) === 1 ? 'vote' : 'votes');
    var tally = el('p', null, 'tally');
    tally.append(count, ' ', unit);
    var button = el('button', 'Vote', 'btn vote');
    button.type = 'button';
    button.setAttribute('aria-label', 'Vote for ' + idea.title);
    var done = function () {
      button.textContent = 'Voted';
      button.setAttribute('aria-label', 'Voted for ' + idea.title);
      button.setAttribute('aria-pressed', 'true');
      button.setAttribute('aria-disabled', 'true'); // stays focusable, so the keyboard is not thrown away
    };
    if (voted().indexOf(idea.id) >= 0) done();
    button.addEventListener('click', async function () {
      if (button.getAttribute('aria-disabled')) return;
      button.setAttribute('aria-disabled', 'true');
      var res = await RRBackend.call(cfg, 'vote', { p_idea: idea.id, p_voter: voter() }, fetcher);
      if (res.ok) {
        count.textContent = String(res.data);
        unit.textContent = Number(res.data) === 1 ? 'vote' : 'votes';
        store.setItem('rr-voted', JSON.stringify(voted().concat(idea.id)));
        done();
        say($('vote-status'), 'Vote counted for ' + idea.title + '.');
      } else {
        button.removeAttribute('aria-disabled');
        say($('vote-status'), excuse(res.reason), true);
      }
    });
    li.append(words, tally, button);
    return li;
  }

  RRBackend.call(cfg, 'list_ideas', {}, fetcher).then(function (res) {
    if (!res.ok || !Array.isArray(res.data)) {
      $('vote-closed').textContent = 'The list could not be loaded just now.';
      return;
    }
    $('vote-closed').hidden = true;
    res.data.filter(function (i) { return i.status === 'open'; })
      .forEach(function (i) { $('ideas').appendChild(ideaRow(i)); });
    var done = res.data.filter(function (i) { return i.status === 'done'; });
    if (done.length) {
      $('done-none').hidden = true;
      done.forEach(function (i) {
        var li = el('li');
        li.appendChild(el('h3', i.title));
        if (i.done_note) li.appendChild(el('p', i.done_note));
        $('done').appendChild(li);
      });
    }
  });
})();
