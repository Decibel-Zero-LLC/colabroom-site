"""The ShowRoom stays closed until its one setting opens it, and its pages keep
the site's rules when it does.

Run from the repository root:
    python3 -m unittest discover -s tools -p "test_*.py"

Made-up rows, throwaway folders, a pretend server: no network, no
production read. The one setting is the database's lock,
private.showroom_open(), read through public.showroom_state() (0680).
"""
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import build_public_pages as generator
import build_showroom as showroom
from test_a11y import Page
from test_head import Head, ICON_LINKS, NEVER
from test_voice import GONE, STIFF, Seen, flat

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / 'tools' / 'showroom' / 'fixture.json'
ATTACK = '</script><script>void 0</script><img src=x onerror=void(0)> & <雪>'

# Words never on a ShowRoom page: no beta or test talk, no old working name,
# no scoreboard.
NEVER_SAID = GONE + ('coming soon', 'test', 'cleared', 'draft', 'top ', 'popular',
                     'best-selling', 'bestseller', 'trending', 'sold', 'sales', 'plays',
                     'rating', 'stars', '★')

# schema.org, checked on its type pages (inherited properties included).
THING = {'name', 'url', 'description'}
CREATIVE_WORK = THING | {'byArtist', 'duration', 'offers', 'isAccessibleForFree', 'creditText'}
VOCABULARY = {
    'MusicRecording': CREATIVE_WORK,
    'Person': THING,
    'Offer': THING | {'price', 'priceCurrency', 'eligibleRegion'},
    'BreadcrumbList': THING | {'itemListElement'},
    'ListItem': THING | {'item', 'position'},
    'CollectionPage': THING,
    'WebPage': THING,
}


def fixture_rows():
    return json.loads(FIXTURE.read_text(encoding='utf-8'))['songs']


def html_files(files):
    return {name: text for name, text in files.items() if name.endswith('.html')}


def nodes(value):
    if isinstance(value, list):
        for item in value:
            yield from nodes(item)
    elif isinstance(value, dict):
        if '@type' in value:
            yield value
        for key, item in value.items():
            if not key.startswith('@'):
                yield from nodes(item)


class Server:
    """A pretend Supabase: what showroom_state and showroom_songs answer."""

    def __init__(self, state, songs=()):
        self.state = state
        self.songs = list(songs)
        self.asked = []

    def rpc(self, ref, key, fn, payload, missing_ok=False):
        self.asked.append(fn)
        if fn == 'showroom_state':
            assert missing_ok, 'a server without the ShowRoom must not stop the run'
            return self.state
        if fn == 'showroom_songs':
            return self.songs
        if fn == 'web_pages_need_their_own_yes':
            return None
        return []


def db_rows():
    rows = []
    for row in fixture_rows():
        row = dict(row)
        row.pop('preview_url')
        row['preview_path'] = '%s/preview-1.mp3' % row['id']
        rows.append(row)
    return rows


class ClosedTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.site = Path(self.folder.name)

    def publish(self, server):
        with mock.patch.object(generator, 'rpc', server.rpc), redirect_stdout(io.StringIO()):
            return showroom.publish('ref', 'key', str(self.site))

    def test_a_server_without_the_showroom_writes_nothing(self):
        server = Server(None, db_rows())
        self.assertEqual(self.publish(server), [])
        self.assertFalse((self.site / 'showroom').exists())
        self.assertNotIn('showroom_songs', server.asked, 'closed never even asks for songs')

    def test_closed_writes_nothing_even_if_rows_came_back(self):
        for state in ({'open': False, 'selling': True}, {'open': 'true'}, [], 'open', {}):
            with self.subTest(state=state):
                server = Server(state, db_rows())
                self.assertEqual(self.publish(server), [])
                self.assertFalse((self.site / 'showroom').exists())
                self.assertNotIn('showroom_songs', server.asked)

    def test_closing_again_takes_every_page_down(self):
        self.publish(Server({'open': True, 'selling': False}, db_rows()))
        self.assertTrue((self.site / 'showroom' / 'index.html').is_file())
        self.publish(Server({'open': False, 'selling': False}))
        self.assertFalse((self.site / 'showroom').exists())

    def test_opening_is_the_one_setting(self):
        urls = self.publish(Server({'open': True, 'selling': False}, db_rows()))
        songs = sorted(p.parent.name for p in (self.site / 'showroom').glob('*/index.html')
                       if p.parent.name not in showroom.NEVER_SEARCHED)
        self.assertEqual(len(songs), len(fixture_rows()))
        self.assertEqual(len(urls), len(songs) + 1)
        self.assertIn('https://colabroom.com/showroom/', urls)
        for path in (self.site / 'showroom').rglob('*.html'):
            markup = path.read_text(encoding='utf-8')
            with self.subTest(page=str(path.relative_to(self.site))):
                if path.parent.name in showroom.NEVER_SEARCHED:
                    # A client's picks are never in search.
                    self.assertIn(showroom.NOINDEX.strip(), markup)
                else:
                    self.assertNotIn('noindex', markup)
                self.assertIn('data-check="https://ref.supabase.co/rest/v1/rpc/showroom_still_in"', markup)

    def test_a_song_that_leaves_takes_its_page_with_it(self):
        rows = db_rows()
        self.publish(Server({'open': True, 'selling': False}, rows))
        before = {p.parent.name for p in (self.site / 'showroom').glob('*/index.html')}
        self.publish(Server({'open': True, 'selling': False}, rows[1:]))
        after = {p.parent.name for p in (self.site / 'showroom').glob('*/index.html')}
        self.assertEqual(len(before - after), 1)
        self.assertNotIn(rows[0]['id'], (self.site / 'showroom' / 'songs.json').read_text())

    def test_the_nightly_run_puts_open_pages_in_the_sitemap_and_closed_ones_nowhere(self):
        site = self.site / 'site'
        site.mkdir()
        kept = self.site / 'kept.txt'
        kept.write_text('# none\n', encoding='utf-8')
        for state, expect in (({'open': True, 'selling': False}, True), (None, False)):
            server = Server(state, db_rows())
            env = {'SUPABASE_PROJECT_REF': 'ref', 'SUPABASE_ANON_KEY': 'key', 'SITE_DIR': str(site)}
            with self.subTest(open=expect), mock.patch.object(generator, 'rpc', server.rpc), \
                    mock.patch.object(generator, 'KEPT_MUSICIANS', str(kept)), \
                    mock.patch.dict(os.environ, env), redirect_stdout(io.StringIO()):
                generator.main()
                sitemap = (site / 'sitemap-pages.xml').read_text(encoding='utf-8')
                self.assertEqual('/showroom/' in sitemap, expect)
                self.assertEqual((site / 'showroom').exists(), expect)
                self.assertNotIn('/showroom/for/', sitemap)


class FixtureTest(unittest.TestCase):
    def test_a_fixture_build_refuses_a_folder_inside_the_repository(self):
        for inside in (ROOT, ROOT / 'showroom-preview', ROOT / 'tools' / 'x'):
            with self.subTest(out=str(inside)), self.assertRaises(SystemExit):
                showroom.build_fixture(str(FIXTURE), str(inside))
        self.assertFalse((ROOT / 'showroom-preview').exists())
        self.assertFalse((ROOT / 'tools' / 'x').exists())

    def test_every_fixture_page_carries_noindex_and_offers_no_url_to_a_sitemap(self):
        with tempfile.TemporaryDirectory() as out:
            with redirect_stdout(io.StringIO()):
                songs = showroom.build_fixture(str(FIXTURE), out, count=20, selling=True)
            pages = list((Path(out) / 'showroom').rglob('*.html'))
            self.assertEqual(len(pages), len(songs) + 1 + len(showroom.NEVER_SEARCHED))
            for page in pages:
                with self.subTest(page=page.name):
                    self.assertIn('<meta name="robots" content="noindex">',
                                  page.read_text(encoding='utf-8'))
        files, urls, _ = showroom.render(fixture_rows(), indexable=False, selling=True)
        self.assertEqual(urls, [])

    def test_nothing_of_the_showroom_is_in_the_served_site(self):
        self.assertFalse((ROOT / 'showroom').exists(), 'no ShowRoom page is committed')
        config = (ROOT / '_config.yml').read_text(encoding='utf-8')
        self.assertRegex(config, r'(?m)^  - tools/$', 'templates and fixtures are never served')
        for path in list(ROOT.glob('*.html')) + list(ROOT.glob('*.xml')) + list(ROOT.glob('*.js')) \
                + list(ROOT.glob('*.css')) + list((ROOT / 'musician').glob('*.html')) \
                + [ROOT / 'robots.txt']:
            with self.subTest(file=path.name):
                self.assertNotIn('showroom', path.read_text(encoding='utf-8').lower())


class PagesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rows = fixture_rows()
        attack = dict(rows[0], id='0badc0de-0000-4000-8000-000000000000', title='Title ' + ATTACK,
                      people=[{'name': 'Name ' + ATTACK, 'wrote': True, 'played': True}],
                      feel_words=['warm'])
        cls.files, _, cls.songs = showroom.render(rows + [attack], indexable=True, selling=True)
        cls.closed, _, _ = showroom.render(rows, indexable=True, selling=False)
        cls.pages = html_files(cls.files)

    def test_one_page_per_song_the_list_and_the_client_page(self):
        self.assertEqual(len(self.pages), len(self.songs) + 1 + len(showroom.NEVER_SEARCHED))
        self.assertIn('showroom/index.html', self.pages)
        for name in showroom.NEVER_SEARCHED:
            self.assertIn('showroom/%s/index.html' % name, self.pages)

    def test_accessibility_basics_on_every_page(self):
        for name, markup in self.pages.items():
            page = Page(markup)
            with self.subTest(page=name):
                self.assertEqual(page.lang, 'en')
                self.assertEqual(page.h1, 1)
                self.assertEqual(page.images_without_alt, [])
                self.assertEqual(page.unlabelled(), [])
                self.assertEqual(page.positive_tabindex, [])
            # Every button has words a screen reader says.
            for button in re.findall(r'<button\b([^>]*)>(.*?)</button>', markup, re.S):
                attrs, inner = button
                with self.subTest(page=name, button=attrs[:60]):
                    self.assertTrue('aria-label="' in attrs or re.sub(r'<[^>]+>', '', inner).strip())

    def test_the_head_matches_the_sites_and_the_data_is_schema_org(self):
        for name, markup in self.pages.items():
            head = Head(markup)
            with self.subTest(page=name):
                self.assertEqual(head.links, ICON_LINKS)
                self.assertEqual([m.get('content') for m in head.metas
                                  if m.get('property') == 'og:site_name'], ['CoLabRoom'])
                self.assertEqual(markup.count('<title>'), 1)
                self.assertEqual(len([m for m in head.metas if m.get('name') == 'description']), 1)
                self.assertIn('<link rel="canonical" href="https://colabroom.com/showroom/', markup)
                self.assertNotIn('&amp;amp;', markup)
                for word in NEVER:
                    self.assertNotIn(word, markup)
                for block in head.data:
                    for node in nodes(json.loads(block)):
                        self.assertIn(node['@type'], VOCABULARY)
                        self.assertEqual({k for k in node if not k.startswith('@')}
                                         - VOCABULARY[node['@type']], set())

    def test_a_song_page_is_a_recording_with_an_offer_people_and_a_share_card(self):
        song = next(s for s in self.songs if s['one_price'] and not s['free'])
        markup = self.files['showroom/%s/index.html' % song['slug']]
        data = json.loads(Head(markup).data[0])['@graph']
        recording = data[0]
        self.assertEqual(recording['@type'], 'MusicRecording')
        self.assertEqual(recording['name'], song['title'])
        self.assertEqual(recording['offers']['price'], '%d.%02d' % divmod(song['cents'], 100))
        self.assertEqual(recording['offers']['priceCurrency'], 'USD')
        self.assertEqual(recording['offers']['eligibleRegion'], 'US')
        self.assertEqual([p['name'] for p in recording['byArtist']], [p['name'] for p in song['people']])
        self.assertRegex(recording['duration'], r'^PT\d+M\d+S$')
        self.assertIn('<meta property="og:type" content="music.song">', markup)
        self.assertIn('<meta property="og:audio" content="%s">' % song['preview'], markup)
        self.assertIn('<meta name="twitter:card" content="summary_large_image">', markup)

    def test_free_with_credit_says_the_credit_and_marks_it_free(self):
        song = next(s for s in self.songs if s['free'])
        markup = self.files['showroom/%s/index.html' % song['slug']]
        self.assertIn('Free with credit', markup)
        self.assertIn('Music: “%s” by' % song['title'], markup)
        recording = json.loads(Head(markup).data[0])['@graph'][0]
        self.assertIs(recording['isAccessibleForFree'], True)
        self.assertEqual(recording['offers']['price'], '0.00')

    def test_different_prices_sit_one_tap_away(self):
        song = next(s for s in self.songs if not s['one_price'])
        markup = self.files['showroom/%s/index.html' % song['slug']]
        self.assertIn('<summary>Different prices for different uses</summary>', markup)
        self.assertIn('From $5', markup)

    def test_use_it_is_drawn_only_while_selling_and_never_dead(self):
        for name, markup in html_files(self.closed).items():
            with self.subTest(page=name, selling=False):
                self.assertNotIn('Use it</a>', markup)
        for song in self.songs:
            markup = self.files['showroom/%s/index.html' % song['slug']]
            with self.subTest(song=song['k'], selling=True):
                self.assertIn('href="/showroom/use/?song=%s"' % song['id'], markup)

    def test_ask_the_artist_only_where_they_take_questions_and_never_a_contact(self):
        for song in self.songs:
            markup = self.files['showroom/%s/index.html' % song['slug']]
            with self.subTest(song=song['k']):
                self.assertEqual('>Ask the artist</a>' in markup, song['ask'])
                if song['ask']:
                    self.assertIn('href="https://app.colabroom.com/showroom/ask/%s"' % song['id'], markup)
        for name, markup in self.pages.items():
            body = markup[markup.index('<main'):markup.index('</main>')]
            with self.subTest(page=name):
                self.assertNotIn('mailto:', body)
                self.assertNotIn('tel:', body)
                self.assertIsNone(re.search(r'\(?\d{3}\)?[ .-]\d{3}[ .-]\d{4}', body))
                self.assertIsNone(re.search(r'[\w.+-]+@[\w-]+\.\w', body))
                self.assertNotIn('mailto:beta@', markup, 'no invite button in the header')

    def test_the_voice_holds_and_nothing_counts(self):
        for name, markup in self.pages.items():
            seen = Seen(markup)
            title = re.search(r'<title>(.*?)</title>', markup, re.S).group(1)
            said = flat(seen.words + seen.search + [title]).lower()
            data = ' '.join(Head(markup).data).lower()
            with self.subTest(page=name):
                for phrase in NEVER_SAID:
                    self.assertIsNone(re.search(r'\b' + re.escape(phrase.strip()) + r'\b', said), phrase)
                    self.assertIsNone(re.search(r'\b' + re.escape(phrase.strip()) + r'\b', data), phrase)
                # The shared footer's account-deletion anchor is the site's own.
                self.assertNotIn('beta', markup.lower().replace('href="/#beta"', ''))
                self.assertNotIn('—', said)
                for part in seen.words + seen.search:
                    for stiff in STIFF:
                        self.assertIsNone(re.search(stiff, flat([part]), re.I), part[:60])

    def test_the_search_file_holds_no_counts_and_no_private_facts(self):
        entries = json.loads(self.files['showroom/songs.json'])
        allowed = {'k', 'id', 'slug', 't', 'by', 'kind', 'feel', 'suits', 'v', 's', 'c', 'one', 'p', 'at'}
        for entry in entries:
            self.assertEqual(set(entry), allowed)
        self.assertEqual(len({e['k'] for e in entries}), len(entries))

    def test_authored_text_is_escaped_everywhere(self):
        song = next(s for s in self.songs if s['title'].startswith('Title '))
        markup = self.files['showroom/%s/index.html' % song['slug']]
        self.assertNotIn(ATTACK, markup)
        self.assertNotIn('<img src=x', markup)
        self.assertNotIn('</script><script>', markup)
        self.assertEqual(json.loads(Head(markup).data[0])['@graph'][0]['name'], 'Title ' + ATTACK)

    def test_a_row_with_nothing_to_play_or_nobody_named_is_left_out(self):
        base = fixture_rows()[0]
        for broken in (dict(base, preview_url=None), dict(base, people=[]), dict(base, title=' '),
                       dict(base, prices={}), dict(base, preview_url='javascript:void(0)'),
                       dict(base, prices={u: {'mode': 'price', 'cents': 400} for u in ('study', 'own', 'client')})):
            self.assertIsNone(showroom.clean(broken))

    def test_the_preview_is_the_public_preview_never_the_full_file(self):
        rows = db_rows()
        files, _, songs = showroom.render(
            rows, indexable=True, selling=True,
            preview_base='https://ref.supabase.co/storage/v1/object/public/showroom-previews')
        for song in songs:
            self.assertTrue(song['preview'].startswith(
                'https://ref.supabase.co/storage/v1/object/public/showroom-previews/'))
        for text in files.values():
            self.assertNotIn('showroom-packs', text)

    def test_calm_at_five_hundred_songs(self):
        files, _, songs = showroom.render(fixture_rows() + showroom.many(500),
                                          indexable=False, selling=True)
        self.assertGreaterEqual(len(songs), 500)
        self.assertLess(len(files['showroom/index.html'].encode('utf-8')), 450_000)
        self.assertLess(len(files['showroom/songs.json'].encode('utf-8')), 250_000)
        script = files['showroom/showroom.js']
        self.assertIn('var PAGE = 24;', script)


