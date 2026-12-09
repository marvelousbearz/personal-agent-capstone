"""Read public feeds or explicitly supplied English text without mailbox access.

The network transport pins each connection to a checked public address, ignores
proxy environment settings, validates every redirect, and never forwards secrets.
No network call occurs unless fetch_sources is called without a fake fetcher.
"""

from __future__ import annotations

import datetime as dt
import email.policy
import email.utils
import hashlib
import html
import http.client
import io
import ipaddress
import itertools
import re
import socket
import ssl
import threading
import time
import unicodedata
import urllib.parse
import xml.etree.ElementTree as ET
from dataclasses import replace
from email.parser import BytesParser
from html.parser import HTMLParser

from .contracts import Article, RefreshBatch, Source, SourceStatus


MAX_FEED_BYTES = 2_000_000
MAX_IMPORT_BYTES = 200_000
MAX_ITEMS = 200
MAX_SOURCES = 12
MAX_REDIRECTS = 4
FETCH_TIMEOUT = 12.0
TRACKING_KEYS = frozenset({"fbclid", "gclid", "dclid", "msclkid", "mc_cid", "mc_eid"})
BBC_RSS_TRACKING_KEYS = frozenset({"at_campaign", "at_medium"})
SECRET_QUERY_KEYS = frozenset({"key", "api_key", "apikey", "token", "access_token", "auth",
                               "authorization", "password", "secret", "signature", "sig",
                               "x-amz-credential", "x-amz-signature"})
EFF_HOSTS = frozenset({"eff.org", "www.eff.org"})
EFF_REPORT_EVIDENCE = "EFF press release identifies report: "
EFF_REPORT_LABELS = frozenset({"a new report", "the new report", "the report", "our new report", "our report"})
NASA_CONTENT = "{http://purl.org/rss/1.0/modules/content/}encoded"


class IngestionError(ValueError):
    """A safe, fixed English explanation suitable for presentation."""


def _reference(as_of: dt.datetime) -> dt.datetime:
    if not isinstance(as_of, dt.datetime) or as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("The reference time must be timezone-aware.")
    return as_of.astimezone(dt.timezone.utc)


def _public_address(value: str) -> bool:
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return False
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    return address.is_global and not any((address.is_multicast, address.is_reserved,
                                          address.is_unspecified, address.is_loopback,
                                          address.is_link_local, address.is_private))


