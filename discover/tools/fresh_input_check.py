"""Collect current public inputs, then verify truthful recommendation placement.

Reuses the reviewed fixed-host, credential-free collection guard. Raw publisher
content stays private in an isolated technical profile, never participant data.
"""
from __future__ import annotations

from pathlib import Path
import datetime as dt
import html.parser
from html import escape
import json
import sys
import xml.etree.ElementTree as ET

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from discover.tools import source_input_check as harness

RESOURCES = {
    "newsletter": "https://ai.tldr.tech/p/2026-12-08-tldr-ai",
    "transcript": "https://science.nasa.gov/solar-system/skywatching/skywatching-tips/whats-up-december-2026-skywatching-tips-from-nasa/",
    "video_feed": "https://www.youtube.com/feeds/videos.xml?channel_id=UCryGec9PdUCLjpJW2mgCuLw",
    "nasa_policy": "https://www.nasa.gov/nasa-brand-center/images-and-media/",
    "bbc": "https://feeds.bbci.co.uk/news/technology/rss.xml",
    "guardian": "https://www.theguardian.com/technology/rss",
}
VIDEO_URL = "https://www.youtube.com/watch?v=PEar9X3NBNM"
# Declare the same technical interests before seeing either ranking result.
INTERESTS = ("AI", "technology", "science")


class PublisherText(html.parser.HTMLParser):
    """Read specific publisher body boundaries; never run embedded page code."""
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack, self.metadata, self.jsonld, self.video_links = [], {}, [], []
        self.newsletter_depth, self.newsletter_count, self.newsletter = None, 0, []
        self.heading, self.script, self.paragraph = None, None, None
        self.in_transcript, self.transcript_started, self.transcript_ended = False, False, False
        self.paragraphs = []

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if tag == "meta":
            key = attrs.get("property", attrs.get("name", ""))
            self.metadata.setdefault(key, []).append(attrs.get("content", ""))
        if tag == "iframe" and attrs.get("src"):
            self.video_links.append(attrs["src"])
        if tag not in self.VOID:
            self.stack.append(tag)
        if tag == "script" and attrs.get("type") == "application/ld+json":
            self.script = []
        if tag == "div" and attrs.get("id") == "content-blocks":
            self.newsletter_depth, self.newsletter_count = len(self.stack), self.newsletter_count + 1
        if self.newsletter_depth is not None and tag in ("p", "div", "li", "br", "h1", "h2", "h3", "tr"):
            self.newsletter.append("\n")
        if tag == "h2":
            self.heading = []
        if self.in_transcript and tag == "p" and "wp-block-paragraph" in attrs.get("class", "").split() and not any(t in self.stack for t in ("figure", "figcaption")):
            self.paragraph = []

    def handle_endtag(self, tag):
        if tag == "script" and self.script is not None:
            self.jsonld.append("".join(self.script))
            self.script = None
        if tag == "h2" and self.heading is not None:
            heading = " ".join("".join(self.heading).split())
            if heading == "Transcript":
                if self.transcript_started:
                    raise ValueError("Multiple transcript sections are ambiguous.")
                self.transcript_started, self.in_transcript = True, True
            elif self.in_transcript:
                self.transcript_ended = heading == "Learn More and Get Involved"
                self.in_transcript = False
            self.heading = None
        if tag == "p" and self.paragraph is not None:
            self.paragraphs.append(" ".join("".join(self.paragraph).split()))
            self.paragraph = None
        if tag in self.stack:
            index = len(self.stack) - 1 - self.stack[::-1].index(tag)
            self.stack = self.stack[:index]
            if self.newsletter_depth is not None and len(self.stack) < self.newsletter_depth:
                self.newsletter_depth = None
        if self.newsletter_depth is not None and tag in ("p", "div", "li", "h1", "h2", "h3", "tr"):
            self.newsletter.append("\n")

    def handle_data(self, text):
        if self.script is not None:
            self.script.append(text)
        if any(tag in self.stack for tag in ("script", "style", "template")):
            return
        if self.heading is not None:
            self.heading.append(text)
        if self.paragraph is not None:
            self.paragraph.append(text)
        if self.newsletter_depth is not None:
            self.newsletter.append(text)


def aware(value):
    result = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError("A verified publication timezone is required.")
    return result


def parse_publisher(payload):
    parser = PublisherText()
    parser.feed(payload.decode("utf-8"))
    parser.close()
    return parser


