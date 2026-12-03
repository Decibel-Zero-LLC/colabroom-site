// Remove an intimate image (colabroom.com/take-it-down): the TAKE IT DOWN
// request form (CoLabRoom-Flutter migration 0442).
//
// Nothing here is a secret. The page posts the form to one database
// function, public.request_take_it_down, with the publishable key that ships
// in every copy of the app (tools/build_public_pages.py uses the same one).
// The function checks every field again, paces requests, gives a complete
// one a reference and a 48-hour deadline, and hides what its link names from
// everybody at once. It never raises for a person's mistake: it answers
// {ok: true, reference, due_at} or {ok: false, reason}, and the reason is
// said here in words.
(function () {
  'use strict';

  var ENDPOINT = 'https://gzcoclsfvazfhcheefhz.supabase.co/rest/v1/rpc/request_take_it_down';
  var KEY = 'sb_publishable_4f7LPgcNnVyR0STyCSA7FQ_oTymmgvi';
  var PATIENCE = 20000;

  var $ = function (id) { return document.getElementById(id); };
  var form = $('ask'), send = $('send'), problem = $('problem');
  var received = $('received'), reference = $('reference');
  if (!form) return;

  // What each refusal means, in words. [Taylor: wording] for all of them.
  var SAID = {
    what: 'Give a link to it, or say where it is in the app.',
    attest: 'Tick the statement above your name.',
    signature: 'Type your full name: it is your signature.',
    contact: 'Give an email address we can answer.',
    acting_for: 'Say who is asking.',
    about_a_minor: 'Say whether the person shown was under 18.',
    too_long: 'One of the boxes is longer than it can be. Shorten it and send again.',
    wait: 'That is five requests from here in an hour. Try again in an hour, or write to hotline@colabroom.com.',
    failed: 'That did not go. Try again in a minute, or write to hotline@colabroom.com.'
  };

  function say(reason) {
    problem.textContent = SAID[reason] || SAID.failed;
    problem.hidden = false;
    var field = { what: 'address', attest: 'attests', signature: 'signature', contact: 'contact' }[reason];
    if (field && $(field)) $(field).focus();
  }

  function picked(name) {
    var one = form.querySelector('input[name="' + name + '"]:checked');
    return one ? one.value : '';
  }

  function value(id) { return ($(id).value || '').trim(); }

  // The same checks the database makes, so the common mistakes are named
  // before anything is sent. The database is still the one that decides.
  function missing() {
    if (!value('address') && !value('where')) return 'what';
    if (!$('attests').checked) return 'attest';
    if (value('signature').length < 2 || !/\p{L}/u.test(value('signature'))) return 'signature';
    if (!/^[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+$/.test(value('contact'))) return 'contact';
    return '';
  }

  form.addEventListener('submit', function (event) {
    event.preventDefault();
    problem.hidden = true;
    var wrong = missing();
    if (wrong) { say(wrong); return; }
    send.disabled = true;

    var body = JSON.stringify({
      in_address: value('address'),
      in_where: value('where'),
      in_statement: value('statement'),
      in_signature: value('signature'),
      in_contact_email: value('contact'),
      in_acting_for: picked('acting_for') || 'self',
      in_about_a_minor: picked('about_a_minor') || 'unsure',
      in_attests: $('attests').checked
    });

    var gaveUp = false;
    var timer = setTimeout(function () { gaveUp = true; send.disabled = false; say('failed'); }, PATIENCE);

    fetch(ENDPOINT, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'apikey': KEY,
        'Authorization': 'Bearer ' + KEY
      },
      body: body,
      credentials: 'omit',
      referrerPolicy: 'no-referrer'
    }).then(function (response) {
      return response.json().catch(function () { return null; });
    }).then(function (answer) {
      clearTimeout(timer);
      if (gaveUp) return;
      if (answer && answer.ok && answer.reference) {
        reference.textContent = answer.reference;
        form.hidden = true;
        received.hidden = false;
        received.focus();
        return;
      }
      send.disabled = false;
      say(answer && answer.reason);
    }).catch(function () {
      clearTimeout(timer);
      if (gaveUp) return;
      send.disabled = false;
      say('failed');
    });
  });
})();