def canonical_url(url: str) -> str:
    """Return a public HTTP(S) URL without credentials, fragments or trackers.

Domain names are checked syntactically here; the fetch transport checks DNS and
pins the connection. Only ordinary HTTP(S) ports are supported.
"""
    if not isinstance(url, str) or not url or len(url) > 4096:
        raise IngestionError("A valid public HTTP or HTTPS URL is required.")
    if any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in url) or "\\" in url:
        raise IngestionError("The URL contains unsupported characters.")
    if re.search(r"%(?:0[0-9a-f]|1[0-9a-f]|7f)", url, re.I):
        raise IngestionError("The URL contains unsupported characters.")
    try:
        parts = urllib.parse.urlsplit(url)
        if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
            raise ValueError
        if parts.username is not None or parts.password is not None:
            raise ValueError
        host = (parts.hostname or "").rstrip(".").lower()
        if not host or "%" in host or host in ("localhost", "localhost.localdomain"):
            raise ValueError
        if host.endswith((".localhost", ".local", ".internal", ".home", ".lan")):
            raise ValueError
        port = parts.port
        default_port = 443 if parts.scheme.lower() == "https" else 80
        if port not in (None, default_port):
            raise ValueError
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            host = host.encode("idna").decode("ascii")
            if "." not in host or len(host) > 253:
                raise ValueError
            if any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                   for label in host.split(".")):
                raise ValueError
            # Nonstandard numeric IPv4 spellings must not reach a resolver.
            if all(re.fullmatch(r"(?:[0-9]+|0x[0-9a-f]+)", label) for label in host.split(".")):
                raise ValueError
        else:
            if not _public_address(str(ip)):
                raise ValueError
            host = "[" + ip.compressed + "]" if ip.version == 6 else ip.compressed
        query = urllib.parse.parse_qsl(parts.query, keep_blank_values=True, max_num_fields=100)
        if any(key.lower() in SECRET_QUERY_KEYS for key, _ in query):
            raise ValueError
        query = [(key, value) for key, value in query
                 if not key.lower().startswith("utm_") and key.lower() not in TRACKING_KEYS]
        # Remove only the BBC RSS tags observed in public feed article links.
        # Do not reinterpret these names on unrelated hosts or other values.
        if any(host == domain or host.endswith("." + domain) for domain in ("bbc.com", "bbc.co.uk")):
            query = [(key, value) for key, value in query
                     if not (key.lower() in BBC_RSS_TRACKING_KEYS and value.lower() == "rss")]
        return urllib.parse.urlunsplit((parts.scheme.lower(), host, parts.path or "/",
                                       urllib.parse.urlencode(sorted(query)), ""))
    except (ValueError, UnicodeError):
        raise IngestionError("Only public HTTP or HTTPS URLs without credentials are supported.") from None


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.hidden: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "template"):
            self.hidden.append(tag)
        if tag in ("p", "div", "br", "li", "h1", "h2", "h3", "tr"):
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if self.hidden and tag == self.hidden[-1]:
            self.hidden.pop()
        if tag in ("p", "div", "li", "h1", "h2", "h3", "tr"):
            self.parts.append(" ")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def _plain(value: str, limit: int) -> str:
    parser = _TextExtractor()
    parser.feed(value)
    parser.close()
    text = html.unescape("".join(parser.parts))
    text = "".join(char if char.isspace() or unicodedata.category(char)[0] != "C" else " "
                   for char in text)
    return re.sub(r"\s+", " ", text).strip()[:limit].strip()


def _english_text(value: str) -> bool:
    """Conservative script screen, not a statistical language detector."""
    letters = [char for char in value if char.isalpha()]
    return bool(letters) and all("LATIN" in unicodedata.name(char, "") for char in letters)


def _source(source: Source) -> Source:
    if not isinstance(source, Source) or not isinstance(source.id, str) or not source.id.strip():
        raise IngestionError("A source identifier is required.")
    if len(source.id) > 200 or any(ord(char) < 32 for char in source.id):
        raise IngestionError("The source identifier is invalid.")
    name = _plain(source.name, 120)
    if not _english_text(name):
        raise IngestionError("An English source name is required.")
    return replace(source, url=canonical_url(source.url), name=name)


def _published(value: str | None) -> str | None:
    if not value:
        return None
    try:
        stamp = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError, OverflowError):
        try:
            stamp = dt.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except (TypeError, ValueError, OverflowError):
            return None
    # An unknown timezone is not silently inferred from the importing machine.
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        return None
    try:
        return stamp.astimezone(dt.timezone.utc).isoformat()
    except (ValueError, OverflowError):
        # A valid local date near a calendar boundary can overflow in UTC.
        # Keep it unknown instead of discarding the source's healthy entries.
        return None


