"""Pure English Discover presentation with native, progressively enhanced forms."""

from __future__ import annotations

import datetime as dt
import html
import uuid
import urllib.parse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .ingestion import canonical_url


STYLE = """
.discover-root{--discover-ink:#243e36;--discover-muted:#716d60;--discover-green:#315d57;--discover-line:#e2d9c8;--discover-paper:#fffdf7;color:var(--discover-ink);font:14px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;max-width:1240px;margin:0 auto;overflow-wrap:anywhere}
.discover-root *,.discover-root *:before,.discover-root *:after{box-sizing:border-box}
.discover-root a{color:var(--discover-green);text-underline-offset:3px}.discover-root a:hover{text-decoration-thickness:2px}
.discover-root a:focus-visible,.discover-root button:focus-visible,.discover-root summary:focus-visible{outline:3px solid #a77730;outline-offset:4px}
.discover-root .discover-hero{display:flex;align-items:center;justify-content:space-between;gap:24px;padding:27px 29px;border:1px solid #d4ddcf;border-radius:16px;background:linear-gradient(125deg,#edf2e6,#fcf7e9);margin:0 0 18px}
.discover-root .discover-kicker{margin:0 0 9px;color:#617465;font-size:10px;font-weight:800;letter-spacing:.17em;text-transform:uppercase}
.discover-root h2{margin:0 0 9px;font:normal clamp(26px,3.3vw,38px)/1.15 Georgia,serif;letter-spacing:-.035em}
.discover-root .discover-intro{margin:0;max-width:600px;color:#626a59;font-size:13px}
.discover-root .discover-hero-action{flex:none;text-align:right}.discover-root .discover-hero-action small{display:block;max-width:195px;margin-top:8px;color:var(--discover-muted);font-size:10px}
.discover-root form{margin:0}.discover-root .discover-button{display:inline-flex;align-items:center;justify-content:center;gap:8px;min-height:40px;padding:8px 14px;border:1px solid #d4cbb8;border-radius:9px;background:#fffaf0;color:var(--discover-ink);font:650 12px/1.4 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;cursor:pointer;text-align:center}
.discover-root .discover-button:hover{background:#eef1e6}.discover-root .discover-button-primary{background:var(--discover-green);color:#fffdf4;border-color:var(--discover-green)}.discover-root .discover-button-primary:hover{background:#244940}
.discover-root .discover-button[aria-pressed=true]{background:#e3eee1;border-color:#73967c;color:#294d3e}.discover-root .discover-button:disabled{opacity:.6;cursor:wait}
.discover-root .discover-status{display:flex;align-items:flex-start;gap:12px;padding:14px 17px;margin:0 0 18px;border:1px solid #dfd4b8;border-radius:11px;background:#faf3de;color:#685538;font-size:12px}.discover-root .discover-status strong{display:block;color:#554329;margin-bottom:3px}.discover-root .discover-status p{margin:0}.discover-root .discover-status-error{background:#fcf0e9;border-color:#e9c7b5;color:#854c35}.discover-root .discover-status-error strong{color:#733a2a}.discover-root .discover-status-good{background:#edf3e8;border-color:#cdddc9;color:#3e6248}.discover-root .discover-status-good strong{color:#33573d}
.discover-root .discover-grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(235px,.36fr);align-items:start;gap:20px}
.discover-root .discover-list-heading{display:flex;align-items:flex-start;justify-content:space-between;gap:14px;margin:3px 0 14px}.discover-root .discover-list-heading h3{font:normal 22px Georgia,serif;letter-spacing:-.02em;margin:0 0 4px}.discover-root .discover-list-heading p{font-size:11px;color:var(--discover-muted);margin:0}.discover-root .discover-count{white-space:nowrap;padding:4px 9px;border:1px solid var(--discover-line);border-radius:7px;background:#faf5e9;font-size:10px;font-weight:700;color:#75674d}
.discover-root .discover-stories{list-style:none;padding:0;margin:0;display:grid;gap:13px}.discover-root .discover-story{position:relative;padding:20px 22px;border:1px solid var(--discover-line);border-radius:13px;background:#fffefa;box-shadow:0 5px 14px #65553807}
.discover-root .discover-story-top{display:flex;justify-content:space-between;gap:12px;align-items:center;margin-bottom:10px}.discover-root .discover-number{color:#a38760;font:italic 16px Georgia,serif}.discover-root .discover-change{font-size:10px;font-weight:700;padding:3px 8px;background:#f0eee4;border-radius:99px;color:#696957}.discover-root .discover-change-new,.discover-root .discover-change-updated{background:#e7efe2;color:#466c4d}
.discover-root .discover-story h4{font:normal clamp(19px,2.4vw,24px)/1.25 Georgia,serif;letter-spacing:-.02em;margin:0 0 8px}.discover-root .discover-meta{display:flex;flex-wrap:wrap;gap:5px 12px;color:#7a7567;font-size:10px;margin-bottom:13px}.discover-root .discover-meta a{color:#596d5d;text-decoration:none;font-weight:750}.discover-root .discover-meta a:hover{text-decoration:underline}
.discover-root .discover-excerpt{font-size:13px;line-height:1.7;margin:0 0 13px;color:#4e594b}.discover-root .discover-excerpt-label{font-size:9px;color:#8b7d68;letter-spacing:.12em;font-weight:800;text-transform:uppercase;display:block;margin-bottom:4px}
.discover-root .discover-reason{margin:0 0 15px;padding:9px 11px;border-left:2px solid #b8c9b3;background:#f3f5ed;color:#60715d;font-size:11px;line-height:1.6}.discover-root .discover-reason strong{color:#455e43;font-weight:750}
.discover-root .discover-actions{display:flex;align-items:center;flex-wrap:wrap;gap:7px}.discover-root .discover-actions .discover-button{min-height:36px;font-size:11px;padding:7px 11px}.discover-root .discover-direct{font-size:10px;margin-left:auto}.discover-root .discover-feedback-state{font-size:10px;color:#52734e;margin:9px 0 0}
.discover-root .discover-side{display:grid;gap:13px}.discover-root .discover-panel{border:1px solid var(--discover-line);border-radius:12px;background:#fbf7eb;padding:18px}.discover-root .discover-panel h3{font:normal 18px Georgia,serif;margin:0 0 11px;color:#4f604d}.discover-root .discover-panel p{font-size:11px;line-height:1.7;color:#746c5b;margin:0 0 10px}.discover-root .discover-panel p:last-child{margin-bottom:0}
.discover-root .discover-source-list{list-style:none;margin:0;padding:0}.discover-root .discover-source{padding:12px 0;border-bottom:1px solid #e6ddc9}.discover-root .discover-source:first-child{padding-top:0}.discover-root .discover-source:last-child{border:0;padding-bottom:0}.discover-root .discover-source-heading{display:flex;justify-content:space-between;align-items:flex-start;gap:9px}.discover-root .discover-source-heading strong{font-size:11px;font-weight:750}.discover-root .discover-source small{display:block;color:#847a66;font-size:10px;line-height:1.5;margin-top:5px}.discover-root .discover-source p{font-size:10px;margin:5px 0 0}
.discover-root .discover-source-badge{display:inline-block;white-space:nowrap;border:1px solid #c8d8bd;border-radius:5px;background:#eaf1e3;color:#47643f;padding:1px 5px;font-size:9px;font-weight:750}.discover-root .discover-source-badge-error{border-color:#e4c4b3;background:#f7e6dc;color:#864e34}.discover-root .discover-source-badge-empty{border-color:#e1d4b7;background:#f5eeda;color:#7b6745}
.discover-root .discover-exclusions{font-size:11px;color:#706752}.discover-root .discover-exclusions summary{cursor:pointer;font-weight:700;line-height:1.6}.discover-root .discover-exclusions ul{padding-left:17px;margin:10px 0 0}.discover-root .discover-exclusions li{margin:6px 0}.discover-root .discover-fineprint{font-size:10px;color:#8b806d;line-height:1.6;margin:15px 0 0}
.discover-root .discover-empty{padding:34px 26px;border:1px dashed #d8cdb7;border-radius:13px;background:#fdf9ef;text-align:left}.discover-root .discover-empty h4{font:normal 23px Georgia,serif;margin:0 0 10px;color:#536148}.discover-root .discover-empty p{font-size:12px;max-width:540px;color:#796e59;margin:0 0 11px}
.discover-root .discover-undo{display:flex;justify-content:space-between;align-items:center;gap:14px;padding:12px 15px;border:1px solid #cddac2;border-radius:10px;background:#edf3e6;margin:0 0 16px}.discover-root .discover-undo p{font-size:11px;color:#4e6845;margin:0}.discover-root .discover-undo .discover-button{font-size:11px;min-height:34px}
.discover-root .discover-operation-status:not(:empty){padding:10px 12px;background:#edf2e7;border-radius:9px;margin:0 0 12px;font-size:12px;color:#42633f}.discover-root .discover-operation-status:empty{margin:0}.discover-root .discover-import code{font-size:10px;background:#eee7d7;padding:1px 4px;border-radius:3px}
@media(max-width:850px){.discover-root .discover-grid{grid-template-columns:minmax(0,1fr)}.discover-root .discover-side{grid-template-columns:repeat(2,minmax(0,1fr))}.discover-root .discover-panel:last-child{grid-column:1/-1}}
@media(max-width:540px){.discover-root .discover-hero{display:block;padding:22px}.discover-root .discover-hero-action{margin-top:18px;text-align:left}.discover-root .discover-hero-action small{max-width:none}.discover-root .discover-side{grid-template-columns:minmax(0,1fr)}.discover-root .discover-panel:last-child{grid-column:auto}.discover-root .discover-story{padding:17px}.discover-root .discover-direct{flex-basis:100%;margin:3px 0 0}.discover-root .discover-list-heading{align-items:flex-start}.discover-root .discover-undo{align-items:flex-start;flex-direction:column}.discover-root .discover-meta{gap:5px 9px}}
@media(prefers-reduced-motion:reduce){.discover-root *,.discover-root *:before,.discover-root *:after{scroll-behavior:auto!important;animation:none!important;transition:none!important}}
"""

