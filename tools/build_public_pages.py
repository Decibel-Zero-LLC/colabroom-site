# -*- coding: utf-8 -*-
"""Build the song and musician pages for colabroom.com.

The app renders to a canvas, so a crawler visiting app.colabroom.com sees a
blank document with a script tag. Nothing in the product is indexable and no
work on the app will change that. Everything that can ever be found has to be
real HTML on colabroom.com — and the only content worth having there is what
the users make.

    SUPABASE_PROJECT_REF   project ref (already a repo secret)
    SUPABASE_ANON_KEY      the anon key — *not* the service role key
    SITE_DIR               a checkout of colabroom-site to write into

**The anon key on purpose.** `public_songs` and `public_musicians` are the
only two functions granted to `anon`, and they encode every privacy decision
in SQL where it is reviewed (see migration 0096). Running this with the
service role key would give the generator the power to publish anything and
move the gate from the database into this file, which is the wrong place for
it — a mistake here would be one careless line away from indexing somebody's
private song.

Writes nothing it cannot justify: a run that returns no rows removes the pages
that no longer have rows and leaves everything else alone. Early on it will
emit very few pages, and that is the expected shape — this is infrastructure
that pays off as the app grows, not a traffic switch.
"""
import html
import json
import os
import re
import sys
import unicodedata
import urllib.error
import urllib.request

ORIGIN = 'https://colabroom.com'
APP = 'https://app.colabroom.com'


def env(name):
    value = os.environ.get(name, '').strip()
    if not value:
        sys.exit('%s is not set' % name)
    return value


def rpc(ref, key, fn, payload, missing_ok=False):
    url = 'https://%s.supabase.co/rest/v1/rpc/%s' % (ref, fn)
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode('utf-8'),
        headers={
            'apikey': key,
            'Authorization': 'Bearer ' + key,
            'Content-Type': 'application/json',
        },
        method='POST',
    )
    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            return json.loads(response.read().decode('utf-8'))
    except urllib.error.HTTPError as error:
        body = error.read().decode('utf-8', 'replace')[:400]
        # PGRST202: the server has no such function. Only a caller that has
        # a meaning for "not on this server yet" asks for None back.
        if missing_ok and error.code in (400, 404) and 'PGRST202' in body:
            return None
        sys.exit('%s failed: %s %s' % (fn, error.code, body))


def pages_need_their_own_yes(ref, key):
    """True on a server where every public_musicians row is a page's own yes.

    Migration 0414 (CoLabRoom-Flutter) gives a person's page here its own
    switch in the app, off until they turn it on, and keeps each page that
    was up before it as a standing yes at the same address while its person
    stays listed. On that server the database decides which pages exist. An
    older server has no such function: then the 10 November list decides,
    as before, so applying 0414 before or after this file never puts up a
    page nobody said yes to and never takes one down.
    """
    return rpc(ref, key, 'web_pages_need_their_own_yes', {},
               missing_ok=True) is True


def slug(text, unique):
    """A readable, stable URL.

    The uuid tail is not decoration: two people will write a song called
    Home, and a slug that collides silently overwrites one of them with the
    other. Eight characters is enough to never collide and short enough that
    the title still reads.
    """
    plain = unicodedata.normalize('NFKD', text or '')
    plain = plain.encode('ascii', 'ignore').decode('ascii').lower()
    plain = re.sub(r'[^a-z0-9]+', '-', plain).strip('-')[:60]
    return '%s-%s' % (plain or 'untitled', unique[:8])


def e(text):
    return html.escape(str(text or ''), quote=True)


def json_for_script(value):
    """Serialize JSON without HTML script-closing characters; decoded data is unchanged."""
    return json.dumps(value).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')


