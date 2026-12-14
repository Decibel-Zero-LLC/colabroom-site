// The ShowRoom on colabroom.com: listening, finding, saving and the client
// page. Every page reads fully without this file; it adds the play buttons,
// the search sentence, Save (kept in this browser only) and the check that a
// song is still in. Nothing here counts anything or sends anything anywhere
// but the one still-in check.
(function () {
  'use strict';

  var PAGE = 24;
  var SAVED = 'colabroom.showroom.saved';
  var body = document.body;
  var audio = null;
  var playing = null;

  function $(selector, root) { return (root || document).querySelector(selector); }
  function $all(selector, root) { return Array.prototype.slice.call((root || document).querySelectorAll(selector)); }

  // ---- Listening: one preview at a time -----------------------------------

  function stop() {
    if (audio) audio.pause();
    if (playing) {
      playing.setAttribute('aria-pressed', 'false');
      playing.setAttribute('aria-label', playing.getAttribute('aria-label').replace(/^Pause /, 'Play '));
    }
    playing = null;
  }

  function progress(fraction) {
    var bar = $('.sr-progress i');
    if (bar) bar.style.width = (Math.max(0, Math.min(1, fraction)) * 100).toFixed(2) + '%';
  }

  function play(button) {
    if (playing === button) { stop(); return; }
    stop();
    if (!audio) {
      audio = new Audio();
      audio.preload = 'none';
      audio.addEventListener('ended', function () { stop(); progress(0); });
      audio.addEventListener('timeupdate', function () {
        if (audio.duration) progress(audio.currentTime / audio.duration);
      });
      audio.addEventListener('error', stop);
    }
    if (audio.getAttribute('src') !== button.dataset.src) {
      audio.src = button.dataset.src;
      progress(0);
    }
    playing = button;
    button.setAttribute('aria-pressed', 'true');
    button.setAttribute('aria-label', button.getAttribute('aria-label').replace(/^Play /, 'Pause '));
    var started = audio.play();
    if (started && started.catch) started.catch(stop);
  }

  function wirePlay(root) {
    $all('.sr-play', root).forEach(function (button) {
      if (button.dataset.wired) return;
      button.dataset.wired = '1';
      button.hidden = false;
      button.addEventListener('click', function () { play(button); });
    });
  }

  // ---- Save: kept in this browser, nowhere else -----------------------------

  function saved() {
    try {
      var list = JSON.parse(localStorage.getItem(SAVED) || '[]');
      return Array.isArray(list) ? list.filter(function (k) { return /^[0-9a-f]{8}$/.test(k); }) : [];
    } catch (e) { return []; }
  }

  function keep(list) {
    try { localStorage.setItem(SAVED, JSON.stringify(list.slice(0, 50))); } catch (e) { /* private mode */ }
  }

  function markSave(button, on) {
    button.setAttribute('aria-pressed', on ? 'true' : 'false');
    button.textContent = on ? 'Saved' : 'Save';
  }

  function wireSave(root, changed) {
    var list = saved();
    $all('.sr-save', root).forEach(function (button) {
      markSave(button, list.indexOf(button.dataset.save) >= 0);
      if (button.dataset.wired) return;
      button.dataset.wired = '1';
      button.hidden = false;
      button.addEventListener('click', function () {
        var now = saved();
        var at = now.indexOf(button.dataset.save);
        if (at >= 0) now.splice(at, 1); else now.unshift(button.dataset.save);
        keep(now);
        $all('.sr-save[data-save="' + button.dataset.save + '"]').forEach(function (b) { markSave(b, at < 0); });
        if (changed) changed();
      });
    });
  }

  // ---- Still in: a song that left goes from the page at once ----------------

  function stillIn(ids, then) {
    var url = body.dataset.check;
    var key = body.dataset.key;
    if (!url || !key || !ids.length || !window.fetch) return;
    fetch(url, {
      method: 'POST',
      headers: { 'apikey': key, 'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json' },
      body: JSON.stringify({ in_songs: ids })
    }).then(function (r) { return r.ok ? r.json() : null; })
      .then(function (still) { if (Array.isArray(still)) then(still); })
      .catch(function () { /* the page stands as built */ });
  }

  // ---- Rows -----------------------------------------------------------------

  function money(cents) {
    var whole = cents % 100 === 0;
    return '$' + (whole ? (cents / 100).toLocaleString('en-US')
      : (cents / 100).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
  }

  function priceWords(song) {
    if (song.one && song.c === 0) return 'Free with credit';
    if (song.one) return money(song.c);
    if (song.c === 0) return 'Free with credit, or paid';
    return 'From ' + money(song.c);
  }

  function minutes(s) { return s ? Math.floor(s / 60) + ':' + ('0' + (s % 60)).slice(-2) : ''; }

  function who(names) {
    if (names.length <= 2) return names.join(' and ');
    return names.slice(0, -1).join(', ') + ' and ' + names[names.length - 1];
  }

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text) node.textContent = text;
    return node;
  }

  function row(song, withPrice) {
    var li = el('li', 'sr-row');
    li.dataset.k = song.k;
    var button = el('button', 'sr-play');
    button.type = 'button';
    button.dataset.src = song.p;
    button.setAttribute('aria-pressed', 'false');
    button.setAttribute('aria-label', 'Play ' + song.t);
    button.appendChild(el('span', 'sr-play-icon')).setAttribute('aria-hidden', 'true');
    li.appendChild(button);
    var main = el(withPrice ? 'a' : 'div', 'sr-row-main');
    if (withPrice) main.href = '/showroom/' + song.slug + '/';
    main.appendChild(el('b', '', song.t));
    main.appendChild(el('span', 'sr-row-by', who(song.by)));
    var meta = [];
    if (song.kind === 'beat') meta.push('Beat');
    if (song.feel.length) meta.push(song.feel.join(', '));
    if (song.s) meta.push(minutes(song.s));
    main.appendChild(el('span', 'sr-row-meta', meta.join(' · ')));
    li.appendChild(main);
    if (withPrice) {
      li.appendChild(el('span', 'sr-row-price', priceWords(song)));
      var save = el('button', 'sr-save', 'Save');
      save.type = 'button';
      save.dataset.save = song.k;
      save.setAttribute('aria-label', 'Save ' + song.t);
      li.appendChild(save);
    }
    return li;
  }

  function load(then) {
    if (!window.fetch) return;
    fetch('/showroom/songs.json', { credentials: 'omit' })
      .then(function (r) { return r.ok ? r.json() : []; })
      .then(function (songs) { then(Array.isArray(songs) ? songs : []); })
      .catch(function () { then(null); });
  }

  // ---- Fit: the same answer every time for the same question ----------------

  function words(text) {
    return (text || '').toLowerCase().split(/[^a-z0-9À-ɏ']+/).filter(function (w) { return w.length > 0; });
  }

  // How well [song] fits what was asked, or -1 when a typed word matches
  // nothing about it. Never how often it was played, saved or used.
  function fit(song, ask) {
    var score = 0;
    var title = words(song.t);
    var names = words(song.by.join(' '));
    for (var i = 0; i < ask.words.length; i++) {
      var w = ask.words[i];
      var hit = 0;
      if (song.feel.some(function (f) { return f.indexOf(w) === 0; })) hit = 3;
      else if (song.suits.some(function (s) { return s.indexOf(w) === 0; })) hit = 2;
      else if (title.concat(names).some(function (t) { return t.indexOf(w) === 0; })) hit = 2;
      if (!hit) return -1;
      score += hit;
    }
    if (ask.for && song.suits.indexOf(ask.for) >= 0) score += 4;
    if (ask.len && song.s) {
      var off = Math.abs(song.s - ask.len);
      if (off <= Math.max(15, ask.len * 0.2)) score += 2;
      else if (off <= ask.len * 0.5) score += 1;
    }
    return score;
  }

  function passes(song, ask) {
    if (ask.kind && song.kind !== ask.kind) return false;
    if (ask.v && !(song.v === ask.v || song.v === 'both')) return false;
    if (ask.price === 'free' && song.c !== 0) return false;
    if (/^\d+$/.test(ask.price) && song.c > Number(ask.price)) return false;
    return true;
  }

  var ORDER = {
    newest: function (a, b) { return a.at < b.at ? 1 : a.at > b.at ? -1 : (a.k < b.k ? -1 : 1); },
    fit: function (a, b) { return (b._fit - a._fit) || ORDER.newest(a, b); },
    short: function (a, b) { return ((a.s || 1e9) - (b.s || 1e9)) || ORDER.newest(a, b); },
    price: function (a, b) { return (a.c - b.c) || ORDER.newest(a, b); }
  };

  function rank(songs, ask) {
    var found = [];
    songs.forEach(function (song) {
      if (!passes(song, ask)) return;
      var score = fit(song, ask);
      if (score < 0) return;
      found.push(Object.assign({ _fit: score }, song));
    });
    var by = { fit: ORDER.fit, new: ORDER.newest, short: ORDER.short, price: ORDER.price }[ask.sort] || ORDER.fit;
    return found.sort(by);
  }
  window.ShowRoomRank = rank;

  // ---- The list page ---------------------------------------------------------

  function listPage() {
    var form = $('.sr-find');
    var results = $('.sr-results');
    var more = $('.sr-more');
    var empty = $('.sr-empty');
    var savedBox = $('.sr-saved');
    var all = [];
    var shown = PAGE;
    var found = [];

    function ask() {
      var data = new FormData(form);
      return {
        kind: data.get('kind') || '', for: data.get('for') || '', words: words(data.get('q')),
        len: Number(data.get('len')) || 0, v: data.get('v') || '', price: data.get('price') || '',
        sort: data.get('sort') || 'fit'
      };
    }

    function remember() {
      var params = new URLSearchParams();
      new FormData(form).forEach(function (value, name) {
        if (value && !(name === 'sort' && value === 'fit')) params.set(name, value);
      });
      var query = params.toString();
      history.replaceState(null, '', location.pathname + (query ? '?' + query : ''));
    }

    function draw() {
      results.textContent = '';
      found.slice(0, shown).forEach(function (song) { results.appendChild(row(song, true)); });
      wirePlay(results);
      wireSave(results, drawSaved);
      empty.hidden = found.length > 0;
      more.hidden = found.length <= shown;
    }

    function update() {
      stop();
      shown = PAGE;
      found = rank(all, ask());
      remember();
      draw();
    }

    function drawSaved() {
      var keys = saved();
      var list = keys.map(function (k) { return all.filter(function (s) { return s.k === k; })[0]; })
        .filter(Boolean);
      savedBox.hidden = list.length === 0;
      var box = $('.sr-saved-rows', savedBox);
      box.textContent = '';
      list.forEach(function (song) { box.appendChild(row(song, true)); });
      wirePlay(box);
      wireSave(box, function () { drawSaved(); wireSave(results); });
    }

    $('[data-share-client]').addEventListener('click', function () {
      var keys = saved().filter(function (k) { return all.some(function (s) { return s.k === k; }); });
      if (!keys.length) return;
      var link = location.origin + '/showroom/for/?s=' + keys.join(',');
      var note = $('#client-note').value.trim();
      var status = $('.sr-shared');
      var open = $('.sr-client-link');
      open.href = '/showroom/for/?s=' + keys.join(',');
      open.hidden = false;
      if (navigator.share) {
        navigator.share({ title: 'Picked for you', text: note, url: link }).catch(function () {});
        return;
      }
      var text = note ? note + '\n' + link : link;
      if (navigator.clipboard) {
        navigator.clipboard.writeText(text).then(function () { status.textContent = 'Link copied.'; },
          function () { status.textContent = link; });
      } else {
        status.textContent = link;
      }
    });

    more.addEventListener('click', function () {
      var first = found[shown];
      shown += PAGE;
      draw();
      var next = first && $('.sr-row[data-k="' + first.k + '"] .sr-row-main', results);
      if (next) next.focus();
    });

    load(function (songs) {
      if (!songs) return; // the built list stands
      all = songs;
      var params = new URLSearchParams(location.search);
      $all('select, input', form).forEach(function (field) {
        if (params.has(field.name)) field.value = params.get(field.name);
      });
      form.hidden = false;
      form.addEventListener('input', update);
      form.addEventListener('change', update);
      form.addEventListener('submit', function (event) { event.preventDefault(); update(); });
      update();
      drawSaved();
    });
  }

  // ---- A song's page -----------------------------------------------------------

  function songPage(article) {
    var listen = $('.sr-listen', article);
    listen.classList.add('sr-enhanced');
    var bar = el('div', 'sr-progress');
    bar.setAttribute('aria-hidden', 'true');
    bar.appendChild(el('i'));
    listen.appendChild(bar);
    wirePlay(article);
    wireSave(article);
    stillIn([article.dataset.song], function (still) {
      if (still.indexOf(article.dataset.song) >= 0) return;
      stop();
      $all('.sr-listen, .sr-buy, .sr-licence', article).forEach(function (part) { part.hidden = true; });
      $('.sr-gone', article).hidden = false;
    });
  }

  // ---- The client page -----------------------------------------------------------

  function clientPage() {
    var keys = (new URLSearchParams(location.search).get('s') || '').split(',')
      .filter(function (k) { return /^[0-9a-f]{8}$/.test(k); }).slice(0, 50);
    var list = $('.sr-picked');
    var empty = $('.sr-empty');
    load(function (songs) {
      var picked = keys.map(function (k) { return (songs || []).filter(function (s) { return s.k === k; })[0]; })
        .filter(Boolean);
      picked.forEach(function (song) { list.appendChild(row(song, false)); });
      wirePlay(list);
      empty.hidden = picked.length > 0;
      stillIn(picked.map(function (s) { return s.id; }), function (still) {
        picked.forEach(function (song) {
          if (still.indexOf(song.id) < 0) {
            var gone = $('.sr-row[data-k="' + song.k + '"]', list);
            if (gone) gone.remove();
          }
        });
        empty.hidden = $all('.sr-row', list).length > 0;
      });
    });
  }

  var article = $('.sr-song');
  if (article) songPage(article);
  else if ($('.sr-for')) clientPage();
  else if ($('.sr-find')) listPage();
})();