SCRIPT = """<script>
(() => {
  const root = document.currentScript.closest('[data-discover-root]');
  if (!root || root.dataset.enhanced === 'true') return;
  root.dataset.enhanced = 'true';
  const status = root.querySelector('[data-discover-status]');
  root.addEventListener('submit', event => {
    const form = event.target;
    if (!(form instanceof HTMLFormElement) || !form.matches('[data-discover-form]')) return;
    if (form.dataset.busy === 'true') { event.preventDefault(); return; }
    form.dataset.busy = 'true';
    form.setAttribute('aria-busy', 'true');
    const button = form.querySelector('button[type="submit"]');
    if (button) {
      button.dataset.originalLabel = button.textContent;
      button.textContent = form.dataset.loadingLabel || 'Saving...';
      button.disabled = true;
    }
    if (status) status.textContent = form.dataset.loadingMessage || 'Saving your preference...';
  });
  window.addEventListener('pageshow', () => {
    root.querySelectorAll('[data-discover-form]').forEach(form => {
      form.dataset.busy = 'false';
      form.removeAttribute('aria-busy');
      const button = form.querySelector('button[type="submit"]');
      if (button) {
        button.disabled = false;
        if (button.dataset.originalLabel) button.textContent = button.dataset.originalLabel;
      }
    });
    if (status) status.textContent = '';
  });
})();
</script>"""