class PreviewMountTest(unittest.TestCase):
    def test_the_preview_serves_a_fixture_build_at_showroom_and_nothing_outside_it(self):
        import threading
        import urllib.error
        import urllib.request
        from preview import create_server
        with tempfile.TemporaryDirectory() as out:
            (Path(out) / 'secret.txt').write_text('outside', encoding='utf-8')
            with redirect_stdout(io.StringIO()):
                showroom.build_fixture(str(FIXTURE), out)
            server = create_server(0, showroom=out)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                base = 'http://127.0.0.1:%d' % server.server_port
                with urllib.request.urlopen(base + '/showroom/') as page:
                    self.assertIn('Music for your project.', page.read().decode('utf-8'))
                with urllib.request.urlopen(base + '/site.css') as page:
                    self.assertEqual(page.status, 200)
                for escape in ('/showroom/../secret.txt', '/showroom/%2e%2e/secret.txt'):
                    with self.assertRaises(urllib.error.HTTPError):
                        urllib.request.urlopen(base + escape)
            finally:
                server.shutdown()
                server.server_close()


@unittest.skipUnless(shutil.which('node'), 'node is not installed')
class RankingTest(unittest.TestCase):
    """showroom.js's own ranking, run in node with a page that has nothing on it."""

    def rank(self, songs, ask):
        script = (ROOT / 'tools' / 'showroom' / 'showroom.js').read_text(encoding='utf-8')
        harness = ('var window = globalThis; var document = {body: {dataset: {}}, '
                   'querySelector: function () { return null; }, querySelectorAll: function () { return []; }};\n'
                   + script + '\nprocess.stdout.write(JSON.stringify(window.ShowRoomRank(%s, %s).map(function (s) '
                   '{ return s.k; })));' % (json.dumps(songs), json.dumps(ask)))
        run = subprocess.run(['node', '-e', harness], capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def entries(self):
        files, _, _ = showroom.render(fixture_rows() + showroom.many(60), indexable=False, selling=False)
        return json.loads(files['showroom/songs.json'])

    def ask(self, **kw):
        base = {'kind': '', 'for': '', 'words': [], 'len': 0, 'v': '', 'price': '', 'sort': 'fit'}
        base.update(kw)
        return base

    def test_the_same_question_gives_the_same_order_whatever_order_songs_arrive_in(self):
        songs = self.entries()
        for ask in (self.ask(), self.ask(words=['warm']), self.ask(**{'for': 'weddings', 'len': 120}),
                    self.ask(sort='new'), self.ask(sort='short', kind='beat')):
            with self.subTest(ask=ask):
                first = self.rank(songs, ask)
                self.assertEqual(first, self.rank(list(reversed(songs)), ask))
                self.assertTrue(first)

    def test_fit_puts_what_was_asked_first_and_typed_words_filter(self):
        songs = self.entries()
        order = self.rank(songs, self.ask(**{'for': 'weddings'}))
        by_k = {s['k']: s for s in songs}
        fits = ['weddings' in by_k[k]['suits'] for k in order]
        self.assertEqual(fits, sorted(fits, reverse=True))
        warm = self.rank(songs, self.ask(words=['warm']))
        self.assertTrue(warm)
        for k in warm:
            s = by_k[k]
            self.assertTrue(any(w.startswith('warm') for w in s['feel'] + s['suits'])
                            or 'warm' in (s['t'] + ' '.join(s['by'])).lower())

    def test_filters_hold(self):
        songs = self.entries()
        by_k = {s['k']: s for s in songs}
        for k in self.rank(songs, self.ask(price='free')):
            self.assertEqual(by_k[k]['c'], 0)
        for k in self.rank(songs, self.ask(kind='beat')):
            self.assertEqual(by_k[k]['kind'], 'beat')
        for k in self.rank(songs, self.ask(v='sung')):
            self.assertIn(by_k[k]['v'], ('sung', 'both'))
        for k in self.rank(songs, self.ask(price='2500')):
            self.assertLessEqual(by_k[k]['c'], 2500)

    def test_money_never_orders_the_list(self):
        songs = self.entries()
        # Asking to order by price gets Best fit, the same as asking nothing.
        self.assertEqual(self.rank(songs, self.ask(sort='price')), self.rank(songs, self.ask()))
        script = (ROOT / 'tools' / 'showroom' / 'showroom.js').read_text(encoding='utf-8')
        self.assertNotIn('price: ORDER', script)
        files, _, _ = showroom.render(fixture_rows(), indexable=False, selling=False)
        self.assertNotIn('Lowest price', files['showroom/index.html'])
        self.assertNotIn('value="price">', files['showroom/index.html'].split('name="sort"')[1].split('</select>')[0])


if __name__ == '__main__':
    unittest.main()


class BuyPagesTest(unittest.TestCase):
    """Use it, Your licence and Check a licence (slices 11, 13, 14): drawn
    whole, never in search, and sending nothing until the page's settings
    name where. Use it always sends the buyer's country (fixer 9c)."""

    ALLOWED = {'action', 'song', 'use', 'seen_cents', 'project', 'name', 'company', 'town',
               'email', 'adult', 'licence', 'credit', 'country'}
    SONG = {'id': '6f1c2a3b-0000-4000-8000-000000000001', 'c': 2500, 'one': True, 't': 'Night Song'}
    FORM = {'use': 'client', 'project': 'Our film', 'name': 'Ana', 'company': '', 'town': 'Tulsa',
            'email': 'ana@example.com', 'country': 'US', 'adult': True, 'licence': True, 'credit': False}

    def run_js(self, call):
        script = (ROOT / 'tools' / 'showroom' / 'showroom-buy.js').read_text(encoding='utf-8')
        harness = ('var window = globalThis; var document = {body: null, querySelector: function () '
                   '{ return null; }};\n' + script + '\nprocess.stdout.write(JSON.stringify(' + call + '));')
        run = subprocess.run(['node', '-e', harness], capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def buy(self, form, song):
        return self.run_js('window.ShowRoomBuy.buyRequest(%s, %s)' % (json.dumps(form), json.dumps(song)))

    def test_the_three_pages_are_built_never_searched_and_closed_without_settings(self):
        files, urls, _ = showroom.render(fixture_rows(), indexable=True, selling=True)
        for name in ('use', 'licence', 'check'):
            markup = files['showroom/%s/index.html' % name]
            with self.subTest(page=name):
                self.assertIn(showroom.NOINDEX.strip(), markup)
                self.assertNotIn('/showroom/%s/' % name, ' '.join(urls))
                self.assertIn('/showroom/showroom-buy.js', markup)
                self.assertNotIn('data-buy=', markup)
                self.assertNotIn('data-licence=', markup)
        use = files['showroom/use/index.html']
        self.assertIn('Buying opens later.', use)
        self.assertRegex(use, r'<form class="sr-buy"[^>]*\bhidden\b')
        self.assertIn('showroom/showroom-buy.js', files)

    def test_the_checkout_is_named_only_while_selling_is_on(self):
        off = showroom.check_config('ref', 'key', selling=False)
        on = showroom.check_config('ref', 'key', selling=True)
        self.assertNotIn('data-buy', off)
        self.assertIn('data-buy="https://ref.supabase.co/functions/v1/showroom-checkout"', on)
        for config in (off, on):
            self.assertIn('data-licence="https://ref.supabase.co/functions/v1/showroom-licence"', config)
            self.assertIn('data-licence-check="https://ref.supabase.co/rest/v1/rpc/showroom_check"', config)
        self.assertEqual(showroom.check_config('', ''), '')

    def test_the_form_asks_where_the_buyer_is(self):
        files, _, _ = showroom.render(fixture_rows(), indexable=False, selling=False)
        use = files['showroom/use/index.html']
        self.assertIn('<select name="country">', use)
        self.assertIn('<option value="US">United States</option>', use)

    def test_use_it_sends_exactly_the_checkouts_fields_and_always_the_country(self):
        paid = self.buy(self.FORM, self.SONG)
        self.assertEqual(set(paid), self.ALLOWED)
        self.assertEqual(paid['action'], 'pay')
        self.assertEqual(paid['country'], 'US')
        self.assertEqual(paid['seen_cents'], 2500)
        self.assertIsNone(paid['company'])
        free = self.buy(dict(self.FORM, credit=True), dict(self.SONG, c=0))
        self.assertEqual((free['action'], free['country'], free['credit']), ('free', 'US', True))

    def test_nothing_is_sent_for_a_buyer_outside_the_us_or_an_unfinished_form(self):
        for change, song in (({'country': 'XX'}, self.SONG), ({'country': ''}, self.SONG),
                             ({'licence': False}, self.SONG), ({'adult': False}, self.SONG),
                             ({'email': 'nope'}, self.SONG), ({'project': ' '}, self.SONG),
                             ({}, dict(self.SONG, c=0)), ({}, None), ({}, dict(self.SONG, id='x'))):
            with self.subTest(change=change, song=song):
                answer = self.buy(dict(self.FORM, **change), song)
                self.assertEqual(set(answer), {'said'})
        self.assertIn('United States', self.buy(dict(self.FORM, country='XX'), self.SONG)['said'])

    def test_the_answer_leads_only_to_stripes_checkout_or_the_licence_page(self):
        link = 'a' * 43
        cases = (({'url': 'https://checkout.stripe.com/c/pay/cs_test_abc'}, 'https://checkout.stripe.com/c/pay/cs_test_abc'),
                 ({'url': 'https://evil.example/c/pay'}, None),
                 ({'url': 'http://checkout.stripe.com/c'}, None),
                 ({'url': 'https://checkout.stripe.com:8443/c'}, None),
                 ({'licence': link}, '/showroom/licence/#' + link),
                 ({'licence': 'short'}, None), (None, None))
        for answer, want in cases:
            with self.subTest(answer=answer):
                self.assertEqual(self.run_js('window.ShowRoomBuy.nextPage(%s)' % json.dumps(answer)), want)

    def test_the_licence_secret_is_never_put_in_an_address(self):
        script = (ROOT / 'tools' / 'showroom' / 'showroom-buy.js').read_text(encoding='utf-8')
        self.assertNotRegex(script, r'[?&]link=')
        self.assertIn("{ action: 'read', link: link }", script)
        # Every request but the public list goes through post(), in a body.
        self.assertEqual(re.findall(r'fetch\(([^,]+),', script), ['url', "'/showroom/songs.json'"])