def extract_newsletter(payload):
    parser = parse_publisher(payload)
    if parser.newsletter_count != 1:
        raise ValueError("The exact newsletter body must be present once.")
    title = set(value.strip() for value in parser.metadata.get("og:title", []))
    dates = set(parser.metadata.get("article:published_time", []))
    if len(title) != 1 or len(dates) != 1:
        raise ValueError("The original title and publication timestamp must be unambiguous.")
    title, published = next(iter(title)), next(iter(dates))
    matches = []

    def inspect(value):
        if isinstance(value, dict):
            types = value.get("@type", [])
            if isinstance(types, str):
                types = [types]
            if any(t in types for t in ("Article", "NewsArticle", "BlogPosting")) and "datePublished" in value:
                matches.append(aware(value["datePublished"]))
            for child in value.values():
                inspect(child)
        elif isinstance(value, list):
            for child in value:
                inspect(child)

    for source in parser.jsonld:
        inspect(json.loads(source))
    if not matches or any(value != aware(published) for value in matches):
        raise ValueError("Publisher metadata and structured publication evidence disagree.")
    body = "\n".join(line for line in (" ".join(line.split()) for line in "".join(parser.newsletter).splitlines()) if line)
    if not body or len(body.encode("utf-8")) > 200_000:
        raise ValueError("The actual newsletter body is missing or too large.")
    return body, title, published


def extract_transcript(payload, feed_payload):
    parser = parse_publisher(payload)
    if not parser.transcript_started or not parser.transcript_ended or not parser.paragraphs:
        raise ValueError("The bounded NASA transcript section is unavailable.")
    if not any(link.split("?", 1)[0] == "https://www.youtube.com/embed/PEar9X3NBNM" for link in parser.video_links):
        raise ValueError("Publisher and YouTube video association is not verified.")
    # Match the exact official video entry; use published, never updated.
    feed_text = feed_payload.decode("utf-8-sig")
    if "<!DOCTYPE" in feed_text.upper() or "<!ENTITY" in feed_text.upper():
        raise ValueError("Entity declarations are not supported.")
    namespaces = {"atom": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}
    class NoDoctype(ET.TreeBuilder):
        def doctype(self, name, public_id, system_id):
            raise ValueError("Document type declarations are not supported.")

    tree = ET.fromstring(feed_text, parser=ET.XMLParser(target=NoDoctype()))

    def one_text(node, selector):
        values = node.findall(selector, namespaces)
        if len(values) != 1 or not values[0].text or not values[0].text.strip():
            raise ValueError("Required source identity and timestamp fields must be unique.")
        return values[0].text.strip()

    channel_id = one_text(tree, "yt:channelId")
    channel_url = one_text(tree, "atom:author/atom:uri")
    if channel_id not in ("UCryGec9PdUCLjpJW2mgCuLw", "ryGec9PdUCLjpJW2mgCuLw") or channel_url != "https://www.youtube.com/channel/UCryGec9PdUCLjpJW2mgCuLw":
        raise ValueError("The official channel identity does not match.")
    entries = [entry for entry in tree.findall("atom:entry", namespaces) if entry.findtext("yt:videoId", namespaces=namespaces) == "PEar9X3NBNM"]
    if len(entries) != 1:
        raise ValueError("The exact video must occur once in the official channel feed.")
    entry = entries[0]
    if one_text(entry, "atom:id") != "yt:video:PEar9X3NBNM" or one_text(entry, "yt:videoId") != "PEar9X3NBNM" or one_text(entry, "yt:channelId") not in ("UCryGec9PdUCLjpJW2mgCuLw", "ryGec9PdUCLjpJW2mgCuLw") or one_text(entry, "atom:author/atom:uri") != channel_url:
        raise ValueError("Video entry identity disagrees with the official channel.")
    links = [link.get("href") for link in entry.findall("atom:link", namespaces) if link.get("rel", "alternate") == "alternate"]
    if links != [VIDEO_URL]:
        raise ValueError("The original video permalink is ambiguous or different.")
    published = one_text(entry, "atom:published")
    title = one_text(entry, "atom:title")
    aware(published)
    return "\n\n".join(parser.paragraphs), title, published