def _text(value):
    return html.escape(str(value if value is not None else ""), quote=True)


def _url(value):
    try:
        return canonical_url(value)
    except (ValueError, TypeError):
        return None


def _count(value):
    try:
        return max(0, int(value))
    except (ValueError, TypeError, OverflowError):
        return 0


def _date(value):
    try:
        date = dt.date.fromisoformat(value)
        return date.strftime("%d %B %Y")
    except (ValueError, TypeError):
        return "Date unavailable"


def _time(value, timezone):
    try:
        parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            return "Time unavailable"
        try:
            zone = ZoneInfo(timezone)
        except (ZoneInfoNotFoundError, ValueError, TypeError):
            zone = dt.timezone(dt.timedelta(hours=8)) if timezone == "Asia/Singapore" else parsed.tzinfo
        parsed = parsed.astimezone(zone)
        offset = parsed.strftime("%z")
        label = "UTC" if offset == "+0000" else "UTC" + offset[:3] + ":" + offset[3:]
        return parsed.strftime("%d %b, %H:%M ") + label
    except (ValueError, TypeError, AttributeError, OverflowError):
        return "Time unavailable"


def _fields(csrf, story_id=None, snapshot_id=None, action=None):
    values = {"csrf": csrf, "page": "/discover"}
    if story_id is not None:
        values.update(id=story_id, snapshot_id=snapshot_id or "", event_id=uuid.uuid4().hex)
    if action is not None:
        values["action"] = action
    return "".join(f"<input type='hidden' name='{key}' value='{_text(value)}'>" for key, value in values.items())


