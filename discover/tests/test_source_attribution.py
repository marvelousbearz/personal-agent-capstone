"""Publisher credit survives ingestion and is escaped in the reading view."""
import datetime as dt
import unittest
from discover.contracts import Source
from discover.ingestion import parse_feed
from discover.ui import _attribution


class SourceAttributionTests(unittest.TestCase):
    def test_rss_creator_and_atom_name_survive_as_evidence(self):
        now = dt.datetime(2026, 12, 9, tzinfo=dt.timezone.utc)
        source = Source("sample", "https://example.org/feed", "Example")
        for xml in (
            '<rss xmlns:dc="http://purl.org/dc/elements/1.1/"><channel><item><title>Science update</title><link>https://example.org/news</link><dc:creator>Alex Example</dc:creator><dc:creator>Alex Example</dc:creator></item></channel></rss>',
            '<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Science update</title><link href="https://example.org/news"/><author><name>Alex Example</name><email>unused@example.org</email></author></entry></feed>',
        ):
            article = parse_feed(xml.encode(), source, now)[0]
            self.assertIn("Byline: Alex Example", article.provenance)
            self.assertNotIn("unused@example.org", " ".join(article.provenance))
            self.assertEqual(sum(p.startswith("Byline:") for p in article.provenance), 1)

    def test_credit_escapes_byline_and_requires_both_publisher_hosts(self):
        item = {"url": "https://www.eff.org/deeplinks/story", "source_url": "https://www.eff.org/rss/updates.xml", "provenance": ['Byline: <img src=x onerror=alert(1)>']}
        html = _attribution(item)
        self.assertIn("CC BY 4.0", html)
        self.assertIn("&lt;img", html)
        self.assertNotIn("<img", html)
        item["url"] = "https://eff.org.evil.example/story"
        self.assertNotIn("CC BY 4.0", _attribution(item))
        item["url"] = "https://example.org/story"
        self.assertNotIn("CC BY 4.0", _attribution(item))

    def test_nasa_credit_does_not_claim_blanket_public_domain(self):
        html = _attribution({"url": "https://science.nasa.gov/story", "source_url": "https://www.nasa.gov/feed/"})
        self.assertIn("Source: NASA", html)
        self.assertIn("third-party exceptions", html)
        self.assertNotIn("public domain", html)
        self.assertEqual(_attribution({"url": "https://example.org/story", "source_url": "https://example.org/feed"}), "")


if __name__ == "__main__":
    unittest.main()
