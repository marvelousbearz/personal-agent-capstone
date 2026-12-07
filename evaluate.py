"""Evaluate a held-out, manually labelled set. Never invent missing labels."""
import csv
import datetime as dt
import json
import sys
from pathlib import Path

from personal_agent import iso, mail_analysis


def dates(value):
    return {dt.date.fromisoformat(s.strip()) for s in value.split(";") if s.strip()}


def ratio(a, b):
    return round(a / b, 3) if b else None


def evaluate_email(path):
    rows = list(csv.DictReader(Path(path).open(newline="", encoding="utf-8")))
    if not rows:
        return {"count": 0, "message": "No labelled email rows; results unavailable"}
    if any(not r.get("expected_triage") for r in rows):
        raise ValueError("Every row needs expected_triage")
    correct = baseline_correct = tp = fp = fn = 0
    failures = []
    for row in rows:
        prediction = mail_analysis({"subject": row["subject"], "body": row["body"]})
        expected = dates(row.get("expected_deadlines", ""))
        found = set(prediction["dates"])
        correct += prediction["category"] == row["expected_triage"]
        baseline_correct += row.get("baseline_triage") == row["expected_triage"]
        tp += len(found & expected); fp += len(found - expected); fn += len(expected - found)
        if prediction["category"] != row["expected_triage"] or found != expected:
            failures.append({"id": row["id"], "expected_triage": row["expected_triage"], "actual_triage": prediction["category"], "missed_dates": sorted(map(str, expected-found)), "invented_dates": sorted(map(str, found-expected))})
    return {"count": len(rows), "triage_accuracy": ratio(correct,len(rows)),
            "baseline_triage_accuracy": ratio(baseline_correct,len(rows)) if all(r.get("baseline_triage") for r in rows) else None,
            "deadline_precision": ratio(tp,tp+fp), "deadline_recall": ratio(tp,tp+fn),
            "missed_deadlines": fn, "invented_deadlines": fp, "failures": failures}


def evaluate_digest(path):
    rows = list(csv.DictReader(Path(path).open(newline="", encoding="utf-8")))
    valid = [r for r in rows if r.get("agent_rating") and r.get("baseline_rating")]
    if not valid:
        return {"days": 0, "message": "No paired daily ratings; results unavailable"}
    return {"days": len({r["date"] for r in valid}),
            "agent_mean": round(sum(float(r["agent_rating"]) for r in valid)/len(valid),2),
            "baseline_mean": round(sum(float(r["baseline_rating"]) for r in valid)/len(valid),2),
            "missed_important": [r["missed_important"] for r in valid if r.get("missed_important")]}


def evaluate_plan(path):
    brief = json.loads(Path(path).read_text())
    events = brief.get("events", [])
    plan = brief.get("plan", [])
    overlaps = []
    for block in plan:
        start, end = iso(block["start"]), iso(block["end"])
        for event in events:
            try:
                a, b = iso(event["start"]), iso(event["end"])
                if start < b and end > a: overlaps.append({"block": block, "event": event["title"]})
            except (KeyError, ValueError, TypeError): pass
    study_hours = sum((dt.datetime.fromisoformat(b["end"])-dt.datetime.fromisoformat(b["start"])).total_seconds()/3600 for b in plan if b["kind"].startswith("Study"))
    return {"calendar_overlaps": overlaps, "study_hours": study_hours,
            "exercise_blocks": sum(b["kind"] == "Exercise" for b in plan),
            "note": "Deadline timing and exercise compliance require human labels; this is only a structural check"}


def main():
    root = Path(__file__).resolve().parent
    result = {"email": evaluate_email(root / "evaluation" / "email_labels.csv"),
              "digest": evaluate_digest(root / "evaluation" / "digest_ratings.csv")}
    if len(sys.argv) > 1:
        result["plan"] = evaluate_plan(sys.argv[1])
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