def _form(csrf, action_url, label, story_id=None, snapshot_id=None, action=None,
          primary=False, pressed=None, accessible_label=None):
    loading = "Refreshing..." if action_url == "/discover/refresh" else "Opening..." if action_url == "/discover/open" else "Saving..."
    message = ("Checking configured sources. Your saved digest will remain available if a source fails."
               if action_url == "/discover/refresh" else "Recording the open and taking you to the source."
               if action_url == "/discover/open" else "Saving your reading preference locally.")
    button_class = "discover-button discover-button-primary" if primary else "discover-button"
    aria = f" aria-pressed='{'true' if pressed else 'false'}'" if pressed is not None else ""
    if accessible_label:
        aria += f" aria-label='{_text(accessible_label)}'"
    return (f"<form method='post' action='{action_url}' data-discover-form data-loading-label='{loading}' data-loading-message='{message}'>"
            + _fields(csrf, story_id, snapshot_id, action)
            + f"<button type='submit' class='{button_class}'{aria}>{_text(label)}</button></form>")


def _comparison(view):
    if not view.get("snapshot_id"):
        return "No saved digest yet."
    previous = view.get("previous_day")
    if not previous:
        return "First digest. There is no previous digest to compare yet."
    snapshot_day = view.get("snapshot_day", view.get("day"))
    try:
        yesterday = (dt.date.fromisoformat(snapshot_day) - dt.timedelta(days=1)).isoformat()
    except (ValueError, TypeError):
        return "Comparison date unavailable."
    if previous == yesterday and snapshot_day == view.get("day"):
        return f"Compared with yesterday's digest ({_date(previous)})."
    return f"Digest dated {_date(snapshot_day)}, compared with the previous available digest on {_date(previous)}."


def _health(view):
    sources = [source for source in view.get("sources", []) if isinstance(source, dict)]
    failed = sum(source.get("status") == "error" for source in sources)
    empty = sum(source.get("status") == "empty" for source in sources)
    return sources, failed, empty


def _status(view, failed, source_count):
    status, has_snapshot = view.get("status", "empty"), bool(view.get("snapshot_id"))
    if status == "stale":
        heading = "Your saved digest is still available"
        body = view.get("message") or "This is a cached digest. Refresh the sources for the latest reading list."
        kind = ""
    elif status == "error" or (failed and failed == source_count):
        heading = "Sources could not be refreshed"
        body = "The last saved digest is preserved." if has_snapshot else "There is no successful digest cached yet. Check source availability and try Refresh sources again."
        kind = " discover-status-error"
    elif failed:
        heading = f"{failed} source{'s' if failed != 1 else ''} could not be refreshed"
        body = "Available sources are shown below. Check each source's status before treating this digest as complete."
        kind = ""
    elif not has_snapshot:
        heading = "Start with your sources"
        body = "Refresh your configured English feeds to build a short reading list. No model or mailbox connection is required."
        kind = ""
    else:
        heading = "Source-grounded, with your feedback"
        body = view.get("message") or "Stories link back to their sources. Reading preferences stay on this device."
        kind = " discover-status-good"
    return f"<div class='discover-status{kind}' role='status'><div><strong>{_text(heading)}</strong><p>{_text(body)}</p></div></div>"


def _attribution(item):
    """Show supplied authors and known publisher terms without loading assets."""
    provenance = item.get("provenance") or []
    bylines = [entry[8:] for entry in provenance
               if isinstance(entry, str) and entry.startswith("Byline: ")]
    parts = ["Feed byline: " + _text("; ".join(bylines)[:1600])] if bylines else []
    article = _url(item.get("url"))
    source = _url(item.get("source_url"))
    hosts = [urllib.parse.urlsplit(url).hostname or "" for url in (article, source) if url]
    if len(hosts) == 2 and all(host == "eff.org" or host.endswith(".eff.org") for host in hosts):
        parts.append("Original text: Electronic Frontier Foundation. "
                     "<a href='https://creativecommons.org/licenses/by/4.0/' target='_blank' rel='noopener noreferrer'>CC BY 4.0</a>. "
                     "Shortened source excerpt; credited third-party exceptions may apply. "
                     "<a href='https://www.eff.org/copyright' target='_blank' rel='noopener noreferrer'>Source terms</a>.")
    elif len(hosts) == 2 and all(host == "nasa.gov" or host.endswith(".nasa.gov") for host in hosts):
        parts.append("Source: NASA. Shortened text excerpt; no endorsement implied. "
                     "<a href='https://www.nasa.gov/nasa-brand-center/images-and-media/' target='_blank' rel='noopener noreferrer'>Usage guidance and third-party exceptions</a>.")
    return "<p class='discover-fineprint'>" + "<br>".join(parts) + "</p>" if parts else ""


