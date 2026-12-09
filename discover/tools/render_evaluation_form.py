"""Render a private, offline A/B/C worksheet from a pristine schema-v2 packet.

This tool never calls a model, collects a rating, or declares study compliance.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import html
import json
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from discover.evaluation import make_packet
from discover.ingestion import canonical_url
from discover.ui import _attribution

MAX_PACKET_BYTES = 8 * 1024 * 1024
OBSERVATION_FIELDS = frozenset({"observed_at", "human_confirmed", "ratings", "misses_reviewed",
                               "important_misses", "category_ratings", "notes", "synthetic"})
NOVELTY = ("None was new", "Little was new", "Some was new", "Most was new", "Almost all was new")


def _json(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON object keys are not supported.")
        result[key] = value
    return result


def _reject_constant(_value):
    raise ValueError("JSON numbers must be finite.")


def _parse(text):
    return json.loads(text, object_pairs_hook=_unique_object, parse_constant=_reject_constant)


def validate_packet(packet):
    """Reconstruct an unscored packet; reject edits, replay, ratings, and unknown fields."""
    try:
        if not isinstance(packet, dict) or packet.get("schema_version") != 2:
            raise ValueError
        _parse(packet["model_metadata"]["raw_output"])
        expected = make_packet(packet["frozen_snapshot"], packet["outputs"]["plain_model"],
                               packet["model_metadata"], packet["participant_id"], packet["created_at"])
        if _json(packet) != _json(expected):
            raise ValueError
        # Service summaries/reasons must also be displayable without coercing structured data.
        for items in packet["outputs"].values():
            for item in items:
                for key in ("summary", "reason"):
                    if not isinstance(item.get(key), str) or not item[key].strip():
                        raise ValueError
        return packet
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
        raise ValueError("Expected an unchanged, unscored schema-v2 evaluation packet with valid frozen evidence.") from None


def read_packet(path):
    """Bound reads before parsing; no state, profile, or credential files are opened."""
    with Path(path).open("rb") as stream:
        raw = stream.read(MAX_PACKET_BYTES + 1)
    if len(raw) > MAX_PACKET_BYTES:
        raise ValueError("The evaluation packet exceeds the 8 MiB input limit.")
    try:
        packet = _parse(raw.decode("utf-8"))
    except (ValueError, UnicodeError, RecursionError):
        raise ValueError("The evaluation packet must be finite UTF-8 JSON without duplicate keys.") from None
    return validate_packet(packet)


def _escape(value):
    return html.escape(str(value), quote=True)


def _select(name, label, anchors=None):
    options = '<option value="">Choose a rating</option>'
    for score in range(1, 6):
        text = f"{score} - {anchors[score - 1]}" if anchors else str(score)
        options += f'<option value="{score}">{_escape(text)}</option>'
    return f'<label>{_escape(label)}<select name="{name}" required>{options}</select></label>'


def _source_credit(item):
    # Apply the same credit to all conditions without calling a model summary an excerpt.
    return (_attribution(item)
            .replace("Shortened source excerpt;", "Displayed text may be shortened or transformed;")
            .replace("Shortened text excerpt;", "Displayed text may be shortened or transformed;"))


STYLE = """
:root{font-family:system-ui,sans-serif;color:#182a36;background:#f3f5f6;color-scheme:light}
*{box-sizing:border-box}body{margin:0}main{max-width:980px;margin:auto;padding:24px}
h1{font-size:2rem;margin:.3em 0}h2{font-size:1.45rem}h3{font-size:1.12rem;margin:.2em 0}
p,li{line-height:1.55;overflow-wrap:anywhere}a{color:#14578a;overflow-wrap:anywhere}small,.meta{color:#485a67}.discover-fineprint{font-size:.9rem;color:#485a67}
header,section{background:white;border:1px solid #cfdae1;border-radius:10px;padding:22px;margin:0 0 22px}
.notice{padding:14px;border-left:5px solid #24675e;background:#e8f3ef}.demo{border-color:#945d00;background:#fff1d4}
.story{padding:18px 0;border-top:1px solid #dce3e8}.story p{margin:.5em 0;white-space:pre-wrap;overflow-wrap:anywhere}
.story-list{padding-left:25px}.story-list li{padding-left:5px}.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}
label{display:block;font-weight:600;margin:13px 0}input,select,textarea,button{font:inherit}
input:not([type=checkbox]),select,textarea{display:block;width:100%;margin-top:6px;padding:10px;border:1px solid #728894;border-radius:5px;background:white;color:#182a36}
textarea{min-height:100px;resize:vertical}input[type=checkbox]{width:19px;height:19px;vertical-align:middle;margin-right:8px}
button{border:1px solid #24675e;border-radius:6px;background:#24675e;color:white;padding:11px 16px;cursor:pointer;margin:8px 8px 8px 0}
button.secondary{background:white;color:#245d56}button:focus-visible,a:focus-visible,input:focus-visible,select:focus-visible,textarea:focus-visible{outline:3px solid #d27a00;outline-offset:3px}
fieldset{min-inline-size:0;border:1px solid #bacbd5;border-radius:7px;padding:14px;margin:14px 0}legend{font-weight:700}
#status{white-space:pre-wrap;font-weight:600}#status.error{color:#9c2424}.muted{font-size:.93rem;color:#485a67}
@media(max-width:620px){main{padding:12px}header,section{padding:16px}.grid{grid-template-columns:minmax(0,1fr)}h1{font-size:1.65rem}}
@media print{body{background:white}main{max-width:none;padding:0}button{display:none}section,header{break-inside:avoid}}
"""

SCRIPT = r"""
"use strict";
const context = JSON.parse(document.getElementById("packet-data").textContent);
const packet = context.packet;
const form = document.getElementById("evaluation-form");
const status = document.getElementById("status");
let rowId = 0;
function field(name) { return form.elements.namedItem(name); }
function text(name) { return field(name).value.trim(); }
function requireText(name, message) {
  const result = text(name);
  if (!result) { field(name).focus(); throw new Error(message); }
  return result;
}
function score(control) {
  if (!/^[1-5]$/.test(control.value)) { control.focus(); throw new Error("Choose each applicable rating from 1 to 5."); }
  return Number(control.value);
}
function localDay(date) {
  const parts = new Intl.DateTimeFormat("en-US", {timeZone: packet.timezone, year:"numeric", month:"2-digit", day:"2-digit"}).formatToParts(date);
  return ["year", "month", "day"].map(type => parts.find(part => part.type === type).value).join("-");
}
function completedAt() {
  const value = requireText("observed_at", "Enter the actual completion timestamp, including its timezone offset.");
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})$/.test(value)) {
    throw new Error("Use an ISO timestamp such as YYYY-MM-DDTHH:MM:SS+08:00, with the actual time.");
  }
  if (Number(value.slice(11,13)) > 23 || Number(value.slice(14,16)) > 59 || Number(value.slice(17,19)) > 59) {
    throw new Error("Use hours 00-23 and minutes/seconds 00-59 for the actual completion time.");
  }
  const observed = new Date(value);
  if (!Number.isFinite(observed.getTime())) throw new Error("The completion timestamp is invalid.");
  // Reject JavaScript's silent normalization of impossible dates such as February 30.
  const datePart = value.slice(0,10);
  if (new Date(datePart + "T00:00:00Z").toISOString().slice(0,10) !== datePart) throw new Error("The completion date is invalid.");
  if (observed < new Date(packet.created_at)) throw new Error("Completion cannot precede packet creation.");
  if (localDay(observed) !== packet.date) throw new Error("Completion must be on the packet's local date. Do not backdate a session.");
  if (!context.demo && localDay(new Date()) !== packet.date) throw new Error("This packet is not for today in its timezone. Create a fresh packet; do not backdate.");
  if (observed > new Date()) throw new Error("Completion cannot be in the future.");
  return value;
}
function publicLink(value) {
  let url;
  try { url = new URL(value); } catch (_) { throw new Error("Each missed story needs an absolute public HTTP or HTTPS URL."); }
  if (!/^https?:$/.test(url.protocol) || url.username || url.password || /[\s\\]/.test(value)) {
    throw new Error("Missed-story links must use HTTP or HTTPS without credentials or whitespace.");
  }
  // The Python validator performs the final public-address and query-policy checks.
  return value;
}
function addRow(kind) {
  const node = document.getElementById(kind + "-template").content.firstElementChild.cloneNode(true);
  const suffix = ++rowId;
  node.querySelectorAll("[name]").forEach(control => { control.name += "-" + suffix; });
  node.querySelector("button").addEventListener("click", () => node.remove());
  document.getElementById(kind + "-rows").appendChild(node);
  node.querySelector("input,select").focus();
}
document.getElementById("add-miss").addEventListener("click", () => addRow("miss"));
document.getElementById("add-category").addEventListener("click", () => addRow("category"));
document.getElementById("use-current-time").addEventListener("click", () => { field("observed_at").value = new Date().toISOString(); });
form.addEventListener("submit", event => {
  event.preventDefault();
  status.className = "";
  try {
    if (!form.reportValidity()) return;
    if (text("participant_confirm") !== packet.participant_id) throw new Error("The confirmed participant pseudonym must exactly match this packet.");
    const ratings = {};
    for (const label of ["A", "B", "C"]) {
      ratings[packet.blind_labels[label]] = {
        usefulness: score(field(label + "-usefulness")), novelty: score(field(label + "-novelty")),
        reason: requireText(label + "-reason", "Explain both ratings for digest " + label + " in your own words.")
      };
    }
    const importantMisses = [];
    const missNotes = [];
    document.querySelectorAll("#miss-rows fieldset").forEach(row => {
      const value = key => row.querySelector('[data-field="' + key + '"]').value.trim();
      const url = publicLink(value("url"));
      const stage = value("stage"), reason = value("reason");
      if (!["ingestion", "selection"].includes(stage) || !reason) throw new Error("Complete each missed story's stage and reason, or remove the empty row.");
      if (!/^[ABC](?:\s*,\s*[ABC])*$/.test(value("labels"))) throw new Error("Name affected digests as A, B, C, or a comma-separated combination.");
      importantMisses.push({url, stage, reason});
      missNotes.push("Miss " + (importantMisses.length) + " affected digests: " + value("labels"));
    });
    const categoryRatings = [], categoryKeys = new Set();
    document.querySelectorAll("#category-rows fieldset").forEach(row => {
      const value = key => row.querySelector('[data-field="' + key + '"]').value.trim();
      const label = value("label"), category = value("category");
      if (!packet.blind_labels[label] || !category) throw new Error("Complete each category and digest label, or remove the empty row.");
      const system = packet.blind_labels[label], identity = category.toLocaleLowerCase("en-US") + "\n" + system;
      if (categoryKeys.has(identity)) throw new Error("Rate each category and digest only once.");
      categoryKeys.add(identity);
      categoryRatings.push({system, category, usefulness:score(row.querySelector('[data-field="usefulness"]'))});
    });
    const categoryNotes = text("category_notes");
    if (!categoryRatings.length && !categoryNotes) throw new Error("Add applicable category ratings or explain why category evidence is missing.");
    const missReview = requireText("miss_review", "Describe how you checked for important missed stories, even if none were identified.");
    if (!field("misses_reviewed").checked || !field("human_confirmed").checked) throw new Error("Complete both explicit confirmations after the session.");
    const observation = {
      observed_at: completedAt(), human_confirmed: context.demo ? false : field("human_confirmed").checked,
      synthetic: context.demo ? true : packet.synthetic,
      ratings, misses_reviewed:field("misses_reviewed").checked,
      important_misses:importantMisses, category_ratings:categoryRatings,
      notes:[context.demo ? "SYNTHETIC PRACTICE ONLY. Not human-study evidence." : "Participant-entered offline worksheet; validation is still required.",
             "Missed-story assessment: " + missReview, ...missNotes,
             "Category coverage/limitations: " + (categoryNotes || "Applicable category ratings recorded."),
             "Session notes: " + (text("notes") || "None supplied.")].join("\n")
    };
    // Keep Python JSON number representations and every frozen nested value intact.
    const output = context.frozen_json.slice(0,-1) + ",\n" + JSON.stringify(observation,null,2).slice(1) + "\n";
    const blob = new Blob([output], {type:"application/json"});
    const address = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = address;
    link.download = (context.demo ? "DEMO-" : "") + "observation-" + packet.date + ".json";
    document.body.appendChild(link); link.click(); link.remove();
    setTimeout(() => URL.revokeObjectURL(address), 1000);
    status.textContent = context.demo
      ? "Practice download requested. Its synthetic flag is true and human confirmation is false. Keep it outside the study."
      : "Download requested. Preserve the original packet and run the existing evaluator on your selected observation. This form does not establish study compliance.";
  } catch (error) {
    status.className = "error";
    status.textContent = error.message || "The record could not be exported. Check the required fields.";
    status.focus();
  }
});
"""


def render_evaluation_form(packet, *, demo=False):
    """Return self-contained HTML. Source inspection can reveal the hidden mapping."""
    validate_packet(packet)
    if not isinstance(demo, bool):
        raise ValueError("Demo mode must be explicitly true or false.")
    frozen = {key: value for key, value in packet.items() if key not in OBSERVATION_FIELDS}
    context = {"packet": packet, "demo": demo, "frozen_json": _json(frozen)}
    payload = _json(context).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    script_hash = base64.b64encode(hashlib.sha256(SCRIPT.encode()).digest()).decode()
    csp = ("default-src 'none'; connect-src 'none'; img-src 'none'; font-src 'none'; object-src 'none'; "
           "frame-src 'none'; base-uri 'none'; form-action 'none'; style-src 'unsafe-inline'; "
           f"script-src 'sha256-{script_hash}'")
    usefulness = [packet["rating_scale"].get(str(i), packet["rating_scale"].get(i)) for i in range(1, 6)]
    digests = []
    for label, system in zip("ABC", packet["presentation_order"]):
        stories = []
        for item in packet["outputs"][system]:
            # Render only the blinded worksheet fields, never scores or treatment labels.
            stories.append(f'''<li class="story"><h3><a href="{_escape(canonical_url(item['url']))}" target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer">{_escape(item['title'])}</a></h3>
<p class="meta">{_escape(item['source_name'])} | Published {_escape(item['published_at'])}</p>
<p>{_escape(item['summary'])}</p><p><strong>Selection reason:</strong> {_escape(item['reason'])}</p>{_source_credit(item)}</li>''')
        digests.append(f'''<section aria-labelledby="digest-{label}"><h2 id="digest-{label}">Digest {label}</h2>
<ol class="story-list">{''.join(stories)}</ol><div class="grid">{_select(label+'-usefulness', 'Usefulness', usefulness)}{_select(label+'-novelty', 'Novelty', NOVELTY)}</div>
<label>Your explanation of both ratings<textarea name="{label}-reason" required maxlength="8000"></textarea></label></section>''')
    practice = ('<p class="notice demo"><strong>SYNTHETIC PRACTICE ONLY.</strong> This worksheet is a technical demonstration. '
                'Downloads are marked synthetic and cannot count as human observations.</p>') if demo else ''
    confirmation = ("I understand this is synthetic practice, not an actual participant observation." if demo else
                    "I am the named participant and personally reviewed all three digests and supplied these answers during this actual session.")
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="{_escape(csp)}"><meta name="referrer" content="no-referrer">
<title>Daily A/B/C evaluation worksheet</title><style>{STYLE}</style></head><body><main>
<header><p class="meta">Private offline worksheet</p><h1>Daily news comparison</h1>{practice}
<p><strong>Participant:</strong> {_escape(packet['participant_id'])}<br><strong>Packet date:</strong> {_escape(packet['date'])} ({_escape(packet['timezone'])})</p>
<p>Read A, B and C in that order. Rate usefulness for your actual interests and how much information was new to you. Explain both ratings in your own words.</p>
<p class="notice">No answers are saved automatically. Keep this page open until you download your record. The form makes no external requests; opening a source link is optional and visits that website.</p>
<p class="muted">Agree on English category names before scoring. The novelty anchors below are this study's operational scale. Do not inspect page source or developer tools while rating: the hidden packet contains the system mapping. Record any unblinding in session notes.</p></header>
<noscript><p class="notice">JavaScript is required for validation and the local JSON download. No scripts are loaded from the internet.</p></noscript>
<form id="evaluation-form">{''.join(digests)}
<section><h2>Important missed stories</h2><p>Consider relevant events omitted from the digests, including stories you know outside this pool. A facilitator can classify a miss as ingestion (not in the frozen pool) or selection (eligible but not selected). Never change the frozen outputs.</p>
<div id="miss-rows"></div><button type="button" id="add-miss" class="secondary">Add a missed story</button>
<label>What did you check? If none were missed, say so and explain your review.<textarea name="miss_review" required maxlength="8000"></textarea></label>
<label><input type="checkbox" name="misses_reviewed" required>I actively assessed important omitted stories.</label></section>
<section><h2>Category usefulness</h2><p>Use the agreed English categories. Rate each applicable category once per digest. Leave inapplicable categories unrated; never enter zero. Missing categories remain a report limitation.</p>
<div id="category-rows"></div><button type="button" id="add-category" class="secondary">Add a category rating</button>
<label>Category coverage or limitations (required if no categories were rated)<textarea name="category_notes" maxlength="8000"></textarea></label></section>
<section><h2>Finish this session</h2><label>Retype the participant pseudonym shown above<input name="participant_confirm" autocomplete="off" required maxlength="200"></label>
<label>Actual completion time, including timezone offset<input name="observed_at" autocomplete="off" required placeholder="YYYY-MM-DDTHH:MM:SS+08:00" maxlength="40"></label>
<button type="button" id="use-current-time" class="secondary">Use current time (UTC)</button>
<p class="muted">Complete on the packet's actual local date. Never backdate a session. Set this time after reviewing the digests and recording your answers.</p>
<label>Session notes: unblinding, interruptions, source failures or other limitations<textarea name="notes" maxlength="12000"></textarea></label>
<label><input type="checkbox" name="human_confirmed" required>{confirmation}</label>
<button type="submit">Download observation JSON</button><p id="status" role="status" aria-live="polite" tabindex="-1"></p>
<p class="muted">Keep the original unscored packet. Store only the selected completed record for this participant/date in the private observations directory, then run the existing evaluator. A successful download is not evidence of five days of use or authenticated human participation.</p></section></form>
<template id="miss-template"><fieldset><legend>Missed story</legend>
<label>Original story URL<input name="miss-url" data-field="url" type="url" required maxlength="4096"></label>
<label>Missing from digest label(s)<input name="miss-labels" data-field="labels" required placeholder="A, B, C (comma-separated)" maxlength="100"></label>
<label>Stage<select name="miss-stage" data-field="stage" required><option value="">Choose a stage</option><option value="ingestion">Ingestion: absent from the frozen pool</option><option value="selection">Selection: eligible but omitted</option></select></label>
<label>Why it mattered<textarea name="miss-reason" data-field="reason" required maxlength="8000"></textarea></label><button type="button" class="secondary">Remove this missed story</button></fieldset></template>
<template id="category-template"><fieldset><legend>Category rating</legend>
<label>Agreed English category<input name="category-name" data-field="category" required maxlength="120"></label>
<label>Digest label<select name="category-label" data-field="label" required><option value="">Choose a digest</option><option>A</option><option>B</option><option>C</option></select></label>
{_select('category-usefulness', 'Usefulness', usefulness).replace('name="category-usefulness"', 'name="category-usefulness" data-field="usefulness"')}
<button type="button" class="secondary">Remove this category rating</button></fieldset></template>
<script id="packet-data" type="application/json">{payload}</script><script>{SCRIPT}</script>
</main></body></html>'''


def write_form(packet_path, output_path, *, demo=False):
    output = Path(output_path)
    if output.suffix.lower() not in (".html", ".htm"):
        raise ValueError("Use an .html or .htm output filename.")
    document = render_evaluation_form(read_packet(packet_path), demo=demo)
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(document)
    return output


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packet", type=Path, help="Unchanged unscored schema-v2 JSON packet")
    parser.add_argument("--output", required=True, type=Path, help="New private local HTML file; never overwritten")
    parser.add_argument("--demo", action="store_true", help="Mark practice exports synthetic and unconfirmed")
    args = parser.parse_args(argv)
    try:
        write_form(args.packet, args.output, demo=args.demo)
    except (OSError, ValueError):
        parser.exit(2, "Could not create the worksheet. Check the packet, output extension, existing file, and directory permissions. No existing output was overwritten.\n")
    print("Private offline worksheet created. Ratings remain blank; validate the participant's downloaded record separately.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
