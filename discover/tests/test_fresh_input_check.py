"""Independent synthetic tests for fresh-input evidence preparation.

No publisher content, actual ratings, network requests or credentials are used.
"""
import datetime as dt
import tempfile
import unittest
from pathlib import Path

from discover.contracts import RefreshBatch, Source
from discover.ingestion import import_transcript, parse_feed
from discover.service import DiscoverService
from discover.tools.fresh_input_check import extract_newsletter, extract_transcript


UTC = dt.timezone.utc
NOW = dt.datetime(2026, 12, 9, 1, 0, tzinfo=UTC)
VIDEO = "PEar9X3NBNM"
CHANNEL = "UCryGec9PdUCLjpJW2mgCuLw"
VIDEO_URL = "https://www.youtube.com/watch?v=" + VIDEO
CHANNEL_URL = "https://www.youtube.com/channel/" + CHANNEL
VIDEO_PUBLISHED = "2026-12-01T16:52:01+00:00"

NEWSLETTER = '''<html><head>
<meta property="og:title" content="Synthetic newsletter">
<meta property="article:published_time" content="2026-12-08T14:00:00Z">
<script type="application/ld+json">{"@type":"NewsArticle","datePublished":"2026-12-08T14:00:00Z"}</script>
</head><body><header>EXCLUDED_HEADER</header>
<div id="content-blocks"><p>Actual synthetic newsletter evidence.</p>
<script>EXCLUDED_SCRIPT</script><style>EXCLUDED_STYLE</style><template>EXCLUDED_TEMPLATE</template>
</div><footer>EXCLUDED_FOOTER</footer></body></html>'''

TRANSCRIPT = '''<html><body><iframe src="https://www.youtube.com/embed/PEar9X3NBNM?rel=0"></iframe>
<p class="wp-block-paragraph">EXCLUDED_INTRODUCTION</p>
<h2>Transcript</h2><p class="wp-block-paragraph">First synthetic spoken paragraph.</p>
<figure><p class="wp-block-paragraph">EXCLUDED_PHOTO_CREDIT</p>
<figcaption>EXCLUDED_CAPTION</figcaption></figure>
<p class="wp-block-paragraph">Second synthetic spoken paragraph.</p>
<h2>Learn More and Get Involved</h2><p class="wp-block-paragraph">EXCLUDED_FOOTER</p>
</body></html>'''


def official_feed():
    return f'''<feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015">
<yt:channelId>{CHANNEL}</yt:channelId><author><uri>{CHANNEL_URL}</uri></author>
<entry><id>yt:video:{VIDEO}</id><yt:videoId>{VIDEO}</yt:videoId>
<yt:channelId>{CHANNEL}</yt:channelId><title>Synthetic video title</title>
<link rel="alternate" href="{VIDEO_URL}"/><author><uri>{CHANNEL_URL}</uri></author>
<published>{VIDEO_PUBLISHED}</published><updated>2026-12-08T23:00:00Z</updated>
</entry></feed>'''