def _explicit_published(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        stamp = dt.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        if stamp.tzinfo is None or stamp.utcoffset() is None:
            raise ValueError
        return stamp.astimezone(dt.timezone.utc).isoformat()
    except (AttributeError, TypeError, ValueError, OverflowError):
        raise IngestionError("The publication time must be a valid ISO datetime with a timezone and a representable UTC value.") from None


def _article(source: Source, title: str, url: str, excerpt: str, published: str | None,
             as_of: dt.datetime, evidence_kind: str, kind: str | None = None) -> Article:
    title = _plain(title, 300)
    excerpt = _plain(excerpt, 2400)
    if not _english_text(title) or (excerpt and not _english_text(excerpt)):
        raise IngestionError("Only English-language items are supported.")
    url = canonical_url(url)
    content_hash = hashlib.sha256((title + "\n" + excerpt).encode("utf-8")).hexdigest()
    return Article(
        id="discover-" + hashlib.sha256(url.encode("utf-8")).hexdigest(),
        title=title, url=url, source_id=source.id, source_name=source.name,
        source_url=source.url, published_at=_published(published),
        fetched_at=as_of.isoformat(), excerpt=excerpt, content_hash=content_hash,
        kind=kind or source.kind, evidence_kind=evidence_kind,
        provenance=("Source: " + source.name, "Source URL: " + source.url, "Article URL: " + url,
                    "Evidence: " + evidence_kind, "Retrieved at: " + as_of.isoformat()),
    )


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _child(item, names: tuple[str, ...]) -> str:
    for name in names:
        for child in item:
            if _local(child.tag) == name:
                return " ".join(child.itertext()).strip()
    return ""


class _MarkedText(_TextExtractor):
    """Read completed matching HTML elements from a feed field."""

    def __init__(self, tag, select):
        super().__init__()
        self.tag, self.select = tag, select
        self.marker = None
        self.depth = 0
        self.invalid = False
        self.matches = []

    def handle_starttag(self, tag, attrs):
        if tag in ("nav", "header", "footer", "aside", "figure", "figcaption"):
            self.hidden.append(tag)
        if not self.hidden and tag == self.tag:
            if self.depth:
                self.depth += 1
                self.invalid = True
            else:
                self.marker = self.select(dict(attrs))
                self.parts.clear()
                self.depth = 1
                self.invalid = False
        super().handle_starttag(tag, attrs)

    def handle_data(self, data):
        if self.marker is not None:
            super().handle_data(data)

    def handle_endtag(self, tag):
        if tag == self.tag and self.depth and not self.hidden:
            self.depth -= 1
            if not self.depth:
                if self.marker is not None and not self.invalid:
                    self.matches.append((self.marker, "".join(self.parts)))
                self.marker = None
                self.parts.clear()
        super().handle_endtag(tag)


def _eff_path(url, prefix):
    parts = urllib.parse.urlsplit(url)
    return parts.hostname in EFF_HOSTS and parts.path.startswith(prefix)


def _eff_report_link(article, markup):
    if not (_eff_path(article.source_url, "/") and _eff_path(article.url, "/press/releases/")):
        return None
    parser = _MarkedText("a", lambda attrs: attrs.get("href"))
    parser.feed(markup)
    parser.close()
    targets = set()
    for href, label in parser.matches:
        if " ".join(label.casefold().split()) not in EFF_REPORT_LABELS:
            continue
        try:
            target = canonical_url(urllib.parse.urljoin(article.url, href))
        except IngestionError:
            continue
        if _eff_path(target, "/deeplinks/"):
            targets.add(target)
    return next(iter(targets)) if len(targets) == 1 else None


def _apod_excerpt(item):
    parser = _MarkedText("p", lambda attrs: True if
                         "media-detail-hero__description" in (attrs.get("class") or "").split() else None)
    parser.feed(item.findtext(NASA_CONTENT, default=""))
    parser.close()
    if len(parser.matches) != 1:
        return ""
    # Require the editorial label. Other hero copy may be navigation or credits.
    _, text = parser.matches[0]
    return html.escape(text) if text.lstrip().startswith("Explanation:") else ""


class _FeedTreeBuilder(ET.TreeBuilder):
    def doctype(self, name, pubid, system):
        # Parser-level protection also covers UTF-16/UTF-32 encoded declarations.
        raise IngestionError("XML declarations defining entities are not supported.")


def parse_feed(payload: bytes, source: Source, as_of: dt.datetime) -> list[Article]:
    """Parse RSS 2, RSS/RDF or namespaced Atom; skip unsupported individual items."""
    stamp = _reference(as_of)
    source = _source(source)
    if not isinstance(payload, bytes) or not payload or len(payload) > MAX_FEED_BYTES:
        raise IngestionError("The feed is empty or exceeds the size limit.")
    if re.search(br"<!\s*(?:DOCTYPE|ENTITY)\b", payload, re.I):
        raise IngestionError("XML declarations defining entities are not supported.")
    try:
        root = ET.fromstring(payload, parser=ET.XMLParser(target=_FeedTreeBuilder()))
    except ET.ParseError:
        raise IngestionError("The source did not return valid feed XML.") from None
    root_kind = _local(root.tag)
    if root_kind not in ("rss", "rdf", "feed"):
        raise IngestionError("The source format is not RSS or Atom.")
    wanted = "entry" if root_kind == "feed" else "item"
    articles = []
    for item in [node for node in root.iter() if _local(node.tag) == wanted][:MAX_ITEMS]:
        try:
            title = _child(item, ("title",))
            if root_kind == "feed":
                links = [node for node in item if _local(node.tag) == "link"
                         and node.get("rel", "alternate") == "alternate"]
                link = next((node.get("href", "") for node in links
                             if node.get("type", "text/html") in ("text/html", "application/xhtml+xml")), "")
                published = _child(item, ("published", "updated"))
            else:
                link = _child(item, ("link",))
                published = _child(item, ("pubdate", "date"))
            if not title or not link:
                continue
            excerpt = _child(item, ("description", "summary", "content", "encoded"))
            if not excerpt:
                excerpt = next((" ".join(node.itertext()).strip() for node in item.iter()
                                if _local(node.tag) == "description"), "")
            url = canonical_url(urllib.parse.urljoin(source.url, link))
            parts = urllib.parse.urlsplit(url)
            source_parts = urllib.parse.urlsplit(source.url)
            apod = (source_parts.hostname == "www.nasa.gov" and source_parts.path == "/news-release/feed/"
                    and parts.hostname == "science.nasa.gov" and parts.path.startswith("/image-article/apod-"))
            if apod:
                excerpt = _apod_excerpt(item)
            is_video = any(_local(node.tag) == "videoid" for node in item.iter())
            article = _article(source, title, url, excerpt,
                               published, stamp, "video_metadata" if is_video else "feed_excerpt")
            # Preserve the supplied byline without treating it as a verified identity.
            # This travels with existing evidence rather than changing the schema.
            authors = []
            for node in item:
                if _local(node.tag) not in ("creator", "author"):
                    continue
                author = _plain(_child(node, ("name",)) or (node.text or ""), 200)
                if author and author not in authors:
                    authors.append(author)
                if len(authors) == 8:
                    break
            if authors:
                article = replace(article, provenance=article.provenance + ("Byline: " + "; ".join(authors),))
            report = _eff_report_link(article, excerpt)
            if report:
                article = replace(article, provenance=article.provenance + (EFF_REPORT_EVIDENCE + report,))
            if apod and excerpt:
                article = replace(article, provenance=article.provenance + ("Excerpt: NASA RSS APOD explanation",))
            articles.append(article)
        except (IngestionError, ValueError, UnicodeError):
            # One malformed entry must not discard healthy entries from the source.
            continue
    return deduplicate(articles)


def _resolve_public(host: str, port: int, timeout: float = FETCH_TIMEOUT):
    # System DNS has no portable timeout parameter. A daemon resolver may finish
    # later, but cannot open a connection after this waiting request times out.
    completed = threading.Event()
    result = {}
    def resolve():
        try:
            result["addresses"] = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except Exception:
            result["error"] = True
        finally:
            completed.set()
    threading.Thread(target=resolve, name="discover-dns", daemon=True).start()
    if not completed.wait(max(0, timeout)):
        raise IngestionError("The source request timed out.")
    if result.get("error"):
        raise IngestionError("The source host could not be resolved.") from None
    addresses = result.get("addresses", [])
    if not addresses or any(not _public_address(item[4][0]) for item in addresses):
        raise IngestionError("The source resolves to a prohibited network address.")
    return addresses


def _http_status_message(status: int) -> str:
    """Describe a numeric HTTP failure without reflecting server-controlled text."""
    if type(status) is not int or not 100 <= status <= 599:
        return "The source returned an invalid HTTP status. Check the feed URL."
    hints = {
        401: "Authentication is required. Choose a public feed that does not require sign-in.",
        403: "Access was denied. Check whether the publisher offers an accessible public feed.",
        404: "The feed URL is unavailable. Check the publisher's current feed URL.",
        408: "The source timed out. Try again later.",
        410: "The feed has been removed. Check the publisher's current feed URL.",
        429: "The source rate limit was reached. Wait before refreshing again.",
    }
    fallback = ("The source has a server error. Try again later." if status >= 500 else
                "The source did not return a usable feed. Check the feed URL.")
    return "HTTP " + str(status) + ": " + hints.get(status, fallback)


def _reject_retired_reddit_feed(url: str) -> None:
    """Reject the retired public RSS interface before any DNS or HTTP request."""
    parts = urllib.parse.urlsplit(url)
    host = parts.hostname or ""
    path = urllib.parse.unquote(parts.path).rstrip("/").lower()
    if (host == "reddit.com" or host.endswith(".reddit.com")) and path.endswith(".rss"):
        raise IngestionError(
            "Reddit RSS support ended on 2026-11-13. Approved Reddit access is required; "
            "choose another public feed while access is unavailable.")


class _DeadlineReader(io.RawIOBase):
    def __init__(self, owner):
        self.owner = owner

    def readable(self):
        return True

    def readinto(self, target):
        self.owner.set_remaining_timeout()
        return self.owner.channel.recv_into(target)

    def close(self):
        if not self.closed:
            self.owner.readers -= 1
            if self.owner.closing and self.owner.readers == 0:
                self.owner.channel.close()
        super().close()


class _DeadlineSocket:
    """Keep the overall deadline during header and body reads, including TLS."""
    def __init__(self, channel, deadline):
        self.channel, self.deadline = channel, deadline
        self.readers, self.closing = 0, False

    def set_remaining_timeout(self):
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("The source request timed out.")
        self.channel.settimeout(remaining)

    def sendall(self, data):
        self.set_remaining_timeout()
        self.channel.sendall(data)

    def makefile(self, mode):
        if mode != "rb":
            raise ValueError("Only reading HTTP responses is supported.")
        self.readers += 1
        return io.BufferedReader(_DeadlineReader(self))

    def close(self):
        self.closing = True
        if self.readers == 0:
            self.channel.close()


def _fetch_public(source: Source) -> bytes:
    """Fetch with public-address pinning; validate each redirect before connecting."""
    current = canonical_url(source.url)
    deadline = time.monotonic() + FETCH_TIMEOUT
    visited = set()
    for _ in range(MAX_REDIRECTS + 1):
        _reject_retired_reddit_feed(current)
        if current in visited:
            raise IngestionError("The source has a redirect loop.")
        visited.add(current)
        parts = urllib.parse.urlsplit(current)
        host = parts.hostname
        port = 443 if parts.scheme == "https" else 80
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise IngestionError("The source request timed out.")
        addresses = _resolve_public(host, port, remaining)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise IngestionError("The source request timed out.")
        family, socktype, proto, _, address = addresses[0]
        connection = http.client.HTTPConnection(host, port, timeout=remaining)
        channel = None
        response = None
        try:
            channel = socket.socket(family, socktype, proto)
            channel.settimeout(remaining)
            # Use the already resolved numerical sockaddr, never resolve twice.
            channel.connect(address)
            if parts.scheme == "https":
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise IngestionError("The source request timed out.")
                channel.settimeout(remaining)
                channel = ssl.create_default_context().wrap_socket(channel, server_hostname=host)
            connection.sock = _DeadlineSocket(channel, deadline)
            target = parts.path + ("?" + parts.query if parts.query else "")
            connection.request("GET", target, headers={
                "User-Agent": "DaybookDiscover/1.0 (student RSS reader)",
                "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml",
                "Accept-Encoding": "identity", "Connection": "close",
            })
            response = connection.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                location = response.getheader("Location")
                if not location:
                    raise IngestionError("The source returned an invalid redirect.")
                next_url = canonical_url(urllib.parse.urljoin(current, location))
                if parts.scheme == "https" and urllib.parse.urlsplit(next_url).scheme != "https":
                    raise IngestionError("An insecure redirect was rejected.")
                current = next_url
                continue
            if response.status != 200:
                raise IngestionError(_http_status_message(response.status))
            if response.getheader("Content-Encoding", "identity").lower() not in ("identity", ""):
                raise IngestionError("Compressed feed responses are not supported.")
            declared_size = response.getheader("Content-Length")
            if declared_size and (not declared_size.isdigit() or int(declared_size) > MAX_FEED_BYTES):
                raise IngestionError("The feed exceeds the size limit.")
            chunks = []
            size = 0
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise IngestionError("The source request timed out.")
                # HTTPResponse may close a completed Connection: close socket
                # before the next read. The reader enforces the timeout while
                # bytes remain; do not touch a socket after EOF.
                part = response.read1(min(65536, MAX_FEED_BYTES + 1 - size))
                if not part:
                    break
                chunks.append(part)
                size += len(part)
                if size > MAX_FEED_BYTES:
                    raise IngestionError("The feed exceeds the size limit.")
            return b"".join(chunks)
        except IngestionError:
            raise
        except (OSError, http.client.HTTPException, ValueError):
            raise IngestionError("The source request failed or timed out.") from None
        finally:
            if response is not None:
                response.close()
            connection.close()
            if channel is not None:
                channel.close()
    raise IngestionError("The source exceeded the redirect limit.")


def fetch_sources(sources, as_of: dt.datetime, fetcher=None) -> RefreshBatch:
    """Fetch selected feeds independently. Inject fetcher(Source)->bytes in tests."""
    stamp = _reference(as_of)
    selected = list(itertools.islice(sources, MAX_SOURCES + 1))
    if len(selected) > MAX_SOURCES:
        raise ValueError("Too many sources were requested at once.")
    batch = RefreshBatch()
    transport = fetcher or _fetch_public
    for original in selected:
        safe_url = ""
        source_name = "Source"
        source_id = original.id if isinstance(original, Source) and isinstance(original.id, str) else "invalid-source"
        try:
            source = _source(original)
            safe_url, source_name = source.url, source.name
            if source.kind not in ("feed", "rss", "atom", "reddit", "youtube"):
                raise IngestionError("This source must be imported explicitly as text.")
            _reject_retired_reddit_feed(source.url)
            if fetcher is None:
                payload = transport(source)
            else:
                try:
                    payload = transport(source)
                except Exception:
                    raise IngestionError("The source request failed or timed out.") from None
            articles = parse_feed(payload, source, stamp)
            batch.articles.extend(articles)
            batch.statuses.append(SourceStatus(source.id, source.name, source.url,
                                               "ok" if articles else "empty", stamp.isoformat(),
                                               len(articles), "Feed parsed." if articles else
                                               "No supported English items were found."))
        except Exception as error:
            # Never expose the exception text from an arbitrary transport.
            message = str(error) if isinstance(error, IngestionError) else "The source could not be processed."
            batch.statuses.append(SourceStatus(source_id, source_name, safe_url,
                                               "error", stamp.isoformat(), 0, message))
    batch.articles = deduplicate(batch.articles)
    return batch


def import_newsletter(payload: bytes, source: Source, as_of: dt.datetime,
                      published_at: str | None = None) -> list[Article]:
    """Import an explicitly provided UTF-8 text or EML newsletter, never a mailbox.

The caller must supply the issue's original URL and confirm the right to use it.
Attachments are ignored. No URL in the message is fetched.
"""
    stamp, source = _reference(as_of), _source(source)
    supplied_date = _explicit_published(published_at)
    if not isinstance(payload, bytes) or not payload or len(payload) > MAX_IMPORT_BYTES:
        raise IngestionError("The supplied newsletter is empty or exceeds the size limit.")
    header = payload.split(b"\n\n", 1)[0][:4096]
    is_email = bool(re.search(br"(?im)^(?:subject|from|mime-version|content-type):", header))
    title, published = source.name, None
    if is_email:
        try:
            message = BytesParser(policy=email.policy.default).parsebytes(payload)
            title = str(message.get("Subject", source.name))
            published = str(message.get("Date", ""))
            body = message.get_body(preferencelist=("plain", "html"))
            if body is None:
                raise IngestionError("The newsletter has no readable text body.")
            content = body.get_content()
            if not isinstance(content, str):
                raise IngestionError("The newsletter has no readable text body.")
        except (LookupError, ValueError, UnicodeError):
            raise IngestionError("The newsletter could not be decoded as text.") from None
    else:
        try:
            content = payload.decode("utf-8-sig")
        except UnicodeError:
            raise IngestionError("Text newsletters must use UTF-8 encoding.") from None
    if not _plain(content, 2400):
        raise IngestionError("The newsletter has no readable text body.")
    return [_article(source, title, source.url, content, _published(published) or supplied_date, stamp,
                     "user_provided_newsletter", kind="newsletter")]


_VTT_TIMESTAMP = r"(?:[0-9]{2,}:)?[0-5][0-9]:[0-5][0-9]\.[0-9]{3}"
_VTT_TIMING = re.compile(
    r"^(" + _VTT_TIMESTAMP + r")[ \t]+-->[ \t]+(" + _VTT_TIMESTAMP +
    r")(?:[ \t]+(?:[^\s:]+:[^\s]+)(?:[ \t]+[^\s:]+:[^\s]+)*)?[ \t]*$")
_VTT_INLINE_TIMESTAMP = re.compile(r"<" + _VTT_TIMESTAMP + r">")


def _transcript_text(text: str) -> str:
    """Extract speech from WebVTT, retaining the existing plain-text interface.

The reserved WEBVTT prefix is checked even when its casing or leading whitespace
is invalid, so malformed caption files cannot silently become ordinary prose.
"""
    normalized = text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    if not normalized.lstrip().upper().startswith("WEBVTT"):
        return text
    malformed = "The supplied WebVTT transcript is malformed."
    lines = normalized.split("\n")
    if not re.fullmatch(r"WEBVTT(?:[ \t][^\n]*)?", lines[0]) or "-->" in lines[0]:
        raise IngestionError(malformed)
    separator = next((index for index, line in enumerate(lines[1:], 1) if not line.strip()), None)
    if separator is None or any("-->" in line for line in lines[1:separator]):
        raise IngestionError(malformed)
    body = "\n".join(lines[separator + 1:]).strip("\n")
    speech = []
    previous_start = -1

    def milliseconds(stamp):
        fields = stamp.split(":")
        seconds, fraction = fields[-1].split(".")
        hours = int(fields[0]) if len(fields) == 3 else 0
        return ((hours * 60 + int(fields[-2])) * 60 + int(seconds)) * 1000 + int(fraction)

    for block in re.split(r"\n[ \t]*\n", body):
        if not block.strip():
            continue
        cue = block.split("\n")
        if re.match(r"^NOTE(?:[ \t]|$)", cue[0]):
            continue
        if cue[0] in ("STYLE", "REGION"):
            if previous_start >= 0 or any("-->" in line for line in cue):
                raise IngestionError(malformed)
            continue
        timing_index = 0 if "-->" in cue[0] else 1
        if len(cue) <= timing_index:
            raise IngestionError(malformed)
        match = _VTT_TIMING.fullmatch(cue[timing_index])
        if not match:
            raise IngestionError(malformed)
        try:
            start, end = (milliseconds(value) for value in match.groups())
        except ValueError:
            raise IngestionError(malformed) from None
        if start < previous_start or end <= start:
            raise IngestionError(malformed)
        previous_start = start
        content = "\n".join(cue[timing_index + 1:])
        if "-->" in content:
            raise IngestionError(malformed)
        speech.append(_VTT_INLINE_TIMESTAMP.sub("", content))
    content = "\n".join(speech)
    if not _plain(content, 2400):
        raise IngestionError("The WebVTT transcript has no readable speech.")
    return content


def import_transcript(text: str, source: Source, as_of: dt.datetime, title: str,
                      published_at: str | None = None) -> list[Article]:
    """Import supplied English plain text or WebVTT with its original source URL."""
    stamp, source = _reference(as_of), _source(source)
    if not isinstance(text, str) or not text.strip() or len(text.encode("utf-8")) > MAX_IMPORT_BYTES:
        raise IngestionError("The supplied transcript is empty or exceeds the size limit.")
    text = _transcript_text(text)
    if not _plain(text, 2400):
        raise IngestionError("The transcript has no readable text.")
    return [_article(source, title, source.url, text, _explicit_published(published_at), stamp,
                     "user_provided_transcript", kind="transcript")]


def deduplicate(articles) -> list[Article]:
    """Collapse URL duplicates and exact title/content copies, retaining provenance.

For updated content at one URL, retain the latest fetched version; its stable ID
and changed content hash let the state layer detect an update. Similar headlines
and different content at different URLs are deliberately preserved.
"""
    by_url: dict[str, Article] = {}
    for article in articles:
        key = canonical_url(article.url)
        previous = by_url.get(key)
        if previous is None:
            by_url[key] = article
            continue
        incoming = (article.fetched_at, article.published_at or "", article.content_hash)
        existing = (previous.fetched_at, previous.published_at or "", previous.content_hash)
        winner = article if incoming >= existing else previous
        by_url[key] = replace(winner, provenance=tuple(sorted(set(previous.provenance + article.provenance))))
    copies: dict[tuple[str, str], Article] = {}
    for article in by_url.values():
        title_key = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", article.title).casefold()).strip()
        # Empty excerpts are insufficient evidence that two sources are copies.
        excerpt_key = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", article.excerpt).casefold()).strip()
        key = (title_key, excerpt_key if excerpt_key else article.url)
        previous = copies.get(key)
        if previous is None:
            copies[key] = article
        else:
            winner = min((previous, article), key=lambda item: item.url)
            copies[key] = replace(winner, provenance=tuple(sorted(set(previous.provenance + article.provenance))))
    return sorted(copies.values(), key=lambda article: article.id)


def linked_eff_release_ids(articles) -> set[str]:
    """Find EFF press releases whose directly identified report is also eligible."""
    reports = {article.url: article for article in articles
               if article.evidence_kind == "feed_excerpt" and _eff_path(article.source_url, "/")
               and _eff_path(article.url, "/deeplinks/")}
    duplicates = set()
    for article in articles:
        if (article.evidence_kind != "feed_excerpt" or not _eff_path(article.source_url, "/")
                or not _eff_path(article.url, "/press/releases/")):
            continue
        links = {entry.removeprefix(EFF_REPORT_EVIDENCE) for entry in article.provenance
                 if entry.startswith(EFF_REPORT_EVIDENCE)}
        if len(links) != 1:
            continue
        report = reports.get(next(iter(links)))
        if report and article.published_at and report.published_at:
            published = dt.datetime.fromisoformat(article.published_at)
            report_published = dt.datetime.fromisoformat(report.published_at)
            if abs(published - report_published) <= dt.timedelta(days=2):
                duplicates.add(article.id)
    return duplicates
