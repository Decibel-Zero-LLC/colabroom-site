// The parent's page for teen lessons (CoLabRoom-Flutter 0425). The link from
// the email carries its key after '#', so no server log keeps it. The page
// reads it once, takes it out of the address bar, and posts it to the
// parent-yes function only when a button is pressed.
(function () {
  'use strict';
  var ENDPOINT = 'https://gzcoclsfvazfhcheefhz.supabase.co/functions/v1/parent-yes';

  function show(id) {
    ['ask-yes', 'ask-back', 'said-yes', 'taken-back', 'problem'].forEach(function (name) {
      document.getElementById(name).hidden = name !== id;
    });
  }

  function problem(words) {
    if (words) document.getElementById('problem-words').textContent = words;
    show('problem');
  }

  var match = /^#(yes|back)=([0-9a-f]{64})$/.exec(window.location.hash || '');
  if (!match) {
    problem();
    return;
  }
  var token = match[2];
  try { history.replaceState(null, '', window.location.pathname); } catch (e) { /* the hash stays */ }

  function send(action, button, done) {
    button.disabled = true;
    fetch(ENDPOINT, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action: action, token: token }),
      credentials: 'omit',
      referrerPolicy: 'no-referrer'
    }).then(function (response) {
      return response.json().catch(function () { return {}; });
    }).then(function (answer) {
      if (answer && answer.problem) {
        problem(answer.problem);
      } else {
        done(answer || {});
      }
    }).catch(function () {
      button.disabled = false;
      problem('That did not work just now. Try again in a minute.');
    });
  }

  document.getElementById('say-yes').addEventListener('click', function (event) {
    send('yes', event.currentTarget, function (answer) {
      document.getElementById('student').textContent = answer.said || 'Your student';
      show('said-yes');
    });
  });

  document.getElementById('take-back').addEventListener('click', function (event) {
    send('back', event.currentTarget, function () { show('taken-back'); });
  });

  document.getElementById('back-link').addEventListener('click', function (event) {
    event.preventDefault();
    show('ask-back');
  });

  show(match[1] === 'yes' ? 'ask-yes' : 'ask-back');
})();