def minutes(ms):
    if not ms:
        return None
    total = int(ms) // 1000
    return '%d:%02d' % (total // 60, total % 60)


HEAD = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<link rel="icon" href="/favicon.ico" sizes="16x16 32x32 48x48">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<meta name="description" content="{description}">
<link rel="canonical" href="{url}">{robots}
<meta property="og:type" content="{og_type}">
<meta property="og:site_name" content="CoLabRoom">
<meta property="og:locale" content="en_US">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{description}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{origin}/share.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="CoLabRoom">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{title}">
<meta name="twitter:description" content="{description}">
<meta name="twitter:image" content="{origin}/share.png">
<meta name="theme-color" content="#06101F">
<link rel="stylesheet" href="/fonts.css?v=20261118-look">
<link rel="stylesheet" href="/site.css?v=20261118-look">
<link rel="stylesheet" href="/atmosphere.css?v=20261118-look">
<link rel="stylesheet" href="/chrome.css?v=20261118-look">
<link rel="stylesheet" href="/support.css?v=20261118-look">
<script src="/atmosphere.js?v=20261118-look" defer></script>
<script src="/site-menu.js?v=20261118-look" defer></script>
<script type="application/ld+json">{schema}</script>
</head>
<body class="site-redesign record-polish support-site site-fog-page">
<div class="site-fog" aria-hidden="true"></div>
<a class="skip-content" href="#main-content">Skip to content</a>
<div class="wrap">
<header class="top no-print">
<a class="brand" href="/"><span class="brand-mark" aria-hidden="true"></span>CoLab<span class="brand-room">Room</span></a>
<details class="site-menu"><summary>Explore</summary><nav class="pages">
<div class="nav-group" role="group" aria-labelledby="nav-make"><p class="nav-heading" id="nav-make">Make music</p>
<a href="/analysis.html">What it heard</a>
<a href="/songbook.html">Song sheet</a>
<a href="/takes.html">Takes</a>
</div>
<div class="nav-group" role="group" aria-labelledby="nav-play"><p class="nav-heading" id="nav-play">Play & learn</p>
<a href="/practise.html">Practise</a>
<a href="/learn.html">Learn</a>
<a href="/help.html">Chord help</a>
</div>
<div class="nav-group" role="group" aria-labelledby="nav-together"><p class="nav-heading" id="nav-together">Together</p>
<a href="/bands.html">Rooms</a>
<a href="/teams.html">Teams</a>
<a href="/openmic.html">Open Mic</a>
</div>
<div class="nav-group" role="group" aria-labelledby="nav-tools"><p class="nav-heading" id="nav-tools">Free tools</p>
<a href="/chords.html">Chords</a>
<a href="/what-key.html">What key</a>
<a href="/transpose.html">Transpose</a>
<a href="/capo.html">Capo</a>
<a href="/nashville-numbers.html">Nashville numbers</a>
</div>
</nav></details>
<a class="header-tool" href="/chords.html">Try the chord tool ↗</a>
<div class="header-actions"><a class="cta quiet" href="{app}/">Sign in</a>
<a class="cta" href="mailto:beta@colabroom.com?subject=CoLabRoom%20invite">Ask for an invite</a></div>
</header>
<main id="main-content" tabindex="-1">
"""

FOOT = """
</main>
<footer class="no-print">
    <span>CoLabRoom · Where music lives. · A songwriting and band app for musicians. · <a href="/child-safety.html">Child safety</a> · <a href="/meeting-safely.html">Meeting safely</a> · <a href="/take-it-down.html">Remove an intimate image</a> · © 2026 <a href="https://decibelzerollc.com">Decibel Zero LLC</a></span>
    <span class="sp"></span>
    <a href="/#beta">Account deletion</a>
    <a href="/privacy.html">Privacy</a>
    <a href="/terms.html">Terms</a>
    <a href="/copyright.html">Copyright</a>
    <div class="atmosphere-controls no-print" hidden><button class="atmosphere-toggle" type="button" aria-pressed="false"><span data-atmosphere-label>Pause motion</span></button></div>
  </footer>
</div>
</body>
</html>
"""


def page(body, **kw):
    kw.setdefault('origin', ORIGIN)
    kw.setdefault('app', APP)
    kw.setdefault('robots', '')
    return HEAD.format(**kw) + body + FOOT.format(origin=ORIGIN)


def song_page(row):
    title = row.get('title') or 'Untitled'
    owner = row.get('owner_name') or 'Somebody'
    players = [p.get('name') for p in (row.get('players') or []) if p.get('name')]
    key = row.get('musical_key')
    length = minutes(row.get('duration_ms'))
    url = '%s/song/%s.html' % (ORIGIN, slug(title, row['id']))

    with_line = ''
    if players:
        named = players[:3]
        rest = len(players) - len(named)
        with_line = ' with ' + ', '.join(named) + (' and %d more' % rest if rest > 0 else '')

    description = '%s by %s%s, made on CoLabRoom.' % (title, owner, with_line)

    schema = json_for_script({
        '@context': 'https://schema.org',
        '@type': 'MusicRecording',
        'name': title,
        'url': url,
        'byArtist': {'@type': 'Person', 'name': owner},
        **({'musicalKey': key} if key else {}),
        **({'contributor': [{'@type': 'Person', 'name': p} for p in players]}
           if players else {}),
    })

    facts = []
    if key:
        facts.append('<li><span>Key</span><b>%s</b></li>' % e(key))
    if length:
        facts.append('<li><span>Length</span><b>%s</b></li>' % e(length))
    if row.get('made_here'):
        facts.append('<li><span>Made here</span><b>More than one '
                     'musician played on this</b></li>')

    body = """
  <article class="page">
    <div class="eyebrow">A song on CoLabRoom</div>
    <h1>{title}</h1>
    <p class="lede">by {owner}{with_line}</p>
    {facts}
    <p class="note">
      Made in CoLabRoom. <a href="mailto:beta@colabroom.com?subject=CoLabRoom%20invite">Ask for an invite</a> to hear it, or
      <a href="/">see what CoLabRoom does</a>.
    </p>
  </article>
""".format(
        title=e(title),
        owner=e(owner),
        with_line=e(with_line),
        facts=('<ul class="facts">%s</ul>' % ''.join(facts)) if facts else '',
        app=APP,
    )

    return url, page(
        body,
        title=e('%s by %s · CoLabRoom' % (title, owner)),
        description=e(description),
        url=url,
        og_type='music.song',
        schema=schema,
    )


def postal_address(city):
    """"Deltona, FL" is a town and a state; anything else stays whole.

    Only a trailing comma and a two-letter state code is split, so a city
    written any other way is never guessed at.
    """
    match = re.match(r'^(.*\S)\s*,\s*([A-Z]{2})$', city.strip())
    if match:
        return {'@type': 'PostalAddress', 'addressLocality': match.group(1),
                'addressRegion': match.group(2)}
    return {'@type': 'PostalAddress', 'addressLocality': city}


def musician_page(row, searchable=True):
    name = row.get('display_name') or 'Somebody'
    plays = [p for p in (row.get('plays') or []) if p]
    sounds = [s for s in (row.get('sounds_like') or []) if s]
    city = row.get('city')
    # No count of songs: the app shows no social counts (migration 0215),
    # and a musician's page says what they play, never how much.
    url = '%s/musician/%s.html' % (ORIGIN, slug(name, row['id']))

    bits = []
    if plays:
        bits.append('Plays ' + ', '.join(plays[:4]))
    if city:
        bits.append('near ' + city)
    if sounds:
        bits.append('sounds like ' + ', '.join(sounds[:3]))
    description = '%s on CoLabRoom. %s.' % (name, '; '.join(bits)) if bits \
        else '%s on CoLabRoom.' % name

    # A page about one member is a ProfilePage whose mainEntity is the
    # Person (Google's profile-page format). No dateCreated or dateModified
    # yet: public_musicians does not return updated_at, and the build date
    # would be a nightly lie (see the sitemap note in main()).
    schema = json_for_script({
        '@context': 'https://schema.org',
        '@type': 'ProfilePage',
        'mainEntity': {
            '@type': 'Person',
            'name': name,
            'url': url,
            **({'address': postal_address(city)} if city else {}),
        },
    })

    rows = []
    if plays:
        rows.append('<li><span>Plays</span><b>%s</b></li>'
                    % e(', '.join(plays)))
    if sounds:
        rows.append('<li><span>Sounds like</span><b>%s</b></li>'
                    % e(', '.join(sounds)))
    if city:
        rows.append('<li><span>Near</span><b>%s</b></li>' % e(city))

    body = """
  <article class="page">
    <div class="eyebrow">A musician on CoLabRoom</div>
    <h1>{name}</h1>
    <ul class="facts">{rows}</ul>
    <p class="note">
      {name} is on the CoLabRoom Open Mic.
      <a href="mailto:beta@colabroom.com?subject=CoLabRoom%20invite">Ask for an invite</a> to work with them, or
      <a href="/openmic.html">see how the Open Mic works</a>.
    </p>
  </article>
""".format(name=e(name), rows=''.join(rows), app=APP)

    return url, page(
        body,
        title=e('%s · CoLabRoom' % name),
        description=e(description),
        url=url,
        og_type='profile',
        schema=schema,
        robots='' if searchable else NOINDEX,
    )


def write(site, url, markup):
    relative = url[len(ORIGIN) + 1:]
    path = os.path.join(site, *relative.split('/'))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    existing = None
    if os.path.exists(path):
        with open(path, encoding='utf-8') as handle:
            existing = handle.read()
    if existing == markup:
        return False
    with open(path, 'w', encoding='utf-8', newline='') as handle:
        handle.write(markup)
    return True


def sweep(site, folder, keep):
    """Delete pages whose row has gone.

    Somebody taking a song off the showcase is withdrawing consent, and a
    generator that only ever adds would leave the page standing. It cannot
    un-cache what Google already took, which is exactly why it must not be
    slower than it has to be.
    """
    directory = os.path.join(site, folder)
    if not os.path.isdir(directory):
        return 0
    gone = 0
    for name in os.listdir(directory):
        if not name.endswith('.html'):
            continue
        if os.path.join(folder, name).replace('\\', '/') in keep:
            continue
        os.remove(os.path.join(directory, name))
        gone += 1
    return gone


# Paused 10 November 2026: no new musician pages until the app asks for one
# separately. See the file itself for why. On a server with migration 0414
# the app asks, and this list no longer picks pages (pages_need_their_own_yes);
# while the file exists every person's page still stays out of search.
KEPT_MUSICIANS = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              'musician_pages_kept.txt')
# The same file, for tests that swap KEPT_MUSICIANS for a scratch one.
KEPT_MUSICIANS_REAL = KEPT_MUSICIANS


# The hold stops NEW people's pages. The pages that stay are in search again
# since 18 November 2026 (the owner's decision, with the written yes of the
# person the other page is about): no robots tag, and each is listed in
# sitemap-pages.xml. A page made by its own yes on a server with 0414 stays
# out of search while this file exists: the app's switch says only "Anybody
# can open it", with no search clause (lib/domain/public_by_default.dart), so
# it carries NOINDEX and is left out of sitemap-pages.xml.
NOINDEX = '\n<meta name="robots" content="noindex">'


def people_pages_held():
    """True while musician_pages_kept.txt exists: the hold is on."""
    return os.path.isfile(KEPT_MUSICIANS)


def kept_musicians():
    """The musician pages that may still be written, as 'musician/<x>.html'.

    A missing file stops the run before anything is written or removed:
    reading it as empty would quietly take down every page, and that is not
    this file's decision to make.
    """
    if not os.path.isfile(KEPT_MUSICIANS):
        sys.exit('%s is missing' % KEPT_MUSICIANS)
    with open(KEPT_MUSICIANS, encoding='utf-8') as handle:
        names = [line.strip() for line in handle]
    return {'musician/%s.html' % n for n in names if n and not n.startswith('#')}


def main():
    ref = env('SUPABASE_PROJECT_REF')
    key = env('SUPABASE_ANON_KEY')
    site = env('SITE_DIR')
    if not os.path.isdir(site):
        sys.exit('SITE_DIR %s is not a directory' % site)
    kept, held = kept_musicians(), 0
    by_yes = pages_need_their_own_yes(ref, key)

    songs = rpc(ref, key, 'public_songs', {'in_limit': 2000, 'in_offset': 0})
    people = rpc(ref, key, 'public_musicians',
                 {'in_limit': 2000, 'in_offset': 0})

    written = 0
    keep_songs, keep_people, urls = set(), set(), []

    for row in songs:
        url, markup = song_page(row)
        relative = url[len(ORIGIN) + 1:]
        keep_songs.add(relative)
        urls.append(url)
        if write(site, url, markup):
            written += 1

    for row in people:
        url, _ = musician_page(row)
        relative = url[len(ORIGIN) + 1:]
        if not by_yes and relative not in kept:
            held += 1
            continue
        searchable = relative in kept or not people_pages_held()
        url, markup = musician_page(row, searchable=searchable)
        keep_people.add(relative)
        if searchable:
            urls.append(url)
        if write(site, url, markup):
            written += 1

    # The ShowRoom: nothing while it is closed (its own lock, in the
    # database), and every page of it taken down if it closes again.
    import build_showroom
    urls += build_showroom.publish(ref, key, site)

    removed = sweep(site, 'song', keep_songs) + \
        sweep(site, 'musician', keep_people)

    # The generated half of the sitemap, kept separate from the hand-written
    # one so a bad run can never take the ten real pages down with it.
    # No changefreq and no priority: both are ignored by every search engine
    # and both were saying something we do not know. lastmod is the field
    # that is read, and it wants the date the page's *content* last changed
    # — not the date this job last ran, which is every night whether
    # anything changed or not. Emitting the build date here would be a
    # nightly lie, so nothing is emitted until the row's updated_at is
    # threaded through to this point.
    rows = '\n'.join('  <url><loc>%s</loc></url>' % u for u in sorted(urls))
    with open(os.path.join(site, 'sitemap-pages.xml'), 'w',
              encoding='utf-8', newline='') as handle:
        handle.write(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + rows + ('\n' if rows else '') + '</urlset>\n')

    print('songs: %d  musicians: %d  written: %d  removed: %d'
          % (len(songs), len(people), written, removed))
    if by_yes:
        print('people: by their own yes')
    else:
        print('held: %d (waiting for the web-page choice)' % held)
    if not urls and not keep_people:
        print('nothing to publish yet — no song is on the showcase and '
              'nobody discoverable has said what they play')


if __name__ == '__main__':
    main()
