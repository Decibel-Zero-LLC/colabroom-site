"""The TAKE IT DOWN request page (colabroom.com/take-it-down.html).

A covered platform's way to ask for an intimate image to come down has to be
clear and conspicuous (legal decisions A15): a link in every footer, not a
paragraph deep in the Terms. The form asks for what the Act asks for (what
it is and where, a statement, a typed-name signature, a way to answer) and
posts it to public.request_take_it_down (CoLabRoom-Flutter migration 0442)
with the publishable key. Checked here without querying any service.
"""

from html.parser import HTMLParser
from pathlib import Path
import re
import unittest
from urllib.parse import urljoin
import xml.etree.ElementTree as ET

import build_public_pages as pages


ROOT = Path(__file__).resolve().parents[1]
ORIGIN = "https://colabroom.com/"
CANONICAL = ORIGIN + "take-it-down.html"


class Document(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.footers = []
        self.footer = None
        self.fields = {}
        self.ids = set()
        self.scripts = []
        self.canonical = []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            self.ids.add(attrs["id"])
        if tag == "footer":
            self.footer = []
            self.footers.append(self.footer)
        if tag == "a" and "href" in attrs and self.footer is not None:
            self.footer.append(attrs["href"])
        if tag in ("input", "textarea") and "name" in attrs:
            self.fields.setdefault(attrs["name"], []).append(attrs)
        if tag == "script" and "src" in attrs:
            self.scripts.append(attrs["src"])
        if tag == "link" and attrs.get("rel") == "canonical":
            self.canonical.append(attrs.get("href"))

    def handle_endtag(self, tag):
        if tag == "footer":
            self.footer = None


class TakeItDownTests(unittest.TestCase):
    def test_every_footer_reaches_the_page_once(self):
        checked = 0
        for path in ROOT.rglob("*.html"):
            document = Document(path.read_text())
            base = urljoin(ORIGIN, path.relative_to(ROOT).as_posix())
            for footer in document.footers:
                with self.subTest(page=str(path.relative_to(ROOT))):
                    targets = [urljoin(base, href) for href in footer]
                    self.assertEqual(targets.count(CANONICAL), 1)
                checked += 1
        self.assertGreaterEqual(checked, 22)

    def test_generated_pages_keep_the_link(self):
        row = {"id": "00000000-0000-4000-8000-000000000001"}
        for render in (pages.song_page, pages.musician_page):
            with self.subTest(renderer=render.__name__):
                url, markup = render(row)
                document = Document(markup)
                targets = [urljoin(url, href) for href in document.footers[0]]
                self.assertEqual(targets.count(CANONICAL), 1)

    def test_the_footer_link_says_what_the_decision_says(self):
        markup = (ROOT / "index.html").read_text()
        self.assertIn('<a href="/take-it-down.html">Remove an intimate image</a>', markup)

    def test_the_form_asks_for_what_the_act_asks_for(self):
        document = Document((ROOT / "take-it-down.html").read_text())
        for name in ("address", "where", "statement", "acting_for",
                     "about_a_minor", "contact", "attests", "signature"):
            with self.subTest(field=name):
                self.assertIn(name, document.fields)
        self.assertEqual(document.fields["contact"][0].get("type"), "email")
        self.assertEqual(document.fields["attests"][0].get("type"), "checkbox")
        self.assertIn("received", document.ids)
        self.assertIn("reference", document.ids)
        self.assertEqual(document.canonical, [CANONICAL])
        self.assertTrue(any(src.startswith("take-it-down.js") for src in document.scripts))

    def test_every_field_has_a_label(self):
        markup = (ROOT / "take-it-down.html").read_text()
        for field in ("address", "where", "statement", "contact", "signature"):
            with self.subTest(field=field):
                self.assertRegex(markup, r'<label for="%s">' % field)

    def test_the_script_posts_every_field_to_the_one_function(self):
        script = (ROOT / "take-it-down.js").read_text()
        self.assertIn("/rest/v1/rpc/request_take_it_down", script)
        self.assertEqual(script.count("ENDPOINT = "), 1)
        for parameter in ("in_address", "in_where", "in_statement", "in_signature",
                          "in_contact_email", "in_acting_for", "in_about_a_minor",
                          "in_attests"):
            with self.subTest(parameter=parameter):
                self.assertIn(parameter + ":", script)
        # The publishable key only: never a service key.
        self.assertRegex(script, r"KEY = 'sb_publishable_[A-Za-z0-9_]+'")
        self.assertNotIn("service_role", script)
        self.assertNotIn("sb_secret", script)
        # Every refusal the function can give is said in words.
        for reason in ("what", "attest", "signature", "contact", "acting_for",
                       "about_a_minor", "too_long", "wait"):
            with self.subTest(reason=reason):
                self.assertRegex(script, r"\b%s: '" % reason)

    def test_no_wording_placeholder_is_left(self):
        for name in ("take-it-down.html", "take-it-down.js"):
            with self.subTest(file=name):
                self.assertNotIn("[Taylor: wording]", (ROOT / name).read_text())

    def test_sitemap_includes_the_page_once(self):
        tree = ET.parse(ROOT / "sitemap.xml")
        urls = [node.text for node in tree.findall(
            ".//{http://www.sitemaps.org/schemas/sitemap/0.9}loc")]
        self.assertEqual(urls.count(CANONICAL), 1)


if __name__ == "__main__":
    unittest.main()
