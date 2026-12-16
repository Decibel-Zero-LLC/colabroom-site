# -*- coding: utf-8 -*-
"""Build the ShowRoom's pages for colabroom.com: the list, one page per song
and the client page.

The ShowRoom is where musicians let people use their songs and beats in a
project (the artists are the seller; CoLabRoom is the marketplace). Its plan
is design/showroom-build-2026-12-14/BUILD-PLAN.md, slices 7, 8, 9 and 9b.

**Closed is the default, and opening is one setting.** The setting is the
database's own lock, private.showroom_open(), read here through
public.showroom_state() (migration 0680 in CoLabRoom-Flutter). While it is
false, or the function is not on the server yet, the nightly run writes no
ShowRoom page at all and takes away any it finds, so closing again also
takes the pages down. Nothing on the hand-written site links to /showroom/
and neither sitemap names it (tools/test_showroom.py holds both).

**Fixtures never reach the site.** `--fixture` builds the same pages from a
made-up file into a folder outside this checkout, every page with noindex,
for review with `tools/preview.py --showroom <folder>`. It refuses a folder
inside this repository, so a fixture page cannot be committed by accident.

What the database answers (public.showroom_songs, anon, nothing while
closed), one row per song that is in:

    id            uuid
    title         text
    kind          'song' or 'beat'
    people        [{"name": credit name, "wrote": bool, "played": bool}]
    feel_words    up to three words of the band's own
    suits         up to four keys of 0408's fixed list
    vocals        'sung', 'instrumental', 'both' or null
    seconds       length of the song's mix
    tempo_bpm     beats a minute, when kept
    musical_key   'D major', when kept
    prices        {"study"|"own"|"client": {"mode": "price"|"free"|...,
                   "cents": int|null}}
    preview_path  the preview's path in the public showroom-previews bucket
                  (slice 5), never the full file's
    preview_seconds  the preview's own length
    ask_on        whether the artists take questions (slice 9b's switch)
    listed_at     when it came in
    changed_at    when what the page shows last changed

and public.showroom_state() answers {"open": bool, "selling": bool}.
"""
import argparse
import html
import json
import math
import os
import re
import shutil
import struct
import sys
import wave

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import build_public_pages as site  # noqa: E402

ORIGIN = site.ORIGIN
APP = site.APP
FOLDER = 'showroom'
VERSION = '20261214-showroom'
ASSETS = os.path.join(HERE, 'showroom')
NOINDEX = site.NOINDEX

# Where Use it leads (slice 11's checkout page, on this site) and where Ask
# the artist leads (slice 9b's app side: sign in or make a free account,
# then the question box with the song attached). Each gets the song's id.
USE_IT = '/showroom/use/?song=%s'
ASK = APP + '/showroom/ask/%s'

# 0408's uses, as the buyer reads them.
USES = (('study', 'A school, church or charity'),
        ('own', 'Your own channel'),
        ('client', "A client's project"))

# 0408's fixed list of what a song suits, as keys, with the words the app
# shows and the words the sentence says ("A song for a wedding").
SUITS = (('weddings', 'Weddings', 'a wedding'),
         ('travel', 'Travel', 'travel'),
         ('family', 'Family', 'family'),
         ('film', 'Film', 'a film'),
         ('brand', 'Brand', 'a brand'),
         ('church', 'Church', 'church'),
         ('sport', 'Sport', 'sport'),
         ('kids', 'Kids', 'kids'),
         ('documentary', 'Documentary', 'a documentary'),
         ('podcast', 'Podcast', 'a podcast'))
SUIT_WORD = {key: word for key, word, _ in SUITS}

VOICE = {'sung': 'Sung', 'instrumental': 'Instrumental', 'both': 'Sung and instrumental'}


def e(text):
    return site.e(text)


# ---------------------------------------------------------------------------
# Reading a row
# ---------------------------------------------------------------------------

