"""Regression checks for publisher evidence observed in EFF and NASA feeds."""
import datetime as dt
import tempfile
import unittest
from pathlib import Path
from xml.sax.saxutils import escape

from discover.contracts import Source
from discover.ingestion import parse_feed
from discover.service import DiscoverService


NOW = dt.datetime(2026, 12, 9, 13, tzinfo=dt.timezone.utc)
EFF = Source("eff", "https://www.eff.org/rss/updates.xml", "EFF")
NASA = Source("nasa", "https://www.nasa.gov/news-release/feed/", "NASA")
PRESS = "https://www.eff.org/press/releases/research-announcement"
REPORT = "https://www.eff.org/deeplinks/2026/12/original-research"
APOD = "https://science.nasa.gov/image-article/apod-test/"


def item(url, title, description, *, published="Mon, 07 Dec 2026 20:00:00 GMT", encoded=""):
    return (f"<item><title>{escape(title)}</title><link>{escape(url)}</link>"
            f"<pubDate>{published}</pubDate><description>{escape(description)}</description>"
            f"<content:encoded>{escape(encoded)}</content:encoded></item>")


def feed(*items):
    namespace = 'xmlns:content="http://purl.org/rss/1.0/modules/content/"'
    return (f"<rss {namespace}><channel>" + "".join(items) + "</channel></rss>").encode()


class PublisherQualityTests(unittest.TestCase):
    def test_linked_press_release_stays_in_evidence_but_not_in_either_digest(self):
        announcement = item(PRESS, "Press office announces study",
                            f'Read <a href="{REPORT}">a new report</a> and <a href="{REPORT}">the report</a>.')
        report = item(REPORT, "We reviewed twenty apps", "Full details about the testing process.")
        separate = item(PRESS + "-separate", "Further results", f'<a href="{REPORT}">Related reading</a>')
        for entries in ((announcement, report, separate), (report, separate, announcement)):
            with self.subTest(entries=entries[0][:40]), tempfile.TemporaryDirectory() as state:
                service = DiscoverService(Path(state))
                result = service.refresh_sources([EFF], NOW, fetcher=lambda _: feed(*entries), replay=True)
                self.assertEqual(result["articles_received"], 3)
                digest = service.generate_digest(NOW, replay=True)
                for key in ("items", "generic_items", "candidates"):
                    self.assertEqual({story["url"] for story in digest[key]}, {REPORT, PRESS + "-separate"})
                excluded, = digest["excluded_candidates"]
                self.assertEqual(excluded["url"], PRESS)
                self.assertEqual(excluded["exclusion_reason"], "linked_publisher_report")
                self.assertIn("EFF press release identifies report: " + REPORT, excluded["provenance"])
                chosen = next(story for story in digest["items"] if story["url"] == REPORT)
                service.record_feedback(chosen["id"], "skip", digest["snapshot_id"], NOW)
                after_skip = service.generate_digest(NOW + dt.timedelta(seconds=1), replay=True)
                self.assertEqual([story["url"] for story in after_skip["items"]], [PRESS + "-separate"])
                undo = service.record_feedback(chosen["id"], "undo", after_skip["snapshot_id"],
                                               NOW + dt.timedelta(seconds=2))
                restored = service.get_snapshot(undo["restored_snapshot_id"])
                self.assertEqual({story["url"] for story in restored["items"]}, {REPORT, PRESS + "-separate"})
                self.assertEqual(service.get_snapshot(digest["snapshot_id"]), digest)

    def test_press_release_stays_when_target_is_missing_ineligible_or_ambiguous(self):
        other = REPORT + "-other"
        announcement = item(PRESS, "Research announcement", f'<a href="{REPORT}">a new report</a>')
        two_targets = item(PRESS, "Research announcement",
                           f'<a href="{REPORT}">a new report</a><a href="{other}">the report</a>')
        nested = item(PRESS, "Research announcement", f'<a href="{REPORT}">a new <a href="{other}">report</a></a>')
        for entries in (
            (announcement,),
            (announcement, item(REPORT, "Older unrelated evidence", "Earlier.", published="Sat, 28 Nov 2026 20:00:00 GMT")),
            (announcement, item(REPORT, "Future report", "Later.", published="Thu, 10 Dec 2026 20:00:00 GMT")),
            (two_targets, item(REPORT, "First report", "First study."), item(other, "Second report", "Second study.")),
            (nested, item(REPORT, "Original report", "Complete original study.")),
        ):
            with tempfile.TemporaryDirectory() as state:
                service = DiscoverService(Path(state))
                service.refresh_sources([EFF], NOW, fetcher=lambda _: feed(*entries), replay=True)
                digest = service.generate_digest(NOW, replay=True)
                self.assertIn(PRESS, {story["url"] for story in digest["candidates"]})

    def test_apod_uses_only_completed_editorial_explanation(self):
        clean = '<p class="p-md media-detail-hero__description"><strong>Explanation:</strong> The image shows stars.<script>ignored</script></p>'
        fragment = '<nav>Archive Search</nav><p>Generic introduction</p>' + clean + '<p>Image credits</p>'
        original = parse_feed(feed(item(APOD, "Astronomy image", "Archive Search", encoded=fragment)), NASA, NOW)[0]
        self.assertEqual(original.excerpt, "Explanation: The image shows stars.")
        self.assertEqual(original.published_at, "2026-12-07T20:00:00+00:00")
        self.assertIn("Excerpt: NASA RSS APOD explanation", original.provenance)
        for invalid in ("", clean + clean, clean.split("</p>")[0], "<nav>" + clean + "</nav>",
                        clean.removesuffix("</p>") + "<p>Unrelated navigation and credits.</p>",
                        '<p class="media-detail-hero__description">Generic introduction</p>'):
            with self.subTest(invalid=invalid):
                fallback = parse_feed(feed(item(APOD, "Astronomy image", "Archive Search", encoded=invalid)), NASA, NOW)[0]
                self.assertEqual(fallback.excerpt, "")
                self.assertEqual(fallback.id, original.id)
                self.assertNotEqual(fallback.content_hash, original.content_hash)
        external_feed = Source("mirror", "https://example.com/feed", "Example")
        mirrored = parse_feed(feed(item(APOD, "Astronomy image", "Original preview", encoded=fragment)),
                              external_feed, NOW)[0]
        self.assertEqual(mirrored.excerpt, "Original preview")