def _story(item, index, snapshot_id, csrf, timezone):
    title = str(item.get("title") or "Untitled source item")
    identifier = item.get("id", "")
    link = _url(item.get("url"))
    source_link = _url(item.get("source_url"))
    source_name = item.get("source_name") or "Source unavailable"
    source = (f"<a href='{_text(source_link)}' target='_blank' rel='noopener noreferrer' aria-label='Open {_text(source_name)} source in a new tab'>{_text(source_name)}</a>"
              if source_link else _text(source_name))
    change = item.get("change", "first_run")
    labels = {"first_run": "First digest", "new": "New to this digest", "updated": "Updated source", "unchanged": "Previously included"}
    change = change if change in labels else "first_run"
    summary = item.get("summary") or item.get("excerpt") or "No source excerpt was provided. Read the original before relying on this item."
    reason = item.get("reason") or "Included in the saved digest."
    actions = ""
    if link and snapshot_id and identifier:
        actions += _form(csrf, "/discover/open", "Open story", identifier, snapshot_id, primary=True,
                         accessible_label=f"Open story: {title}")
    if snapshot_id and identifier:
        actions += _form(csrf, "/discover/feedback", "Useful", identifier, snapshot_id, "useful",
                         pressed=item.get("feedback") == "useful", accessible_label=f"Mark useful: {title}")
        actions += _form(csrf, "/discover/feedback", "Skip", identifier, snapshot_id, "skip",
                         accessible_label=f"Skip story: {title}")
        if item.get("feedback") == "useful":
            actions += _form(csrf, "/discover/feedback", "Undo", identifier, snapshot_id, "undo",
                             accessible_label=f"Undo feedback for: {title}")
    if link:
        actions += (f"<a class='discover-direct' href='{_text(link)}' target='_blank' rel='noopener noreferrer'"
                    f" aria-label='Read {_text(title)} directly without recording an open, in a new tab'>Direct source link</a>")
    else:
        actions += "<span class='discover-direct'>Source link unavailable</span>"
    feedback = "<p class='discover-feedback-state'>Marked useful. This preference will inform future digests.</p>" if item.get("feedback") == "useful" else ""
    return (f"<li><article class='discover-story' aria-labelledby='discover-story-{index}'>"
            f"<div class='discover-story-top'><span class='discover-number' aria-hidden='true'>{index:02d}</span>"
            f"<span class='discover-change discover-change-{change}'>{labels[change]}</span></div>"
            f"<h4 id='discover-story-{index}'>{_text(title)}</h4><div class='discover-meta'><span>{source}</span>"
            f"<span>Published {_text(_time(item.get('published_at'), timezone))}</span></div>"
            f"<p class='discover-excerpt'><span class='discover-excerpt-label'>Source excerpt</span>{_text(summary)}</p>"
            f"<p class='discover-reason'><strong>Why it appears</strong><br>{_text(reason)}</p>"
            f"<div class='discover-actions'>{actions}</div>{feedback}{_attribution(item)}</article></li>")


def _sources_panel(sources, timezone):
    labels = {"ok": "Available", "success": "Available", "empty": "No items", "error": "Unavailable"}
    rows = []
    for source in sources:
        status = source.get("status", "unknown")
        badge = "discover-source-badge" + (" discover-source-badge-error" if status == "error" else " discover-source-badge-empty" if status in ("empty", "unknown") else "")
        label = labels.get(status, "Not checked")
        last_success = _time(source.get("last_success_at"), timezone) if source.get("last_success_at") else "No successful check recorded"
        rows.append(f"<li class='discover-source'><div class='discover-source-heading'><strong>{_text(source.get('source_name') or 'Source')}</strong>"
                    f"<span class='{badge}'>{label}</span></div><small>Checked: {_text(_time(source.get('checked_at'), timezone))}</small>"
                    f"<small>Last success: {_text(last_success)}</small><small>{_count(source.get('item_count'))} items in this check</small>"
                    + (f"<p>{_text(source['message'])}</p>" if source.get("message") else "") + "</li>")
    content = "<ul class='discover-source-list'>" + "".join(rows) + "</ul>" if rows else "<p>No sources have been checked yet. Use the configured source list, then refresh.</p>"
    return f"<section class='discover-panel' aria-labelledby='discover-sources-title'><h3 id='discover-sources-title'>Source health</h3>{content}</section>"


