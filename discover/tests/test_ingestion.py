"""Fixed-clock ingestion tests. All network functions are denied or simulated."""

import datetime as dt
import socket
import unittest
from dataclasses import replace
from unittest.mock import Mock, patch

from discover.contracts import Source
from discover import ingestion as ing


NOW = dt.datetime(2026, 12, 9, 8, 30, tzinfo=dt.timezone.utc)
SOURCE = Source("example", "https://example.org/feed.xml", "Example News")
RSS = b'''<rss version="2.0"><channel><title>Example News</title><item>
<title>Reliable AI agents reach a new milestone</title>
<link>https://example.org/article?utm_source=feed&amp;id=1</link>
<pubDate>Wed, 09 Dec 2026 08:00:00 +0000</pubDate>
<description><![CDATA[<p>The new agent evaluation reports stronger reliability.</p><script>hidden()</script>]]></description>
</item></channel></rss>'''
ATOM = b'''<feed xmlns="http://www.w3.org/2005/Atom"><entry>
<title>Researchers share an evaluation update</title><id>urn:example:1</id>
<link rel="self" href="https://example.org/api/1"/>
<link rel="alternate" type="text/html" href="/article/2"/>
<updated>2026-12-09T09:00:00+01:00</updated>
<summary type="html">&lt;p&gt;The study includes practical test cases.&lt;/p&gt;</summary>
</entry></feed>'''
YOUTUBE = b'''<feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns:media="http://search.yahoo.com/mrss/">
<entry><yt:videoId>example-id</yt:videoId><title>How to evaluate AI agents</title>
<link rel="alternate" href="https://www.youtube.com/watch?v=example-id"/>
<published>2026-12-08T08:00:00+00:00</published>
<media:group><media:description>The video introduces practical evaluation methods.</media:description></media:group>
</entry></feed>'''


