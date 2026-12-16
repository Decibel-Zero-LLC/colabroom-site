/* The ShowRoom's Use it, licence and check pages (slices 11, 13, 14).

   Nothing is sent anywhere unless the page's own settings (data-* on the
   body, written by build_showroom.check_config) name where: a page built
   from a fixture, or while selling is off, draws and sends nothing.

   Use it sends the buyer's country with every request (fixer 9c): the
   database refuses anything but US before an order or Stripe is touched,
   and this page says so first. A paid Use it goes only to Stripe's own
   checkout host; a free one opens the licence page. The licence link's
   secret is after the # and is sent only in a request body, never in an
   address. */
(function () {
  'use strict';

  var body = document.body;
  function $(selector, root) { return (root || document).querySelector(selector); }

  var TRY_AGAIN = "That didn't go through. Try again in a minute.";
  var ONLY_US = 'The ShowRoom sells in the United States only, for now.';
  var LINK = /^[A-Za-z0-9_-]{43}$/;
  var NUMBER = /^CR-[A-Z0-9]{4}-[A-Z0-9]{4}$/;
  var UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

  function money(cents) {
    return '$' + (cents % 100 === 0 ? String(cents / 100)
      : (cents / 100).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
  }

  /** What Use it sends: exactly the checkout's fields (checkedBuyerForm),
   * the country always. A sentence instead when the form is not ready. */
  function buyRequest(values, song) {
    var text = function (v) { return typeof v === 'string' ? v.trim() : ''; };
    if (!song || !UUID.test(song.id)) return { said: "This song isn't in the ShowRoom." };
    if (values.country !== 'US') return { said: ONLY_US };
    if (!text(values.project)) return { said: "Name your project." };
    if (!text(values.name) || !text(values.town)) return { said: 'Fill in your name and your town.' };
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(text(values.email))) return { said: 'Check your email.' };
    if (values.adult !== true) return { said: "Tick that you're an adult, or buying for a company." };
    if (values.licence !== true) return { said: 'Tick that you agree to the licence.' };
    var free = song.c === 0;
    if (free && values.credit !== true) return { said: 'Tick that you will credit the song.' };
    var use = values.use === 'study' || values.use === 'client' ? values.use : 'own';
    return {
      action: free ? 'free' : 'pay',
      song: song.id, use: use, seen_cents: song.one ? song.c : null,
      project: text(values.project), name: text(values.name),
      company: text(values.company) || null, town: text(values.town), email: text(values.email),
      adult: true, licence: true, credit: values.credit === true, country: 'US'
    };
  }

  /** Where a checkout's answer may take the buyer: Stripe's checkout host,
   * or this site's licence page; nowhere else. */
  function nextPage(answer) {
    if (!answer) return null;
    if (typeof answer.url === 'string') {
      try {
        var u = new URL(answer.url);
        if (u.protocol === 'https:' && u.hostname === 'checkout.stripe.com' && !u.port) return u.toString();
      } catch (e) { return null; }
      return null;
    }
    if (typeof answer.licence === 'string' && LINK.test(answer.licence)) return '/showroom/licence/#' + answer.licence;
    return null;
  }

  function post(url, payload, headers) {
    var h = { 'Content-Type': 'application/json' };
    for (var k in headers || {}) h[k] = headers[k];
    return fetch(url, { method: 'POST', credentials: 'omit', headers: h, body: JSON.stringify(payload) })
      .then(function (r) {
        return r.json().catch(function () { return null; }).then(function (j) { return { ok: r.ok, json: j }; });
      });
  }

  function said(answer) {
    return answer && answer.json && typeof answer.json.error === 'string' ? answer.json.error : TRY_AGAIN;
  }

  // ---- Use it --------------------------------------------------------------

  function usePage() {
    var form = $('.sr-buy');
    if (!form) return;
    var params = new URLSearchParams(location.search);
    var id = params.get('song') || '';
    var song = null;
    fetch('/showroom/songs.json', { credentials: 'omit' })
      .then(function (r) { return r.ok ? r.json() : []; })
      .then(function (songs) {
        song = (Array.isArray(songs) ? songs : []).filter(function (s) { return s.id === id; })[0] || null;
        if (!song) { $('.sr-later').textContent = "This song isn't in the ShowRoom."; return; }
        $('.sr-use-title').textContent = 'Use it: ' + song.t;
        $('.sr-use-price').textContent = song.c === 0 ? 'Free, with credit.' : (song.one ? money(song.c) : 'From ' + money(song.c));
        if (song.c === 0) $('.sr-credit').hidden = false;
        if (!body.dataset.buy) return;
        $('.sr-later').hidden = true;
        form.hidden = false;
      })
      .catch(function () { /* the page stands as built */ });
    form.addEventListener('submit', function (event) {
      event.preventDefault();
      var f = form.elements;
      var request = buyRequest({
        use: f.use.value, project: f.project.value, name: f.name.value, company: f.company.value,
        town: f.town.value, email: f.email.value, country: f.country.value,
        adult: f.adult.checked, licence: f.licence.checked, credit: f.credit.checked
      }, song);
      var line = $('.sr-said', form);
      if (request.said) { line.textContent = request.said; return; }
      if (!body.dataset.buy) { line.textContent = 'Buying opens later.'; return; }
      line.textContent = '';
      post(body.dataset.buy, request).then(function (answer) {
        var next = answer.ok ? nextPage(answer.json) : null;
        if (next) location.assign(next); else line.textContent = said(answer);
      }).catch(function () { line.textContent = TRY_AGAIN; });
    });
  }

  // ---- Your licence --------------------------------------------------------

  function licencePage() {
    var page = $('.sr-licence-page');
    if (!page) return;
    var line = $('.sr-said', page);
    var link = (location.hash || '').slice(1);
    var where = body.dataset.licence;
    var again = $('.sr-again');
    again.addEventListener('submit', function (event) {
      event.preventDefault();
      var email = again.elements.email.value.trim();
      var out = $('.sr-again-said');
      if (!where) { out.textContent = 'The ShowRoom opens later.'; return; }
      if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) { out.textContent = 'Check your email.'; return; }
      post(where, { action: 'again', email: email }).then(function (answer) {
        out.textContent = answer.ok && answer.json && answer.json.said ? answer.json.said : said(answer);
      }).catch(function () { out.textContent = TRY_AGAIN; });
    });
    if (!LINK.test(link)) { line.textContent = 'That link opens nothing.'; return; }
    if (!where) { line.textContent = 'The ShowRoom opens later.'; return; }
    post(where, { action: 'read', link: link }).then(function (answer) {
      var l = answer.ok ? answer.json : null;
      if (!l || typeof l.number !== 'string') { line.textContent = said(answer); return; }
      line.textContent = '';
      $('.sr-number').textContent = l.number;
      $('.sr-song').textContent = l.song;
      $('.sr-use').textContent = l.use;
      $('.sr-project').textContent = l.project;
      $('.sr-stands').textContent = l.check || '';
      $('.sr-words').textContent = l.words;
      var list = $('.sr-files');
      (Array.isArray(l.files) ? l.files : []).forEach(function (file) {
        var item = document.createElement('li');
        var button = document.createElement('button');
        button.type = 'button';
        button.className = 'sr-file';
        button.textContent = 'Download ' + String(file.kind).replace(/_/g, ' ');
        button.addEventListener('click', function () {
          post(where, { action: 'file', link: link, kind: file.kind }).then(function (got) {
            var u = got.ok && got.json && typeof got.json.url === 'string' ? got.json.url : '';
            if (/^https:\/\/[a-z0-9]+\.supabase\.co\//.test(u)) location.assign(u); else line.textContent = said(got);
          }).catch(function () { line.textContent = TRY_AGAIN; });
        });
        var print = document.createElement('small');
        print.textContent = ' fingerprint ' + String(file.sha256 || '').slice(0, 16);
        item.appendChild(button);
        item.appendChild(print);
        list.appendChild(item);
      });
      $('.sr-print').addEventListener('click', function () { window.print(); });
      $('.sr-held').hidden = false;
    }).catch(function () { line.textContent = TRY_AGAIN; });
  }

  // ---- Check a licence -----------------------------------------------------

  function checkPage() {
    var form = $('.sr-check');
    if (!form) return;
    var line = $('.sr-check-page .sr-said');
    form.addEventListener('submit', function (event) {
      event.preventDefault();
      var number = form.elements.number.value.trim().toUpperCase();
      $('.sr-found').hidden = true;
      if (!NUMBER.test(number)) { line.textContent = 'A licence number looks like CR-XXXX-XXXX.'; return; }
      if (!body.dataset.licenceCheck || !body.dataset.key) { line.textContent = 'The ShowRoom opens later.'; return; }
      post(body.dataset.licenceCheck, { in_number: number },
        { apikey: body.dataset.key, Authorization: 'Bearer ' + body.dataset.key }).then(function (answer) {
        var l = answer.ok ? answer.json : null;
        if (!l) { line.textContent = answer.ok ? 'No licence has that number.' : TRY_AGAIN; return; }
        line.textContent = l.says;
        $('.sr-song').textContent = l.song;
        $('.sr-use').textContent = l.use;
        $('.sr-date').textContent = l.date;
        $('.sr-found').hidden = false;
      }).catch(function () { line.textContent = TRY_AGAIN; });
    });
  }

  window.ShowRoomBuy = { buyRequest: buyRequest, nextPage: nextPage };
  if (body && body.classList) { usePage(); licencePage(); checkPage(); }
})();