def validate(profile, root, canaries, events):
    import contextlib
    import io
    import tempfile
    from discover.__main__ import main as cli
    from discover.contracts import Source
    from discover.ingestion import import_newsletter, import_transcript, parse_feed
    from discover.service import DiscoverService
    from discover.ui import standalone_document
    from discover.web import DiscoverWeb

    code_names = ("contracts.py", "ingestion.py", "service.py", "__main__.py", "ui.py", "web.py", "tools/source_input_check.py", "tools/fresh_input_check.py")
    code_hashes = {name: harness.digest((root / "discover" / name).read_bytes()) for name in code_names}
    run = Path(tempfile.mkdtemp(prefix="fresh-validation-", dir=profile))
    collection_path = profile / "collection.json"
    if collection_path.stat().st_size > 1_000_000:
        raise ValueError("Collection metadata is too large.")
    collection = json.loads(collection_path.read_text(encoding="utf-8"))
    rows, payloads = {}, {}
    for row in collection["captures"]:
        name = row["id"]
        if name not in RESOURCES or row["url"] != RESOURCES[name] or row["status"] != "ok" or name in rows:
            raise ValueError("Unexpected, failed or duplicate public input.")
        path = (profile / row["file"]).resolve()
        if path.parent != profile or path.stat().st_size > 2_000_000:
            raise ValueError("Capture path or size is invalid.")
        payload = path.read_bytes()
        if len(payload) != row["bytes"] or harness.digest(payload) != row["sha256"]:
            raise ValueError("Capture integrity failed.")
        rows[name], payloads[name] = row, payload
    if set(rows) != set(RESOURCES):
        raise ValueError("Required actual input is missing.")
    newsletter_body, newsletter_title, newsletter_date = extract_newsletter(payloads["newsletter"])
    transcript_body, transcript_title, transcript_date = extract_transcript(payloads["transcript"], payloads["video_feed"])
    files = {"newsletter": run / "tldr-ai-2026-12-08.txt", "transcript": run / "nasa-december-2026-transcript.txt"}
    files["newsletter"].write_text(newsletter_body, encoding="utf-8", newline="\n")
    files["transcript"].write_text(transcript_body, encoding="utf-8", newline="\n")
    newsletter_source = Source("tldr-ai-2026-12-08", RESOURCES["newsletter"], newsletter_title, "newsletter")
    transcript_source = Source("nasa-december-2026", VIDEO_URL, "NASA JPL", "transcript")
    issue = import_newsletter(newsletter_body.encode("utf-8"), newsletter_source, aware(rows["newsletter"]["retrieved_at"]), published_at=newsletter_date)[0]
    transcript = import_transcript(transcript_body, transcript_source, aware(rows["transcript"]["retrieved_at"]), transcript_title, published_at=transcript_date)[0]
    reference = aware(harness.stamp())
    checks, commands = [], []

    def check(label, passed):
        checks.append({"check": label, "passed": bool(passed)})

    for item in (issue, transcript):
        check(item.kind + " is actually current without changing source dates", 0 <= (reference - aware(item.published_at)).total_seconds() <= 14 * 86400)
    check("Actual spoken section excludes photo credits and page navigation", transcript_body.startswith("A spacecraft bound for Jupiter") and
          "I'm Raquel Villanueva" in transcript_body and not any(word in transcript_body for word in ("Kevin Key", "Peter Thoeny", "Learn More and Get Involved", "CC BY")))

    def call(data, arguments, as_of):
        output = io.StringIO()
        argv = ["--data-dir", str(data), "--interests", ",".join(INTERESTS), "--as-of", as_of, *arguments]
        with contextlib.redirect_stdout(output):
            status = cli(argv)
        if status != 0:
            raise RuntimeError("Production Discover CLI failed for a verified actual input.")
        commands.append({"arguments": argv, "exit_code": status})
        return json.loads(output.getvalue())

    results = {}
    for mode in ("focused", "mixed"):
        data = run / mode
        for _ in range(2):
            call(data, ["import-newsletter", str(files["newsletter"]), "--url", issue.url, "--source-id", issue.source_id,
                        "--name", newsletter_title, "--published-at", newsletter_date], rows["newsletter"]["retrieved_at"])
            call(data, ["import-transcript", str(files["transcript"]), "--url", transcript.url, "--source-id", transcript.source_id,
                        "--name", "NASA JPL", "--title", transcript_title, "--published-at", transcript_date], rows["transcript"]["retrieved_at"])
        if mode == "mixed":
            for name in ("bbc", "guardian"):
                call(data, ["import-feed", str(profile / rows[name]["file"]), "--url", RESOURCES[name], "--source-id", name,
                            "--name", name.title()], rows[name]["retrieved_at"])
        service = DiscoverService(data, interests=INTERESTS)
        snapshot = service.generate_digest(reference)
        original = service.get_snapshot(snapshot["snapshot_id"])
        view = service.get_discover_view(reference)
        html = standalone_document(view, "technical-check")
        (run / (mode + "-view.html")).write_text(html, encoding="utf-8", newline="\n")
        ranks = []
        for item in (issue, transcript):
            candidates = [(index + 1, row) for index, row in enumerate(snapshot["candidates"]) if row["id"] == item.id]
            check(mode + " contains one eligible " + item.kind, len(candidates) == 1)
            rank, candidate = candidates[0] if candidates else (None, {})
            selected = item.id in {row["id"] for row in snapshot["items"]}
            ranks.append({"id": item.id, "kind": item.kind, "rank": rank, "score": candidate.get("score"), "selected": selected,
                          "published_at": item.published_at, "fetched_at": item.fetched_at, "url": item.url,
                          "exclusion_reasons": [row["exclusion_reason"] for row in snapshot["excluded_candidates"] if row["id"] == item.id]})
            if mode == "focused":
                check("Focused recommendation displays the actual " + item.kind, selected and item.id in html and escape(item.title, quote=True) in html)
        check(mode + " recommendations equal unchanged production ranking", snapshot["items"] == snapshot["candidates"][:5])
        check(mode + " starts with no feedback or affinity", not snapshot["profile"]["feedback"] and not snapshot["profile"]["source_weights"] and not snapshot["profile"]["topic_weights"])
        check(mode + " remains marked as technical replay", snapshot["replay"] is True)
        if mode == "focused":
            check("Focused list honestly contains two of five without padding", snapshot["candidate_count"] == 2 and len(view["items"]) == 2 and "2 of 5" in html)
            app = DiscoverWeb(service, (), clock=lambda: reference)
            for item in (issue, transcript):
                form = {"csrf": app.csrf, "id": item.id, "snapshot_id": snapshot["snapshot_id"], "event_id": "open-" + item.kind}
                status, location, _ = app.action("/discover/open", form)
                check("Open targets actual " + item.kind + " permalink", status == 303 and location == item.url)
        check(mode + " snapshot remains immutable", original == service.get_snapshot(snapshot["snapshot_id"]))
        results[mode] = {"snapshot": snapshot, "view": view, "ranks": ranks, "rendered_file": mode + "-view.html"}

    # Regression with real evidence: a later YouTube metadata refresh must not
    # replace the imported speech. Extra channel entries stay in this third DB.
    preservation_data = run / "preservation"
    call(preservation_data, ["import-transcript", str(files["transcript"]), "--url", transcript.url, "--source-id", transcript.source_id,
                            "--name", "NASA JPL", "--title", transcript_title, "--published-at", transcript_date], rows["transcript"]["retrieved_at"])
    preservation = DiscoverService(preservation_data, interests=INTERESTS)
    before = preservation.get_article(transcript.id)
    feed_source = Source("nasa-jpl-video-feed", RESOURCES["video_feed"], "NASA JPL video feed")
    refresh = preservation.refresh_sources([feed_source], aware(rows["video_feed"]["retrieved_at"]), fetcher=lambda _: payloads["video_feed"], replay=True)
    after = preservation.get_article(transcript.id)
    check("Actual video metadata refresh preserves explicit transcript wholesale", before == after)
    check("Video source health still records successful refresh", refresh["successful_sources"] == 1)
    check("No external network requests during offline validation", not events)
    check("Code remains unchanged throughout validation", all(harness.digest((root / "discover" / name).read_bytes()) == value for name, value in code_hashes.items()))
    report = {"purpose": "Current public inputs in real production recommendation views; technical validation, not a participant study",
              "completed_at": harness.stamp(), "reference_time": reference.isoformat(), "code_sha256": code_hashes,
              "collection_sha256": harness.digest(collection_path.read_bytes()), "captures": list(rows.values()),
              "interests_declared_before_ranking": list(INTERESTS), "ranking_changed": False, "source_dates_changed": False,
              "publication_evidence": {"newsletter": {"metadata": newsletter_date, "field": "article:published_time and JSON-LD datePublished"},
                                       "transcript": {"metadata": transcript_date, "field": "Official YouTube Atom entry published", "video_id": "PEar9X3NBNM"}},
              "extraction": {"newsletter": "Only div#content-blocks text, excluding scripts/styles/templates; whitespace normalized",
                             "transcript": "Only wp-block-paragraph paragraphs between Transcript and Learn More and Get Involved headings; image captions/credits excluded",
                             "transcript_paragraphs": len(parse_publisher(payloads["transcript"]).paragraphs),
                             "body_hashes": {name: harness.digest(path.read_bytes()) for name, path in files.items()},
                             "body_bytes": {name: path.stat().st_size for name, path in files.items()}},
              "results": results, "preservation": {"before": before, "after": after, "refresh": refresh}, "commands": commands,
              "checks": checks, "all_checks_passed": all(row["passed"] for row in checks), "denial_canaries": canaries,
              "human_observations": 0, "paid_api_calls": 0, "study_eligible": False, "network_requests_during_validation": len(events)}
    harness.save_json(run / "validation.json", report)
    print(json.dumps({"report": str(run / "validation.json"), "checks": len(checks), "passed": report["all_checks_passed"],
                      "failed_checks": [row["check"] for row in checks if not row["passed"]],
                      "mixed_ranks": results["mixed"]["ranks"]}), flush=True)
    return 0 if report["all_checks_passed"] else 1


if __name__ == "__main__":
    harness.RESOURCES = RESOURCES
    harness.CODE_FILES = (*harness.CODE_FILES, "tools/fresh_input_check.py")
    harness.validate = validate
    raise SystemExit(harness.main())