def _exclusions(view):
    counts = view.get("exclusion_counts") or {}
    if not isinstance(counts, dict):
        counts = {}
    total = _count(view.get("excluded_count"))
    if not total:
        return ""
    labels = {"missing_invalid_or_future_fetch_time": "Missing, invalid or future collection time",
              "missing_or_invalid_publication_time": "Missing or invalid publication time",
              "future_publication_time": "Publication date is in the future",
              "older_than_14_days": "Older than the 14-day freshness window",
              "conservative_duplicate": "Duplicate source evidence",
              "linked_publisher_report": "Press release duplicates its linked report"}
    rows = "".join(f"<li>{_text(labels.get(key, str(key).replace('_', ' ')))}: {_count(value)}</li>" for key, value in sorted(counts.items()))
    return ("<section class='discover-panel'><details class='discover-exclusions'>"
            f"<summary>{total} candidate{'s' if total != 1 else ''} excluded</summary><ul>{rows}</ul>"
            "<p>Unknown dates are not treated as fresh. Full evidence is retained in the saved snapshot.</p></details></section>")


def render_discover_content(view, csrf):
    """Render a self-contained content fragment; no state, network or model I/O."""
    if view.get("status") == "configuration_error":
        # Configuration errors may contain paths or rejected private values.
        # This state intentionally renders fixed copy and no actionable forms.
        return (f"<div class='discover-root' data-discover-root><style>{STYLE}</style>"
                "<section class='discover-status discover-status-error' role='alert' aria-labelledby='discover-config-title'>"
                "<div><h2 id='discover-config-title'>Check your Discover settings</h2>"
                "<p>Discover configuration is invalid. Check your local profile and restart the app.</p>"
                "<p>Refresh and feedback are paused until the profile is valid.</p></div></section></div>")
    timezone = view.get("timezone", "Asia/Singapore")
    items = [item for item in view.get("items", []) if isinstance(item, dict) and item.get("feedback") != "skip"][:5]
    sources, failed, _ = _health(view)
    snapshot_id = view.get("snapshot_id")
    generated = _time(view.get("generated_at"), timezone) if view.get("generated_at") else "Not generated yet"
    refresh = _form(csrf, "/discover/refresh", "Refresh sources", primary=True)
    hero = ("<div class='discover-hero'><div><p class='discover-kicker'>Your daily reading brief</p>"
            "<h2>A short list, with the source behind it.</h2><p class='discover-intro'>Catch up on a few relevant stories, see what changed, and shape the next digest as you read.</p></div>"
            f"<div class='discover-hero-action'>{refresh}<small>Refresh checks public sources. No paid AI calls.</small></div></div>")
    undo = ""
    if view.get("undo_story_id") and snapshot_id:
        undo = ("<div class='discover-undo'><p>A story is hidden by your Skip preference. You can restore the previous preference.</p>"
                + _form(csrf, "/discover/feedback", "Undo last skip", view["undo_story_id"], snapshot_id, "undo",
                        accessible_label="Undo the most recent skipped story") + "</div>")
    reading_title = "Saved reading" if view.get("status") == "stale" else "Today's reading"
    heading = (f"<div class='discover-list-heading'><div><h3>{reading_title}</h3>"
               f"<p>{_text(_comparison(view))}</p></div><span class='discover-count'>{len(items)} of 5 stories</span></div>")
    if items:
        stories = "<ol class='discover-stories'>" + "".join(_story(item, index, snapshot_id, csrf, timezone) for index, item in enumerate(items, 1)) + "</ol>"
    else:
        if view.get("undo_story_id"):
            title, body = "Your reading list is clear", "Skipped stories are hidden. Undo the last skip or refresh the digest to consider other eligible stories."
        elif snapshot_id:
            title, body = "No eligible stories in this digest", "Check the source status and excluded-candidate details. Fewer than five stories is an honest result; the list is never padded with invented items."
        else:
            title, body = "Your first digest starts here", "Refresh your configured English sources. Published stories with traceable links will appear in this space."
        stories = f"<div class='discover-empty'><h4>{title}</h4><p>{body}</p></div>"
    details = ("<section class='discover-panel'><h3>About this digest</h3>"
               f"<p><strong>Saved</strong><br>{_text(generated)}</p><p><strong>Digest date</strong><br>{_text(_date(view.get('snapshot_day', view.get('day'))))}</p>"
               "<p>Open story records a reading signal. Useful and Skip are separate preferences. Direct source links do not record an open.</p>"
               "<p>Feedback informs future digests. Previously saved evaluation snapshots remain unchanged.</p></section>")
    imports = ("<section class='discover-panel discover-import'><h3>More reading sources</h3>"
               "<p>English newsletters and video transcripts can be imported locally with <code>import-newsletter</code> and <code>import-transcript</code>.</p>"
               "<p>Use the documented CLI workflow with the original source URL and its publication date. This page does not connect to your mailbox or scrape video transcripts.</p></section>")
    replay_notice = ("<div class='discover-status'><div><strong>Replay evidence</strong>"
                     "<p>This digest is marked for development use, including replay, backdated input, or automated test interactions. It is not evidence of a prospective daily user evaluation.</p></div></div>"
                     if view.get("replay") else "")
    return (f"<div class='discover-root' data-discover-root><style>{STYLE}</style>{hero}"
            "<p class='discover-operation-status' role='status' aria-live='polite' data-discover-status></p>"
            + _status(view, failed, len(sources)) + replay_notice + undo
            + f"<div class='discover-grid'><section aria-label='Recommended reading'>{heading}{stories}"
            "<p class='discover-fineprint'>Summaries are source excerpts. Check the original before relying on a claim.</p></section>"
            + "<aside class='discover-side' aria-label='Digest details'>" + _sources_panel(sources, timezone)
            + details + _exclusions(view) + imports + "</aside></div>" + SCRIPT + "</div>")