def dollars(cents):
    if cents % 100:
        return '${:,.2f}'.format(cents / 100)
    return '${:,}'.format(cents // 100)


def short(song_id):
    """The 8 characters a client link carries for a song."""
    return re.sub(r'[^0-9a-f]', '', str(song_id).lower())[:8]


def names(people):
    found = [p['name'] for p in people]
    if len(found) <= 2:
        return ' and '.join(found)
    return ', '.join(found[:-1]) + ' and ' + found[-1]


def clean(row, preview_base=None):
    """One database row as the pages read it, or None if it cannot be shown.

    A row with no title, nobody named or nothing to play is left out: a page
    about a song nobody can hear is a page about a title.
    """
    song_id = str(row.get('id') or '').strip()
    title = ' '.join(str(row.get('title') or '').split())
    people = []
    for person in row.get('people') or []:
        name = ' '.join(str((person or {}).get('name') or '').split())
        if name:
            people.append({'name': name, 'wrote': bool(person.get('wrote')),
                           'played': bool(person.get('played'))})
    preview = row.get('preview_url')
    if not preview and row.get('preview_path') and preview_base:
        preview = preview_base.rstrip('/') + '/' + str(row['preview_path']).lstrip('/')
    if not (re.fullmatch(r'[0-9a-fA-F-]{8,}', song_id) and title and people and preview):
        return None
    if not (preview.startswith('https://') or preview.startswith('/')):
        return None

    uses = []
    for key, words in USES:
        price = (row.get('prices') or {}).get(key) or {}
        if price.get('mode') == 'free':
            uses.append({'use': key, 'words': words, 'cents': 0})
        elif price.get('mode') == 'price' and isinstance(price.get('cents'), int) \
                and price['cents'] >= 500:
            uses.append({'use': key, 'words': words, 'cents': price['cents']})
    if not uses:
        return None
    cents = sorted({u['cents'] for u in uses})

    suits = [s for s in (row.get('suits') or []) if s in SUIT_WORD][:4]
    feel = [' '.join(str(w).split()).lower() for w in (row.get('feel_words') or []) if str(w).strip()][:3]
    seconds = row.get('seconds')
    seconds = int(seconds) if isinstance(seconds, (int, float)) and seconds > 0 else None
    bpm = row.get('tempo_bpm')
    bpm = int(round(bpm)) if isinstance(bpm, (int, float)) and 20 <= bpm <= 400 else None
    return {
        'id': song_id.lower(),
        'k': short(song_id),
        'slug': site.slug(title, song_id.lower().replace('-', '')),
        'title': title,
        'kind': 'beat' if row.get('kind') == 'beat' else 'song',
        'people': people,
        'feel': feel,
        'suits': suits,
        'vocals': row.get('vocals') if row.get('vocals') in VOICE else None,
        'seconds': seconds,
        'bpm': bpm,
        'key': ' '.join(str(row.get('musical_key') or '').split()) or None,
        'uses': uses,
        # One price when every use has the same one; the least otherwise.
        'cents': cents[0],
        'one_price': len(cents) == 1,
        'free': cents == [0],
        'preview': preview,
        'ask': bool(row.get('ask_on')),
        'listed': str(row.get('listed_at') or '')[:10],
        'changed': str(row.get('changed_at') or row.get('listed_at') or '')[:10],
    }


def length_words(seconds):
    if not seconds:
        return None
    return '%d:%02d' % (seconds // 60, seconds % 60)


def iso_duration(seconds):
    return 'PT%dM%dS' % (seconds // 60, seconds % 60)


def price_words(song):
    if song['free']:
        return 'Free with credit'
    if song['one_price']:
        return dollars(song['cents'])
    if song['cents'] == 0:
        return 'Free with credit, or paid'
    return 'From ' + dollars(song['cents'])


def credit_line(song):
    return 'Music: “%s” by %s. CoLabRoom ShowRoom.' % (song['title'], names(song['people']))


def kind_word(song):
    return 'beat' if song['kind'] == 'beat' else 'song'


def summary(song):
    """One plain sentence: what it is, how it feels, what it suits."""
    bits = []
    if song['feel']:
        bits.append(', '.join(song['feel']))
    lead = 'A %s %s' % (' '.join(bits), kind_word(song)) if bits else 'A ' + kind_word(song)
    lead = re.sub(r'^A ([aeiou])', r'An \1', lead)
    if song['suits']:
        lead += ' for ' + names([{'name': SUIT_WORD[s].lower()} for s in song['suits']])
    return lead + '.'


# ---------------------------------------------------------------------------
# The shell
# ---------------------------------------------------------------------------

def shell(body, *, title, description, url, schema, robots, og_type='website',
          extra_meta='', config=''):
    """The site's own frame (build_public_pages.HEAD and FOOT), with the
    ShowRoom's stylesheet and script, and no invite button: the header keeps
    Sign in only."""
    head = site.HEAD.replace(
        '\n<a class="cta" href="mailto:beta@colabroom.com?subject=CoLabRoom%20invite">Ask for an invite</a>', '')
    head = head.replace(
        '<script type="application/ld+json">{schema}</script>',
        '<link rel="stylesheet" href="/showroom/showroom.css?v=%s">\n'
        '<script src="/showroom/showroom.js?v=%s" defer></script>{extra_meta}\n'
        '<script type="application/ld+json">{schema}</script>' % (VERSION, VERSION))
    head = head.replace('class="site-redesign record-polish support-site site-fog-page"',
                        'class="site-redesign record-polish support-site site-fog-page showroom-page"{config}')
    return head.format(title=title, description=description, url=url, robots=robots,
                       og_type=og_type, schema=schema, origin=ORIGIN, app=APP,
                       extra_meta=extra_meta, config=config) \
        + body + site.FOOT


def play_button(song, label_prefix='Play'):
    return ('<button class="sr-play" type="button" data-src="{src}" aria-pressed="false" '
            'aria-label="{prefix} {title}" hidden><span class="sr-play-icon" aria-hidden="true"></span></button>'
            ).format(src=e(song['preview']), prefix=e(label_prefix), title=e(song['title']))


def save_button(song):
    return ('<button class="sr-save" type="button" data-save="{k}" aria-pressed="false" '
            'aria-label="Save {title}" hidden>Save</button>').format(k=song['k'], title=e(song['title']))


# ---------------------------------------------------------------------------
# A song's page
# ---------------------------------------------------------------------------

def song_url(song):
    return '%s/%s/%s/' % (ORIGIN, FOLDER, song['slug'])


def song_page(song, *, robots, selling, config=''):
    url = song_url(song)
    who = names(song['people'])
    kind = kind_word(song)
    length = length_words(song['seconds'])
    price = price_words(song)

    description = '%s by %s. %s' % (song['title'], who, summary(song))
    if length:
        description += ' %s.' % length
    if song['free']:
        description += ' Free to use in your project, with credit.'
    elif song['one_price']:
        description += ' Use it in your project for %s.' % dollars(song['cents'])
    elif song['cents'] == 0:
        description += ' Use it in your project, free with credit or paid.'
    else:
        description += ' Use it in your project from %s.' % dollars(song['cents'])

    def offer(cents, name=None):
        found = {'@type': 'Offer', 'price': '%d.%02d' % divmod(cents, 100),
                 'priceCurrency': 'USD', 'eligibleRegion': 'US', 'url': url}
        if name:
            found['name'] = name
        return found
    offers = [offer(song['cents'])] if song['one_price'] else \
        [offer(u['cents'], u['words']) for u in song['uses']]
    recording = {
        '@type': 'MusicRecording',
        'name': song['title'],
        'url': url,
        'description': summary(song),
        'byArtist': [{'@type': 'Person', 'name': p['name']} for p in song['people']],
        'offers': offers if len(offers) > 1 else offers[0],
    }
    if song['seconds']:
        recording['duration'] = iso_duration(song['seconds'])
    if song['free']:
        recording['isAccessibleForFree'] = True
        recording['creditText'] = credit_line(song)
    schema = site.json_for_script({'@context': 'https://schema.org', '@graph': [
        recording,
        {'@type': 'BreadcrumbList', 'itemListElement': [
            {'@type': 'ListItem', 'position': 1, 'name': 'ShowRoom', 'item': ORIGIN + '/showroom/'},
            {'@type': 'ListItem', 'position': 2, 'name': song['title'], 'item': url}]},
    ]})

    facts = []
    if length:
        facts.append(('Length', length))
    if song['bpm']:
        facts.append(('Tempo', '%d BPM' % song['bpm']))
    if song['key']:
        facts.append(('Key', song['key']))
    if song['vocals']:
        facts.append(('Voice', VOICE[song['vocals']]))
    if song['suits']:
        facts.append(('For', ', '.join(SUIT_WORD[s] for s in song['suits'])))
    facts_html = ''.join('<div><dt>%s</dt><dd>%s</dd></div>' % (e(a), e(b)) for a, b in facts)

    def role(p):
        if p['wrote'] and p['played']:
            return 'Wrote and played'
        return 'Wrote' if p['wrote'] else 'Played'
    people_html = ''.join('<li><b>%s</b><span>%s</span></li>' % (e(p['name']), role(p))
                          for p in song['people'])

    use_it = ''
    if selling:
        use_it = ('<a class="cta sr-use" href="{href}" aria-label="Use it: {title}, {price}">Use it</a>'
                  .format(href=e(USE_IT % song['id']), title=e(song['title']), price=e(price)))

    uses_html = ''
    if not song['one_price']:
        uses_html = ('<details class="sr-uses"><summary>Different prices for different uses</summary><dl>%s</dl></details>'
                     % ''.join('<div><dt>%s</dt><dd>%s</dd></div>'
                               % (e(u['words']), 'Free with credit' if u['cents'] == 0 else dollars(u['cents']))
                               for u in song['uses']))

    credit = ''
    if song['cents'] == 0:
        credit = ('<li>Free with credit: put this where credits go. <q class="sr-credit">%s</q></li>'
                  % e(credit_line(song)))

    ask = ''
    if song['ask']:
        ask = ('<a class="cta quiet sr-ask" href="{href}" aria-label="Ask the artist about {title}">Ask the artist</a>'
               .format(href=e(ASK % song['id']), title=e(song['title'])))

    body = """
  <article class="page sr-song" data-song="{id}" data-k="{k}">
    <p class="eyebrow"><a href="/showroom/">ShowRoom</a></p>
    <h1>{title}</h1>
    <p class="lede sr-by">by {who}</p>
    <div class="sr-listen">
      {play}
      <div class="sr-listen-text"><p class="sr-sum">{summary}</p><p class="sr-meta">Preview{length_bit}</p></div>
      <audio class="sr-audio" controls preload="none" src="{src}"><a href="{src}">Listen to the preview</a></audio>
    </div>
    <section class="sr-buy" aria-labelledby="price-{k}">
      <p class="sr-price" id="price-{k}">{price}</p>
      <div class="sr-actions">{use_it}{ask}{save}</div>
      {uses}
    </section>
    <section class="sr-licence" aria-labelledby="licence-{k}">
      <h2 id="licence-{k}">Use it in your project</h2>
      <ul>
        <li>Put it in one project of yours, or one you make for a client: a video, film, podcast, stream, wedding film, or a school or church piece.</li>
        <li>Online anywhere, for good. You can earn from it.</li>
        <li>Not for TV, cinema, radio, games or paid ads, and not for releasing as music or making a new song from it.</li>
        {credit}
        <li>The {kind} stays theirs. Others can use it too.</li>
      </ul>
    </section>
    <section class="sr-about" aria-labelledby="about-{k}">
      <h2 id="about-{k}">About the {kind}</h2>
      <dl class="sr-facts">{facts}</dl>
      <ul class="sr-people" aria-label="Who made it">{people}</ul>
    </section>
    <p class="sr-gone" role="status" hidden>This {kind} has left the ShowRoom.</p>
    <p class="sr-back"><a href="/showroom/">All songs and beats</a></p>
  </article>
""".format(id=e(song['id']), k=song['k'], title=e(song['title']), who=e(who),
           play=play_button(song), summary=e(summary(song)),
           length_bit=e(' · ' + length) if length else '', src=e(song['preview']),
           price=e(price), use_it=use_it, ask=ask, save=save_button(song), uses=uses_html,
           credit=credit, kind=kind, facts=facts_html, people=people_html)

    extra = '\n<meta property="og:audio" content="%s">' % e(song['preview'])
    if song['seconds']:
        extra += '\n<meta property="music:duration" content="%d">' % song['seconds']
    return url, shell(body, title=e('%s by %s · ShowRoom · CoLabRoom' % (song['title'], who)),
                      description=e(description), url=url, schema=schema, robots=robots,
                      og_type='music.song', extra_meta=extra, config=config)


# ---------------------------------------------------------------------------
# The list, and the search file it reads
# ---------------------------------------------------------------------------

LIST_TITLE = 'ShowRoom: songs and beats for your project · CoLabRoom'
LIST_DESCRIPTION = ('Songs and beats from the musicians who made them. Listen, '
                    'pick one, and use it in your video, film or podcast.')


def row_html(song):
    bits = [e(', '.join(song['feel']))] if song['feel'] else []
    if song['seconds']:
        bits.append(e(length_words(song['seconds'])))
    if song['kind'] == 'beat':
        bits.insert(0, 'Beat')
    return ('<li class="sr-row" data-k="{k}">{play}'
            '<a class="sr-row-main" href="/showroom/{slug}/"><b>{title}</b><span class="sr-row-by">{who}</span>'
            '<span class="sr-row-meta">{meta}</span></a>'
            '<span class="sr-row-price">{price}</span>{save}</li>').format(
        k=song['k'], play=play_button(song), slug=song['slug'], title=e(song['title']),
        who=e(names(song['people'])), meta=' · '.join(bits), price=e(price_words(song)),
        save=save_button(song))


def search_entry(song):
    """What showroom.js ranks and draws. No counts of anything."""
    return {'k': song['k'], 'id': song['id'], 'slug': song['slug'], 't': song['title'],
            'by': [p['name'] for p in song['people']], 'kind': song['kind'],
            'feel': song['feel'], 'suits': song['suits'], 'v': song['vocals'],
            's': song['seconds'], 'c': song['cents'], 'one': song['one_price'],
            'p': song['preview'], 'at': song['listed']}


def newest(songs):
    return sorted(songs, key=lambda s: (s['listed'], s['id']), reverse=True)


def list_page(songs, *, robots, config=''):
    url = ORIGIN + '/showroom/'
    options = ''.join('<option value="%s">%s</option>' % (key, e(said)) for key, _, said in SUITS)
    schema = site.json_for_script({'@context': 'https://schema.org', '@type': 'CollectionPage',
                                   'name': 'ShowRoom', 'url': url,
                                   'description': LIST_DESCRIPTION})
    rows = ''.join(row_html(s) for s in newest(songs))
    body = """
  <article class="page sr-list">
    <p class="eyebrow">ShowRoom</p>
    <h1>Music for your project.</h1>
    <p class="lede">Songs and beats, straight from the people who made them.</p>
    <form class="sr-find" role="search" aria-label="Find a song or beat" hidden>
      <p class="sr-sentence">
        <span>A</span>
        <select name="kind" aria-label="Song or beat"><option value="">song or beat</option><option value="song">song</option><option value="beat">beat</option></select>
        <span>for</span>
        <select name="for" aria-label="For"><option value="">any project</option>{options}</select>
        <span>that feels</span>
        <input name="q" type="search" placeholder="warm, bright, a name" aria-label="How it feels, a title or a name" autocomplete="off">
        <span>about</span>
        <select name="len" aria-label="Length"><option value="">any length</option><option value="30">30 seconds</option><option value="60">a minute</option><option value="120">two minutes</option><option value="180">three minutes</option><option value="240">four minutes</option></select>
      </p>
      <details class="sr-filter">
        <summary>Filter</summary>
        <div class="sr-filter-body">
          <label>Voice <select name="v"><option value="">Any</option><option value="sung">Sung</option><option value="instrumental">Instrumental</option></select></label>
          <label>Price <select name="price"><option value="">Any</option><option value="free">Free with credit</option><option value="2500">Up to $25</option><option value="10000">Up to $100</option></select></label>
          <label>Order <select name="sort"><option value="fit">Best fit</option><option value="new">Newest</option><option value="short">Shortest</option></select></label>
        </div>
      </details>
    </form>
    <section class="sr-saved" aria-labelledby="saved-head" hidden>
      <h2 id="saved-head">Saved</h2>
      <ul class="sr-rows sr-saved-rows"></ul>
      <div class="sr-client">
        <label for="client-note">A note for your client</label>
        <textarea id="client-note" rows="2" maxlength="400" placeholder="Three ideas for the opening"></textarea>
        <div class="sr-actions"><button class="cta" type="button" data-share-client>Share with a client</button><a class="sr-client-link" href="/showroom/for/" hidden>Open the client page</a></div>
        <p class="sr-shared" role="status"></p>
      </div>
    </section>
    <ol class="sr-rows sr-results" aria-label="Songs and beats">{rows}</ol>
    <p class="sr-empty" role="status" hidden>Nothing fits that. Try fewer words.</p>
    <p class="sr-more-wrap"><button class="cta quiet sr-more" type="button" hidden>More</button></p>
  </article>
""".format(options=options, rows=rows)
    return url, shell(body, title=e(LIST_TITLE), description=e(LIST_DESCRIPTION), url=url,
                      schema=schema, robots=robots, config=config)


def client_page(config=''):
    """Songs someone picked for a client: listen only, no prices, never in
    search. The link carries only the songs' short ids."""
    url = ORIGIN + '/showroom/for/'
    schema = site.json_for_script({'@context': 'https://schema.org', '@type': 'WebPage',
                                   'name': 'Picked for you', 'url': url})
    body = """
  <article class="page sr-list sr-for">
    <p class="eyebrow">ShowRoom</p>
    <h1>Picked for you.</h1>
    <p class="lede">Have a listen.</p>
    <ol class="sr-rows sr-picked" aria-label="Picked songs"></ol>
    <p class="sr-empty" role="status" hidden>These songs have left the ShowRoom.</p>
    <noscript><p class="lede">These need JavaScript to play. <a href="/showroom/">Open the ShowRoom</a>.</p></noscript>
  </article>
"""
    return url, shell(body, title=e('Picked for you · ShowRoom · CoLabRoom'),
                      description=e('Songs picked for you in the CoLabRoom ShowRoom.'),
                      url=url, schema=schema, robots=NOINDEX, config=config)


# ---------------------------------------------------------------------------
# Use it, the licence and the check (slices 11, 13, 14): three pages that are
# never in search. Each is drawn whole and does nothing until the page's own
# settings name where to send it (config): a page built from a fixture, or
# while selling is off, says so and sends nothing.
# ---------------------------------------------------------------------------

# The pages that are never in search and never in a sitemap.
NEVER_SEARCHED = ('for', 'use', 'licence', 'check')

BUY_SCRIPT = '<script src="/showroom/showroom-buy.js?v=%s" defer></script>' % VERSION

# The buyer's country (0886, fixer 9c): sent with every Use it, and the
# database refuses anything but US before an order or Stripe is touched.
COUNTRIES = (('US', 'United States'), ('XX', 'Somewhere else'))


def use_page(config=''):
    url = ORIGIN + '/showroom/use/'
    schema = site.json_for_script({'@context': 'https://schema.org', '@type': 'WebPage',
                                   'name': 'Use it', 'url': url})
    uses = ''.join('<option value="%s"%s>%s</option>' % (key, ' selected' if key == 'own' else '', e(words))
                   for key, words in USES)
    countries = ''.join('<option value="%s">%s</option>' % (key, e(words)) for key, words in COUNTRIES)
    body = """
  <article class="page sr-use-page">
    <p class="eyebrow">ShowRoom</p>
    <h1 class="sr-use-title">Use it</h1>
    <p class="lede sr-use-price" aria-live="polite"></p>
    <p class="sr-later" role="status">Buying opens later.</p>
    <form class="sr-buy" novalidate hidden>
      <label>How you will use it <select name="use">{uses}</select></label>
      <label>Your project's name <input name="project" maxlength="200" required autocomplete="off"></label>
      <label>Your name <input name="name" maxlength="200" required autocomplete="name"></label>
      <label>Company, if any <input name="company" maxlength="200" autocomplete="organization"></label>
      <label>Your town <input name="town" maxlength="200" required autocomplete="address-level2"></label>
      <label>Where you are <select name="country">{countries}</select></label>
      <label>Your email <input name="email" type="email" maxlength="320" required autocomplete="email"></label>
      <label class="sr-tick"><input type="checkbox" name="adult"> I&#39;m an adult, or buying for a company</label>
      <label class="sr-tick"><input type="checkbox" name="licence"> I&#39;ve read the licence and agree to it</label>
      <label class="sr-tick sr-credit" hidden><input type="checkbox" name="credit"> I&#39;ll credit the song where people see it</label>
      <p class="sr-said" role="alert"></p>
      <button class="cta" type="submit">Use it</button>
    </form>
    <p class="sr-back"><a href="/showroom/">All songs and beats</a></p>
  </article>
  {script}
""".format(uses=uses, countries=countries, script=BUY_SCRIPT)
    return url, shell(body, title=e('Use it · ShowRoom · CoLabRoom'),
                      description=e('Use a song from the CoLabRoom ShowRoom in your project.'),
                      url=url, schema=schema, robots=NOINDEX, config=config)


def licence_page(config=''):
    """The buyer's licence: the link's secret is after the # and is sent only
    to the licence function, never in an address."""
    url = ORIGIN + '/showroom/licence/'
    schema = site.json_for_script({'@context': 'https://schema.org', '@type': 'WebPage',
                                   'name': 'Your licence', 'url': url})
    body = """
  <article class="page sr-licence-page">
    <p class="eyebrow">ShowRoom</p>
    <h1>Your licence</h1>
    <p class="lede sr-said" role="status">Opening your licence.</p>
    <section class="sr-held" hidden aria-label="The licence">
      <dl class="sr-facts">
        <div><dt>Licence</dt><dd class="sr-number"></dd></div>
        <div><dt>Song</dt><dd class="sr-song"></dd></div>
        <div><dt>Use</dt><dd class="sr-use"></dd></div>
        <div><dt>Project</dt><dd class="sr-project"></dd></div>
      </dl>
      <p class="sr-stands"></p>
      <h2>Your files</h2>
      <ul class="sr-files"></ul>
      <p><button class="cta sr-print" type="button">Print the certificate</button></p>
      <h2>The licence's words</h2>
      <pre class="sr-words"></pre>
      <p>Anyone can check this licence at <a href="/showroom/check/">colabroom.com/showroom/check/</a>.</p>
      <p>You can have your money back within 14 days if you haven&#39;t downloaded the full files. Write to us from the email you bought with.</p>
    </section>
    <form class="sr-again" novalidate>
      <h2>Lost your link?</h2>
      <label>Your email <input name="email" type="email" maxlength="320" required autocomplete="email"></label>
      <button class="cta" type="submit">Send me new links</button>
      <p class="sr-again-said" role="status"></p>
    </form>
  </article>
  {script}
""".format(script=BUY_SCRIPT)
    return url, shell(body, title=e('Your licence · ShowRoom · CoLabRoom'),
                      description=e('Your licence from the CoLabRoom ShowRoom.'),
                      url=url, schema=schema, robots=NOINDEX, config=config)


def check_page(config=''):
    """Anybody: a licence's song, use, date and whether it stands. Never the
    buyer or the price (public.showroom_check)."""
    url = ORIGIN + '/showroom/check/'
    schema = site.json_for_script({'@context': 'https://schema.org', '@type': 'WebPage',
                                   'name': 'Check a licence', 'url': url})
    body = """
  <article class="page sr-check-page">
    <p class="eyebrow">ShowRoom</p>
    <h1>Check a licence</h1>
    <form class="sr-check" novalidate>
      <label>The licence's number <input name="number" maxlength="20" placeholder="CR-XXXX-XXXX" autocomplete="off" required></label>
      <button class="cta" type="submit">Check</button>
    </form>
    <p class="lede sr-said" role="status"></p>
    <dl class="sr-facts sr-found" hidden>
      <div><dt>Song</dt><dd class="sr-song"></dd></div>
      <div><dt>Use</dt><dd class="sr-use"></dd></div>
      <div><dt>Since</dt><dd class="sr-date"></dd></div>
    </dl>
  </article>
  {script}
""".format(script=BUY_SCRIPT)
    return url, shell(body, title=e('Check a licence · ShowRoom · CoLabRoom'),
                      description=e('Check a licence from the CoLabRoom ShowRoom.'),
                      url=url, schema=schema, robots=NOINDEX, config=config)


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------

def check_config(ref, key, selling=False):
    """Where the pages send things: the still-in check every page makes on
    load (public.showroom_still_in), the licence check and the licence
    function; and, only while selling is on, the checkout."""
    if not ref or not key:
        return ''
    base = 'https://%s.supabase.co' % e(ref)
    found = (' data-check="%s/rest/v1/rpc/showroom_still_in" data-key="%s"'
             ' data-licence-check="%s/rest/v1/rpc/showroom_check"'
             ' data-licence="%s/functions/v1/showroom-licence"' % (base, e(key), base, base))
    if selling:
        found += ' data-buy="%s/functions/v1/showroom-checkout"' % base
    return found


def render(rows, *, indexable, selling, preview_base=None, config=''):
    """Every ShowRoom file as {relative path: text}, and the URLs a sitemap
    may list (none unless indexable)."""
    songs, seen = [], set()
    for row in rows:
        song = clean(row, preview_base)
        if not song:
            continue
        if song['k'] in seen:
            # Two songs sharing the first 8 characters of their id: the
            # client link could not tell them apart, so the later one waits
            # for the next build rather than being mistaken for the other.
            continue
        seen.add(song['k'])
        songs.append(song)
    robots = '' if indexable else NOINDEX
    files, urls = {}, []
    url, markup = list_page(songs, robots=robots, config=config)
    files['showroom/index.html'] = markup
    if songs:
        urls.append(url)
    for song in songs:
        url, markup = song_page(song, robots=robots, selling=selling, config=config)
        files['showroom/%s/index.html' % song['slug']] = markup
        urls.append(url)
    _, markup = client_page(config=config)
    files['showroom/for/index.html'] = markup
    for name, page in (('use', use_page), ('licence', licence_page), ('check', check_page)):
        _, markup = page(config=config)
        files['showroom/%s/index.html' % name] = markup
    files['showroom/songs.json'] = json.dumps([search_entry(s) for s in newest(songs)],
                                              ensure_ascii=False, separators=(',', ':'))
    for name in ('showroom.css', 'showroom.js', 'showroom-buy.js'):
        with open(os.path.join(ASSETS, name), encoding='utf-8') as handle:
            files['showroom/' + name] = handle.read()
    return files, (urls if indexable else []), songs


def write_all(out, files):
    """Replace out/showroom with exactly these files: a song that left takes
    its page with it."""
    target = os.path.join(out, FOLDER)
    if os.path.isdir(target):
        shutil.rmtree(target)
    for relative, text in files.items():
        path = os.path.join(out, *relative.split('/'))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8', newline='') as handle:
            handle.write(text)


def take_down(site_dir):
    """Closed: no ShowRoom page stands on the site."""
    target = os.path.join(site_dir, FOLDER)
    if os.path.isdir(target):
        shutil.rmtree(target)
        return True
    return False


def state(ref, key):
    """{'open': bool, 'selling': bool}; closed when the server has no such
    function yet, or answers anything else."""
    answer = site.rpc(ref, key, 'showroom_state', {}, missing_ok=True)
    if not isinstance(answer, dict):
        return {'open': False, 'selling': False}
    return {'open': answer.get('open') is True, 'selling': answer.get('selling') is True}


def publish(ref, key, site_dir):
    """The nightly step, called by build_public_pages.main(). Answers the
    ShowRoom URLs for sitemap-pages.xml: none while closed."""
    now = state(ref, key)
    if not now['open']:
        gone = take_down(site_dir)
        print('showroom: closed%s' % (' (pages taken down)' if gone else ''))
        return []
    rows = site.rpc(ref, key, 'showroom_songs', {'in_limit': 2000, 'in_offset': 0})
    base = 'https://%s.supabase.co/storage/v1/object/public/showroom-previews' % ref
    files, urls, songs = render(rows or [], indexable=True, selling=now['selling'],
                                preview_base=base, config=check_config(ref, key, now['selling']))
    write_all(site_dir, files)
    print('showroom: open, %d songs' % len(songs))
    return urls


# ---------------------------------------------------------------------------
# Fixtures, for review only
# ---------------------------------------------------------------------------

def inside_repo(path):
    real = os.path.realpath(path)
    return real == ROOT or real.startswith(ROOT + os.sep)


def tone(path, seconds=6, rate=22050):
    """A quiet made-up chord for the fixture previews: no recording of anyone."""
    with wave.open(path, 'wb') as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        frames = bytearray()
        for i in range(seconds * rate):
            t = i / rate
            fade = min(1.0, t * 4, (seconds - t) * 2)
            value = sum(math.sin(2 * math.pi * f * t) for f in (220.0, 277.18, 329.63)) / 3
            frames += struct.pack('<h', int(value * fade * 5000))
        out.writeframes(bytes(frames))


FIRST = ('Ada', 'Bram', 'Cleo', 'Dov', 'Esme', 'Finn', 'Gus', 'Hollis', 'Ines', 'Juno',
         'Kit', 'Lark', 'Milo', 'Nell', 'Otto', 'Pia', 'Quin', 'Rue', 'Sol', 'Tess')
LAST = ('Example', 'Madeup', 'Pretend', 'Sample', 'Fixture', 'Stand-in', 'Testwood', 'Placeholder')
WORDS = ('warm', 'bright', 'slow', 'hopeful', 'dark', 'gentle', 'driving', 'dreamy', 'bold',
         'quiet', 'sunny', 'tender', 'restless', 'calm', 'big')
TITLE_A = ('Paper', 'Lantern', 'Harbour', 'Orchard', 'Window', 'Copper', 'Meadow', 'Signal',
           'Porch', 'Rooftop', 'Ferry', 'Kettle', 'Compass', 'Velvet', 'Tidal', 'Morning')
TITLE_B = ('Light', 'Song', 'Road', 'Hours', 'Weather', 'Steps', 'Morning', 'Glow', 'Line',
           'Echo', 'Shore', 'Drive', 'Room', 'Field', 'Static', 'Sky')


def many(count):
    """[count] made-up songs, the same every time, for the calm-at-scale check."""
    rows = []
    for n in range(count):
        def pick(seq, salt):
            return seq[(n * 7 + salt * 13 + n // len(seq)) % len(seq)]
        people = [{'name': '%s %s' % (pick(FIRST, k + 1), pick(LAST, k + 2)),
                   'wrote': k == 0, 'played': k != 0 or n % 2 == 0}
                  for k in range(1 + n % 3)]
        cents = (0, 500, 1500, 2500, 4000, 9900)[n % 6]
        price = {'mode': 'free'} if cents == 0 else {'mode': 'price', 'cents': cents}
        rows.append({
            'id': '%08x-0000-4000-8000-%012x' % (0x10000000 + n * 2654435761 % 0xEFFFFFFF, n),
            'title': '%s %s' % (pick(TITLE_A, 3), pick(TITLE_B, 5)),
            'kind': 'beat' if n % 5 == 0 else 'song',
            'people': people,
            'feel_words': [pick(WORDS, 1), pick(WORDS, 4)],
            'suits': [SUITS[(n + i) % len(SUITS)][0] for i in range(1 + n % 3)],
            'vocals': 'instrumental' if n % 5 == 0 else ('sung', 'both', 'instrumental')[n % 3],
            'seconds': 25 + (n * 37) % 260,
            'tempo_bpm': 70 + (n * 11) % 80,
            'musical_key': None,
            'prices': {u: price for u, _ in USES},
            'preview_url': '/showroom/fixture-preview.wav',
            'ask_on': n % 4 != 0,
            'listed_at': '2027-01-%02d' % (1 + n % 28),
        })
    return rows


def build_fixture(fixture, out, *, count=0, selling=False):
    if inside_repo(out):
        sys.exit('A fixture build stays outside this repository: %s' % out)
    with open(fixture, encoding='utf-8') as handle:
        rows = json.load(handle)['songs']
    rows = rows + many(count)
    files, urls, songs = render(rows, indexable=False, selling=selling)
    assert urls == []
    write_all(out, files)
    tone(os.path.join(out, FOLDER, 'fixture-preview.wav'))
    print('fixture: %d songs written to %s (every page noindex)' % (len(songs), os.path.join(out, FOLDER)))
    return songs


def main(argv=None):
    parser = argparse.ArgumentParser(description='Build the ShowRoom from a fixture, for review only.')
    parser.add_argument('--fixture', default=os.path.join(ASSETS, 'fixture.json'))
    parser.add_argument('--out', required=True, help='a folder outside this repository')
    parser.add_argument('--many', type=int, default=0, help='add this many made-up songs')
    parser.add_argument('--selling', action='store_true', help='draw Use it, as once selling is on')
    args = parser.parse_args(argv)
    build_fixture(args.fixture, args.out, count=args.many, selling=args.selling)


if __name__ == '__main__':
    main()