class FreshInputEvidenceTests(unittest.TestCase):
    def test_newsletter_extracts_only_body_and_accepts_equivalent_aware_dates(self):
        html = NEWSLETTER.replace('"datePublished":"2026-12-08T14:00:00Z"',
                                  '"datePublished":"2026-12-08T22:00:00+08:00"')
        body, title, published = extract_newsletter(html.encode())
        self.assertEqual(body, "Actual synthetic newsletter evidence.")
        self.assertEqual(title, "Synthetic newsletter")
        self.assertEqual(published, "2026-12-08T14:00:00Z")
        self.assertNotIn("EXCLUDED", body)

    def test_newsletter_rejects_missing_duplicate_and_wrong_tag_body_boundaries(self):
        variants = (
            NEWSLETTER.replace('id="content-blocks"', 'id="wrong-body"'),
            NEWSLETTER.replace('</body>', '<div id="content-blocks">Second body.</div></body>'),
            NEWSLETTER.replace('<div id="content-blocks">', '<section id="content-blocks">').replace('</div>', '</section>'),
        )
        for html in variants:
            with self.subTest(html=html), self.assertRaises(ValueError):
                extract_newsletter(html.encode())

    def test_newsletter_rejects_conflicting_naive_or_modified_only_publication(self):
        variants = (
            NEWSLETTER.replace('"datePublished":"2026-12-08T14:00:00Z"', '"datePublished":"2026-12-07T14:00:00Z"'),
            NEWSLETTER.replace('2026-12-08T14:00:00Z', '2026-12-08T14:00:00'),
            NEWSLETTER.replace('"datePublished"', '"dateModified"'),
            NEWSLETTER.replace('</head>', '<meta property="article:published_time" content="2026-12-07T14:00:00Z"></head>'),
        )
        for html in variants:
            with self.subTest(html=html), self.assertRaises(ValueError):
                extract_newsletter(html.encode())

    def test_transcript_boundaries_exclude_surroundings_and_use_published_not_updated(self):
        body, title, published = extract_transcript(TRANSCRIPT.encode(), official_feed().encode())
        self.assertEqual(body, "First synthetic spoken paragraph.\n\nSecond synthetic spoken paragraph.")
        self.assertEqual(title, "Synthetic video title")
        self.assertEqual(published, VIDEO_PUBLISHED)
        self.assertNotIn("EXCLUDED", body)

    def test_transcript_rejects_missing_ambiguous_or_unrelated_sections(self):
        variants = (
            TRANSCRIPT.replace('<h2>Transcript</h2>', '<h2>Summary</h2>'),
            TRANSCRIPT.replace('<h2>Learn More and Get Involved</h2>', ''),
            TRANSCRIPT.replace('</body>', '<h2>Transcript</h2></body>'),
            TRANSCRIPT.replace('/embed/' + VIDEO, '/embed/unrelated-video'),
        )
        for html in variants:
            with self.subTest(html=html), self.assertRaises(ValueError):
                extract_transcript(html.encode(), official_feed().encode())

    def test_transcript_rejects_conflicting_entry_identity_and_permalink(self):
        feed = official_feed()
        head, entry = feed.split('<entry>', 1)
        variants = (
            head.replace(CHANNEL, 'unrelated-channel') + '<entry>' + entry,
            head + '<entry>' + entry.replace('<yt:channelId>' + CHANNEL, '<yt:channelId>unrelated-channel'),
            head + '<entry>' + entry.replace('<uri>' + CHANNEL_URL, '<uri>https://www.youtube.com/channel/unrelated'),
            head + '<entry>' + entry.replace('href="' + VIDEO_URL, 'href="https://www.youtube.com/watch?v=unrelated'),
            head + '<entry>' + entry.replace('<id>yt:video:' + VIDEO, '<id>yt:video:unrelated'),
        )
        for xml in variants:
            with self.subTest(xml=xml), self.assertRaises(ValueError):
                extract_transcript(TRANSCRIPT.encode(), xml.encode())

    def test_transcript_rejects_duplicate_target_or_ambiguous_original_publication(self):
        feed = official_feed()
        entry = '<entry>' + feed.split('<entry>', 1)[1].split('</entry>', 1)[0] + '</entry>'
        variants = (
            feed.replace('</feed>', entry + '</feed>'),
            feed.replace('</published>', '</published><published>2026-12-02T00:00:00Z</published>'),
            feed.replace('<published>' + VIDEO_PUBLISHED + '</published>', ''),
            feed.replace(VIDEO_PUBLISHED, '2026-12-01T16:52:01'),
        )
        for xml in variants:
            with self.subTest(xml=xml), self.assertRaises(ValueError):
                extract_transcript(TRANSCRIPT.encode(), xml.encode())

    def test_utf16_feed_cannot_bypass_entity_declaration_rejection(self):
        xml = ('<?xml version="1.0" encoding="UTF-16"?>'
               '<!DOCTYPE feed [<!ENTITY title "Injected synthetic title">]>'
               + official_feed().replace('Synthetic video title', '&title;'))
        with self.assertRaises(ValueError):
            extract_transcript(TRANSCRIPT.encode(), xml.encode('utf-16'))

    def test_metadata_refresh_cannot_retime_or_downgrade_explicit_speech(self):
        with tempfile.TemporaryDirectory(prefix="independent-source-priority-") as temp:
            service = DiscoverService(Path(temp) / 'database', interests=('science',))
            source = Source('explicit-speech', VIDEO_URL, 'Synthetic publisher', 'transcript')
            transcript = import_transcript('Actual synthetic spoken evidence.', source, NOW,
                                           'Synthetic video title', VIDEO_PUBLISHED)[0]
            service.ingest(RefreshBatch(articles=[transcript]), NOW, replay=True)
            before = service.get_article(transcript.id)
            original = service.generate_digest(NOW)
            feed_source = Source('metadata', 'https://www.youtube.com/feeds/videos.xml?channel_id=' + CHANNEL,
                                 'Synthetic metadata', 'youtube')
            later = NOW + dt.timedelta(hours=1)
            metadata = parse_feed(official_feed().encode(), feed_source, later)[0]
            self.assertEqual(metadata.id, transcript.id)
            self.assertEqual(metadata.evidence_kind, 'video_metadata')
            status = service.refresh_sources([feed_source], later, fetcher=lambda _: official_feed().encode())
            self.assertEqual(status['status'], 'ok')
            self.assertEqual(service.get_article(transcript.id), before)
            regenerated = service.generate_digest(later)
            self.assertEqual(regenerated['items'][0]['excerpt'], transcript.excerpt)
            self.assertEqual(regenerated['items'][0]['evidence_kind'], 'user_provided_transcript')
            self.assertEqual(regenerated['items'][0]['fetched_at'], transcript.fetched_at)
            self.assertEqual(service.get_snapshot(original['snapshot_id']), original)


if __name__ == '__main__':
    unittest.main()