def standalone_document(view, csrf, notice=""):
    """Complete local preview; intentionally independent of teammates' pages."""
    message = f"<p class='discover-preview-notice' role='status' aria-live='polite'>{_text(notice)}</p>" if notice else ""
    preview_style = """
    .discover-preview{margin:0;padding:28px;background:radial-gradient(circle at 50% 0,#f6efdf,#e2d4b9);color:#294037;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
    .discover-preview .discover-preview-page{max-width:1280px;margin:auto;padding:28px 36px 34px;border:1px solid #d4c6ae;border-radius:16px;background:#fffdf7;box-shadow:0 22px 60px #58452c25}
    .discover-preview .discover-preview-header{display:flex;justify-content:space-between;align-items:center;gap:20px;border-bottom:1px solid #e6dcc9;padding-bottom:18px;margin-bottom:25px}
    .discover-preview .discover-preview-brand{font:700 22px Georgia,serif;color:#315d57}.discover-preview .discover-preview-brand span{color:#a78249}
    .discover-preview .discover-preview-label{font-size:10px;font-weight:750;letter-spacing:.15em;color:#8d7958;text-transform:uppercase}
    .discover-preview h1{font:normal 40px Georgia,serif;letter-spacing:-.04em;margin:0 0 19px;color:#2c463a}
    .discover-preview .discover-preview-notice{padding:12px;background:#eaf2e3;border:1px solid #cadbbb;border-radius:9px;font-size:12px;color:#43633b}
    .discover-preview .discover-preview-footer{font-size:10px;color:#8b7d65;margin-top:25px;padding-top:15px;border-top:1px solid #e6dcc9}
    @media(max-width:600px){.discover-preview{padding:0}.discover-preview .discover-preview-page{padding:22px 16px;border:0;border-radius:0}.discover-preview h1{font-size:34px}.discover-preview .discover-preview-header{gap:12px}.discover-preview .discover-preview-label{font-size:9px;text-align:right}}
    """
    return ("<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'>"
            "<meta name='theme-color' content='#315d57'><title>Discover · Daybook</title>"
            f"<style>{preview_style}</style></head><body class='discover-preview'><main class='discover-preview-page'>"
            "<header class='discover-preview-header'><div class='discover-preview-brand'>day<span>book</span></div>"
            "<span class='discover-preview-label'>Discover · Local preview</span></header><h1>Discover</h1>"
            + message + render_discover_content(view, csrf)
            + "<footer class='discover-preview-footer'>Daybook Discover · Reading preferences stay local · Source links open only when selected</footer>"
            "</main></body></html>")