class IngestionTests(unittest.TestCase):
    def setUp(self):
        self.dns_guard = patch.object(socket, "getaddrinfo", side_effect=AssertionError("Real DNS is forbidden"))
        self.socket_guard = patch.object(socket, "socket", side_effect=AssertionError("Real sockets are forbidden"))
        self.dns_guard.start()
        self.socket_guard.start()
        self.addCleanup(self.dns_guard.stop)
        self.addCleanup(self.socket_guard.stop)

    def test_rss_sanitizes_html_dates_and_tracking(self):
        article = ing.parse_feed(RSS, SOURCE, NOW)[0]
        self.assertEqual(article.url, "https://example.org/article?id=1")
        self.assertEqual(article.published_at, "2026-12-09T08:00:00+00:00")
        self.assertEqual(article.excerpt, "The new agent evaluation reports stronger reliability.")
        self.assertIn("Article URL: " + article.url, article.provenance)

    def test_namespaced_atom_selects_alternate_html_link(self):
        article = ing.parse_feed(ATOM, SOURCE, NOW)[0]
        self.assertEqual(article.url, "https://example.org/article/2")
        self.assertEqual(article.published_at, "2026-12-09T08:00:00+00:00")
        self.assertEqual(article.excerpt, "The study includes practical test cases.")

    def test_reddit_shaped_atom(self):
        feed = ATOM.replace(b"/article/2", b"https://www.reddit.com/r/MachineLearning/comments/example")
        article = ing.parse_feed(feed, replace(SOURCE, kind="reddit"), NOW)[0]
        self.assertEqual(article.kind, "reddit")
        self.assertIn("reddit.com", article.url)

    def test_retired_reddit_rss_is_reported_before_any_fetch(self):
        for host in ("reddit.com", "www.reddit.com", "old.reddit.com"):
            for path in ("/r/MachineLearning/.rss", "/r/science/new.rss?limit=5", "/discover%2Erss/"):
                source = Source("reddit", "https://" + host + path, "Reddit Science", "reddit")
                with self.subTest(url=source.url), patch.object(ing, "_fetch_public") as transport:
                    batch = ing.fetch_sources([source], NOW)
                    transport.assert_not_called()
                self.assertEqual(batch.statuses[0].status, "error")
                self.assertIn("2026-11-13", batch.statuses[0].message)
                self.assertIn("Approved Reddit access is required", batch.statuses[0].message)
                self.assertEqual(batch.articles, [])
        source = Source("reddit", "https://www.reddit.com/r/science/.rss", "Reddit Science", "reddit")
        with self.assertRaisesRegex(ing.IngestionError, "2026-11-13"):
            ing._fetch_public(source)
        # Explicitly parsing retained/synthetic Atom is still supported.
        self.assertEqual(len(ing.parse_feed(ATOM, source, NOW)), 1)

    def test_reddit_retirement_does_not_affect_other_hosts_or_local_parsing(self):
        urls = ("https://notreddit.com/feed.rss", "https://reddit.com.example.org/feed.rss",
                "https://example.org/reddit.rss", "https://www.reddit.com/r/science/")
        for url in urls:
            transport = Mock(return_value=ATOM)
            with self.subTest(url=url):
                batch = ing.fetch_sources([replace(SOURCE, url=url)], NOW, fetcher=transport)
                transport.assert_called_once()
                self.assertEqual(batch.statuses[0].status, "ok")

    def test_redirect_to_retired_reddit_rss_stops_before_second_dns_lookup(self):
        public = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 80))
        response = Mock(status=302)
        response.getheader.side_effect = lambda name, default=None: (
            "https://www.reddit.com/r/science/.rss" if name == "Location" else default)
        connection = Mock()
        connection.getresponse.return_value = response
        with patch.object(socket, "getaddrinfo", return_value=[public]) as resolver, \
                patch.object(socket, "socket", return_value=Mock()), \
                patch.object(ing.http.client, "HTTPConnection", return_value=connection):
            with self.assertRaisesRegex(ing.IngestionError, "2026-11-13"):
                ing._fetch_public(replace(SOURCE, url="http://example.org/feed"))
        self.assertEqual(resolver.call_count, 1)

    def test_youtube_metadata_is_not_transcript(self):
        article = ing.parse_feed(YOUTUBE, replace(SOURCE, kind="youtube"), NOW)[0]
        self.assertEqual(article.evidence_kind, "video_metadata")
        self.assertIn("practical evaluation", article.excerpt)
        self.assertNotEqual(article.evidence_kind, "user_provided_transcript")

    def test_bad_entry_does_not_discard_good_entry(self):
        bad = b'<item><title>Unsafe article link</title><link>javascript:alert(1)</link></item>'
        feed = RSS.replace(b"</channel>", bad + b"<item><title>Missing link</title></item></channel>")
        self.assertEqual(len(ing.parse_feed(feed, SOURCE, NOW)), 1)

    def test_unsupported_xml_and_entities_are_explicit_errors(self):
        for feed in (b"<html><body>Not a feed</body></html>", b"not xml",
                     b'<!DOCTYPE rss [<!ENTITY x "expanded">]><rss>&x;</rss>'):
            with self.subTest(feed=feed):
                with self.assertRaises(ing.IngestionError):
                    ing.parse_feed(feed, SOURCE, NOW)

    def test_utf16_doctype_is_rejected_by_parser(self):
        payload = '<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE rss [<!ENTITY test "expanded">]><rss><channel/></rss>'.encode("utf-16")
        with self.assertRaises(ing.IngestionError):
            ing.parse_feed(payload, SOURCE, NOW)

    def test_empty_rss_is_empty_and_missing_dates_are_unknown(self):
        self.assertEqual(ing.parse_feed(b"<rss><channel/></rss>", SOURCE, NOW), [])
        no_date = RSS.replace(b"Wed, 09 Dec 2026 08:00:00 +0000", b"unknown")
        self.assertIsNone(ing.parse_feed(no_date, SOURCE, NOW)[0].published_at)
        naive_date = RSS.replace(b"Wed, 09 Dec 2026 08:00:00 +0000", b"2026-12-09T08:00:00")
        self.assertIsNone(ing.parse_feed(naive_date, SOURCE, NOW)[0].published_at)

    def test_extreme_publication_offsets_do_not_discard_healthy_feed_entries(self):
        for published in ("0001-01-01T00:00:00+14:00", "9999-12-31T23:59:59-12:00"):
            with self.subTest(published=published):
                extreme = ("<item><title>Unrepresentable publication time</title>"
                           "<link>https://example.org/extreme-date</link><pubDate>"
                           + published + "</pubDate></item>").encode()
                feed = RSS.replace(b"</channel>", extreme + b"</channel>")
                batch = ing.fetch_sources([SOURCE], NOW, fetcher=lambda _: feed)
                self.assertEqual(batch.statuses[0].status, "ok")
                self.assertEqual(batch.statuses[0].item_count, 2)
                items = {article.url: article for article in batch.articles}
                self.assertEqual(items["https://example.org/article?id=1"].published_at,
                                 "2026-12-09T08:00:00+00:00")
                self.assertIsNone(items["https://example.org/extreme-date"].published_at)

    def test_explicit_import_dates_reject_utc_rollover_with_actionable_error(self):
        for published in ("0001-01-01T00:00:00+14:00", "9999-12-31T23:59:59-12:00"):
            for kind in ("newsletter", "transcript"):
                with self.subTest(published=published, kind=kind):
                    with self.assertRaisesRegex(ing.IngestionError, "representable UTC value"):
                        if kind == "newsletter":
                            ing.import_newsletter(b"A report about practical testing.", SOURCE, NOW,
                                                  published_at=published)
                        else:
                            ing.import_transcript("A report about practical testing.", SOURCE, NOW,
                                                  "Practical testing", published_at=published)

    def test_naive_reference_time_is_rejected(self):
        for operation in (
            lambda: ing.parse_feed(RSS, SOURCE, dt.datetime(2026, 12, 9)),
            lambda: ing.fetch_sources([], dt.datetime(2026, 12, 9)),
            lambda: ing.import_newsletter(b"The newsletter is available.", SOURCE, dt.datetime(2026, 12, 9)),
            lambda: ing.import_transcript("The transcript is available.", SOURCE, dt.datetime(2026, 12, 9), "Transcript"),
        ):
            with self.assertRaises(ValueError):
                operation()

    def test_private_credential_and_unsafe_urls_are_rejected(self):
        urls = ["javascript:alert(1)", "data:text/html,test", "file:///tmp/feed",
                "https://user:dummy-secret@example.org/feed", "http://127.0.0.1/feed",
                "http://10.0.0.1/feed", "http://169.254.169.254/feed", "http://localhost/feed",
                "http://127.1/feed", "http://2130706433/feed", "http://0x7f.0.0.1/feed",
                "http://[::1]/feed", "http://[::ffff:127.0.0.1]/feed",
                "http://example.local/feed", "https://example.org:8443/feed",
                "https://example.org/\r\nInjected", "https://example.org/%0D%0AInjected",
                "https://example.org\\@127.0.0.1/feed",
                "https://example.org/feed?api_key=dummy-secret"]
        for url in urls:
            with self.subTest(url=url):
                with self.assertRaises(ing.IngestionError) as error:
                    ing.canonical_url(url)
                self.assertNotIn("dummy-secret", str(error.exception))

    def test_canonical_url_preserves_meaningful_query(self):
        self.assertEqual(ing.canonical_url("HTTPS://EXAMPLE.ORG:443/path?v=abc&utm_medium=rss#section"),
                         "https://example.org/path?v=abc")

    def test_bbc_rss_tracking_is_removed_only_for_bbc_hosts_and_rss_values(self):
        for host in ("bbc.com", "www.bbc.com", "bbc.co.uk", "www.bbc.co.uk"):
            with self.subTest(host=host):
                self.assertEqual(ing.canonical_url(
                    "https://" + host + "/news/articles/example?at_campaign=rss&at_medium=RSS&id=7"),
                    "https://" + host + "/news/articles/example?id=7")
        for host in ("example.org", "notbbc.com", "bbc.com.example.org", "bbc.co.uk.example.org"):
            with self.subTest(host=host):
                self.assertEqual(ing.canonical_url(
                    "https://" + host + "/article?at_medium=RSS&at_campaign=rss"),
                    "https://" + host + "/article?at_campaign=rss&at_medium=RSS")
        self.assertEqual(ing.canonical_url(
            "https://www.bbc.com/article?at_campaign=custom&at_medium=video&at_identifier=7"),
            "https://www.bbc.com/article?at_campaign=custom&at_identifier=7&at_medium=video")

    def test_bbc_tracked_and_untracked_updates_share_identity_and_provenance(self):
        original_link = b"https://example.org/article?utm_source=feed&amp;id=1"
        article_link = b"https://www.bbc.co.uk/news/articles/example"
        source = Source("bbc", "https://feeds.bbci.co.uk/news/technology/rss.xml", "BBC Technology")
        tracked = RSS.replace(original_link, article_link + b"?at_campaign=rss&amp;at_medium=RSS")
        untracked = RSS.replace(original_link, article_link).replace(b"stronger reliability", b"new failure cases")
        first = ing.parse_feed(tracked, source, NOW)[0]
        revised = ing.parse_feed(untracked, replace(source, id="bbc-second", name="BBC Second Feed"),
                                 NOW + dt.timedelta(minutes=1))[0]
        self.assertEqual(first.url, article_link.decode())
        self.assertEqual(first.id, revised.id)
        self.assertNotEqual(first.content_hash, revised.content_hash)
        result = ing.deduplicate([first, revised])
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].content_hash, revised.content_hash)
        self.assertIn("Source: BBC Technology", result[0].provenance)
        self.assertIn("Source: BBC Second Feed", result[0].provenance)

    def test_source_failure_isolated_and_exception_is_redacted(self):
        bad = Source("bad", "https://example.net/feed", "Unavailable Feed")
        def fake(source):
            if source.id == "bad":
                raise ing.IngestionError("https://user:dummy-secret@example.net/feed")
            return RSS
        batch = ing.fetch_sources([SOURCE, bad], NOW, fetcher=fake)
        self.assertEqual([status.status for status in batch.statuses], ["ok", "error"])
        self.assertEqual(len(batch.articles), 1)
        self.assertNotIn("dummy-secret", repr(batch))

    def test_credential_url_never_reaches_transport_or_status(self):
        fake = Mock()
        batch = ing.fetch_sources([replace(SOURCE, url="https://user:dummy-secret@example.org/feed")], NOW, fake)
        fake.assert_not_called()
        self.assertEqual(batch.statuses[0].status, "error")
        self.assertNotIn("dummy-secret", repr(batch))

    def test_payload_and_source_limits(self):
        with self.assertRaises(ing.IngestionError):
            ing.parse_feed(b"x" * (ing.MAX_FEED_BYTES + 1), SOURCE, NOW)
        with self.assertRaises(ValueError):
            ing.fetch_sources([SOURCE] * (ing.MAX_SOURCES + 1), NOW, lambda _: RSS)

    def test_newsletter_text_and_eml_keep_provenance(self):
        source = Source("issue", "https://example.org/newsletter/2026-12-09", "Weekly AI News", "newsletter")
        article = ing.import_newsletter(b"The new evaluation study explains its methods.", source, NOW)[0]
        self.assertEqual(article.evidence_kind, "user_provided_newsletter")
        self.assertIsNone(article.published_at)
        eml = b"Subject: Practical evaluation news\r\nDate: Wed, 09 Dec 2026 08:00:00 +0000\r\nContent-Type: text/plain; charset=utf-8\r\n\r\nThe newsletter explains the new evaluation results."
        imported = ing.import_newsletter(eml, source, NOW)[0]
        self.assertEqual(imported.title, "Practical evaluation news")
        self.assertEqual(imported.published_at, "2026-12-09T08:00:00+00:00")
        self.assertEqual(imported.url, source.url)

    def test_html_email_sanitizes_active_content(self):
        payload = b"Subject: Research news\r\nContent-Type: text/html; charset=utf-8\r\n\r\n<p>The research report is available.</p><style>hidden</style><script>hidden()</script>"
        article = ing.import_newsletter(payload, SOURCE, NOW)[0]
        self.assertEqual(article.excerpt, "The research report is available.")

    def test_transcript_is_explicit_import_without_fetching(self):
        article = ing.import_transcript("The speaker explains how to test reliable agents.",
                                        SOURCE, NOW, "Testing reliable agents")[0]
        self.assertEqual(article.kind, "transcript")
        self.assertEqual(article.evidence_kind, "user_provided_transcript")
        self.assertIn("Source URL: " + SOURCE.url, article.provenance)

    def test_webvtt_extracts_speech_and_removes_control_metadata(self):
        text = ("\ufeffWEBVTT English captions\r\nKind: captions\r\nLanguage: en\r\n\r\n"
                "NOTE Editorial note must not enter the summary.\r\nHidden note.\r\n\r\n"
                "STYLE\r\n::cue { color: lime; }\r\n\r\n"
                "REGION\r\nid:main\r\nwidth:80%\r\n\r\n"
                "17\r\n00:00:00.000 --> 00:00:02.000 align:start position:10%\r\n"
                "<v Speaker>The measured count is 2026.</v>\r\n\r\n"
                "named-cue\r\n00:02.000 --> 00:04.000\r\n"
                "123\r\nThis <00:02.500>is <b>actual speech</b> &amp; evidence.\r\n")
        article = ing.import_transcript(text, SOURCE, NOW, "Real transcript sample")[0]
        self.assertEqual(article.excerpt, "The measured count is 2026. 123 This is actual speech & evidence.")
        self.assertEqual(article.kind, "transcript")
        self.assertEqual(article.evidence_kind, "user_provided_transcript")
        self.assertIsNone(article.published_at)

    def test_webvtt_spoken_numbers_and_metadata_words_are_not_removed(self):
        text = ("WEBVTT\n\n00:00.000 --> 00:02.000\n"
                "The notes say NOTE and STYLE.\n2026\n\n"
                "00:01.000 --> 00:03.000\nThe overlapping speaker says REGION.\n")
        article = ing.import_transcript(text, SOURCE, NOW, "Caption speech")[0]
        self.assertEqual(article.excerpt,
                         "The notes say NOTE and STYLE. 2026 The overlapping speaker says REGION.")

    def test_malformed_webvtt_never_falls_back_to_plain_text(self):
        documents = (
            " WEBVTT\n\n00:00.000 --> 00:01.000\nSpeech.",
            "webvtt\n\n00:00.000 --> 00:01.000\nSpeech.",
            "WEBVTTbad\n\n00:00.000 --> 00:01.000\nSpeech.",
            "WEBVTT\n00:00.000 --> 00:01.000\nSpeech.",
            "WEBVTT\n\n00:61.000 --> 00:62.000\nSpeech.",
            "WEBVTT\n\n00:02.000 --> 00:01.000\nSpeech.",
            "WEBVTT\n\n00:01.000 --> 00:01.000\nSpeech.",
            "WEBVTT\n\nUnexpected block without cue timings.",
            "WEBVTT\n\n00:00.000 --> missing\nSpeech.",
            "WEBVTT\n\n00:00.000 --> 00:01.000\nSpeech.\n00:02.000 --> 00:03.000\nMore speech.",
            "WEBVTT\n\n00:02.000 --> 00:03.000\nSpeech.\n\n00:01.000 --> 00:02.000\nMore speech.",
            "WEBVTT\n\n00:00.000 --> 00:01.000\nSpeech.\n\nSTYLE\n::cue {color:red;}",
        )
        for text in documents:
            with self.subTest(text=text):
                with self.assertRaisesRegex(ing.IngestionError, "WebVTT transcript is malformed"):
                    ing.import_transcript(text, SOURCE, NOW, "Caption speech")

    def test_empty_webvtt_and_caption_metadata_only_are_rejected(self):
        for text in ("WEBVTT\n\n", "WEBVTT\n\nNOTE No spoken text here.\n",
                     "WEBVTT\n\n00:00.000 --> 00:01.000\n<script>hidden()</script>"):
            with self.subTest(text=text):
                with self.assertRaisesRegex(ing.IngestionError, "no readable speech"):
                    ing.import_transcript(text, SOURCE, NOW, "Caption speech")

    def test_webvtt_retains_bounds_and_plain_text_compatibility(self):
        text = "WEBVTT\n\n00:00.000 --> 00:01.000\n" + "Actual spoken evidence. " * 200
        article = ing.import_transcript(text, SOURCE, NOW, "Caption speech")[0]
        self.assertLessEqual(len(article.excerpt), 2400)
        self.assertTrue(article.excerpt.startswith("Actual spoken evidence."))
        with self.assertRaisesRegex(ing.IngestionError, "size limit"):
            ing.import_transcript(text + "x" * ing.MAX_IMPORT_BYTES, SOURCE, NOW, "Caption speech")
        plain = "The speaker discusses 00:01.000 and 2026 as literal examples."
        self.assertEqual(ing.import_transcript(plain, SOURCE, NOW, "Plain transcript")[0].excerpt, plain)

    def test_imports_accept_explicit_aware_publication_time(self):
        article = ing.import_transcript("The speaker explains practical testing.", SOURCE, NOW,
                                        "Testing methods", published_at="2026-12-09T16:00:00+08:00")[0]
        self.assertEqual(article.published_at, "2026-12-09T08:00:00+00:00")
        article = ing.import_newsletter(b"The report describes practical testing.", SOURCE, NOW,
                                        published_at="2026-12-10T08:00:00Z")[0]
        # Preserve future publication dates for the service to exclude honestly.
        self.assertEqual(article.published_at, "2026-12-10T08:00:00+00:00")

    def test_newsletter_mail_date_precedes_explicit_fallback(self):
        payload = b"Subject: Research news\r\nDate: Tue, 08 Dec 2026 08:00:00 +0000\r\nContent-Type: text/plain\r\n\r\nThe research report is available."
        article = ing.import_newsletter(payload, SOURCE, NOW,
                                        published_at="2026-12-09T08:00:00Z")[0]
        self.assertEqual(article.published_at, "2026-12-08T08:00:00+00:00")

    def test_ambiguous_explicit_publication_time_is_rejected(self):
        for published in ("2026-12-09", "2026-12-09T08:00:00", "unknown"):
            with self.assertRaises(ing.IngestionError):
                ing.import_transcript("The report is available.", SOURCE, NOW, "Report", published)

    def test_non_latin_content_is_not_silently_presented_as_english(self):
        for operation in (
            lambda: ing.import_transcript("\u4e2d\u6587\u5185\u5bb9", SOURCE, NOW, "Transcript"),
            lambda: ing.import_newsletter("\ud55c\uad6d\uc5b4 \ub0b4\uc6a9".encode(), SOURCE, NOW),
        ):
            with self.assertRaises(ing.IngestionError):
                operation()

    def test_duplicate_url_merges_provenance_and_keeps_latest_update(self):
        first = ing.parse_feed(RSS, SOURCE, NOW)[0]
        revised = ing.parse_feed(RSS.replace(b"stronger reliability", b"new failure cases"),
                                replace(SOURCE, id="second", name="Second News"), NOW + dt.timedelta(minutes=1))[0]
        result = ing.deduplicate([first, revised])
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].id, first.id)
        self.assertEqual(result[0].content_hash, revised.content_hash)
        self.assertNotEqual(result[0].content_hash, first.content_hash)
        self.assertIn("Source: Example News", result[0].provenance)
        self.assertIn("Source: Second News", result[0].provenance)

    def test_exact_copy_merges_but_distinct_updates_remain(self):
        first = ing.parse_feed(RSS, SOURCE, NOW)[0]
        duplicate = ing.parse_feed(RSS.replace(b"/article?", b"/another-article?"), SOURCE, NOW)[0]
        self.assertEqual(len(ing.deduplicate([first, duplicate])), 1)
        distinct = ing.parse_feed(RSS.replace(b"/article?", b"/different-article?").replace(
            b"stronger reliability", b"important limitations"), SOURCE, NOW)[0]
        self.assertEqual(len(ing.deduplicate([first, distinct])), 2)

    def test_long_shared_title_prefix_does_not_merge_different_stories(self):
        prefix = b"A detailed analysis of reliable artificial intelligence agent evaluation "
        first = RSS.replace(b"Reliable AI agents reach a new milestone", prefix + b"in finance")
        second = first.replace(b"in finance", b"in medicine").replace(b"/article?", b"/medicine?")
        self.assertEqual(len(ing.deduplicate(ing.parse_feed(first, SOURCE, NOW) + ing.parse_feed(second, SOURCE, NOW))), 2)

    def test_dns_rejects_private_or_mixed_resolution(self):
        public = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))
        private = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))
        for records in ([private], [public, private]):
            with patch.object(socket, "getaddrinfo", return_value=records):
                with self.assertRaises(ing.IngestionError):
                    ing._fetch_public(SOURCE)

    def test_public_fetch_pins_resolved_address_and_rejects_redirect(self):
        public = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 80))
        channel = Mock()
        connection = Mock()
        response = Mock(status=302)
        response.getheader.side_effect = lambda name, default=None: "http://127.0.0.1/private" if name == "Location" else default
        connection.getresponse.return_value = response
        with patch.object(socket, "getaddrinfo", return_value=[public]) as resolver, \
             patch.object(socket, "socket", return_value=channel), \
             patch.object(ing.http.client, "HTTPConnection", return_value=connection):
            with self.assertRaises(ing.IngestionError):
                ing._fetch_public(replace(SOURCE, url="http://example.org/feed"))
        self.assertEqual(resolver.call_count, 1)
        channel.connect.assert_called_once_with(("93.184.216.34", 80))
        channel.close.assert_called()

    def test_public_fetch_rejects_compression_and_declared_oversize(self):
        public = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 80))
        for headers in ({"Content-Encoding": "gzip"}, {"Content-Length": str(ing.MAX_FEED_BYTES + 1)}):
            response = Mock(status=200)
            response.getheader.side_effect = lambda name, default=None: headers.get(name, default)
            connection = Mock()
            connection.getresponse.return_value = response
            with patch.object(socket, "getaddrinfo", return_value=[public]), \
                 patch.object(socket, "socket", return_value=Mock()), \
                 patch.object(ing.http.client, "HTTPConnection", return_value=connection):
                with self.assertRaises(ing.IngestionError):
                    ing._fetch_public(replace(SOURCE, url="http://example.org/feed"))

    def test_http_failures_report_numeric_status_and_fixed_action_without_server_text(self):
        public = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 80))
        cases = {
            401: "Authentication is required.",
            403: "Access was denied.",
            404: "The feed URL is unavailable.",
            408: "The source timed out.",
            410: "The feed has been removed.",
            429: "The source rate limit was reached.",
            503: "The source has a server error.",
            418: "The source did not return a usable feed.",
        }
        for code, expected in cases.items():
            with self.subTest(status=code):
                response = Mock(status=code, reason="dummy-secret-reason")
                response.read1.return_value = b"dummy-secret-body"
                connection = Mock()
                connection.getresponse.return_value = response
                channel = Mock()
                with patch.object(socket, "getaddrinfo", return_value=[public]), \
                     patch.object(socket, "socket", return_value=channel), \
                     patch.object(ing.http.client, "HTTPConnection", return_value=connection):
                    batch = ing.fetch_sources([replace(SOURCE, url="http://example.org/feed")], NOW)
                self.assertEqual(batch.articles, [])
                self.assertEqual(batch.statuses[0].status, "error")
                self.assertTrue(batch.statuses[0].message.startswith("HTTP " + str(code) + ": "))
                self.assertIn(expected, batch.statuses[0].message)
                self.assertNotIn("dummy-secret", repr(batch))
                response.read1.assert_not_called()
                response.getheader.assert_not_called()
                response.close.assert_called_once()
                channel.close.assert_called()

    def test_http_status_diagnostic_rejects_nonstandard_or_non_numeric_values(self):
        for status in ("404 dummy-secret", True, None, 99, 600):
            with self.subTest(status=status):
                message = ing._http_status_message(status)
                self.assertEqual(message, "The source returned an invalid HTTP status. Check the feed URL.")
                self.assertNotIn("dummy-secret", message)

    def test_deadline_covers_headers_and_defers_close_until_reader_finishes(self):
        channel = Mock()
        wrapper = ing._DeadlineSocket(channel, deadline=10.0)
        reader = wrapper.makefile("rb")
        wrapper.close()
        channel.close.assert_not_called()
        with patch.object(ing.time, "monotonic", return_value=11.0):
            with self.assertRaises(TimeoutError):
                reader.read(1)
        channel.recv_into.assert_not_called()
        reader.close()
        channel.close.assert_called_once()

    def test_public_http_response_is_read_without_real_network(self):
        public = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 80))
        wire = bytearray(b"HTTP/1.1 200 OK\r\nContent-Length: " + str(len(RSS)).encode() + b"\r\nConnection: close\r\n\r\n" + RSS)
        channel = Mock()
        closed = [False]
        def set_timeout(value):
            if closed[0]:
                raise OSError("The simulated socket is already closed.")
        channel.settimeout.side_effect = set_timeout
        channel.close.side_effect = lambda: closed.__setitem__(0, True)
        def receive(target):
            size = min(len(target), len(wire))
            target[:size] = wire[:size]
            del wire[:size]
            return size
        channel.recv_into.side_effect = receive
        with patch.object(socket, "getaddrinfo", return_value=[public]), \
             patch.object(socket, "socket", return_value=channel):
            payload = ing._fetch_public(replace(SOURCE, url="http://example.org/feed"))
        self.assertEqual(payload, RSS)
        channel.connect.assert_called_once_with(("93.184.216.34", 80))

    def test_redirect_hostname_resolving_private_is_rejected(self):
        public = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 80))
        private = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.1", 80))
        channel = Mock()
        connection = Mock()
        response = Mock(status=302)
        response.getheader.side_effect = lambda name, default=None: "http://next.example.org/feed" if name == "Location" else default
        connection.getresponse.return_value = response
        with patch.object(socket, "getaddrinfo", side_effect=[[public], [private]]), \
             patch.object(socket, "socket", return_value=channel) as sockets, \
             patch.object(ing.http.client, "HTTPConnection", return_value=connection):
            with self.assertRaises(ing.IngestionError):
                ing._fetch_public(replace(SOURCE, url="http://example.org/feed"))
        self.assertEqual(sockets.call_count, 1)

    def test_tls_uses_original_hostname_and_validating_context(self):
        public = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))
        channel = Mock()
        context = Mock()
        context.wrap_socket.return_value = channel
        response = Mock(status=200)
        response.getheader.side_effect = lambda name, default=None: default
        response.read1.side_effect = [RSS, b""]
        connection = Mock()
        connection.getresponse.return_value = response
        with patch.object(socket, "getaddrinfo", return_value=[public]), \
             patch.object(socket, "socket", return_value=channel), \
             patch.object(ing.ssl, "create_default_context", return_value=context) as create_context, \
             patch.object(ing.http.client, "HTTPConnection", return_value=connection):
            self.assertEqual(ing._fetch_public(SOURCE), RSS)
        create_context.assert_called_once_with()
        context.wrap_socket.assert_called_once_with(channel, server_hostname="example.org")

    def test_newsletter_attachment_is_not_used_as_body(self):
        payload = b'''Subject: Evaluation newsletter
MIME-Version: 1.0
Content-Type: multipart/mixed; boundary="example"

--example
Content-Type: text/plain

The research newsletter describes practical evaluation.
--example
Content-Type: text/plain
Content-Disposition: attachment; filename="unrelated.txt"

This attachment must not enter the article.
--example--
'''
        article = ing.import_newsletter(payload, SOURCE, NOW)[0]
        self.assertNotIn("attachment", article.excerpt)
        self.assertIn("practical evaluation", article.excerpt)


if __name__ == "__main__":
    unittest.main()
