"""Evaluate a held-out, manually labelled set. Never invent missing labels."""
import csv
import datetime as dt
import json
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from personal_agent import (
    compute_free_slots,
    life_admin_category,
    mail_analysis,
)


def dates(value):
    return {dt.date.fromisoformat(s.strip()) for s in value.split(";") if s.strip()}


def ratio(a, b):
    return round(a / b, 3) if b else None


def read_csv_rows(path):
    with Path(path).open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def evaluate_email(path):
    rows = read_csv_rows(path)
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
    rows = read_csv_rows(path)
    valid = [r for r in rows if r.get("agent_rating") and r.get("baseline_rating")]
    if not valid:
        return {"days": 0, "message": "No paired daily ratings; results unavailable"}
    return {"days": len({r["date"] for r in valid}),
            "agent_mean": round(sum(float(r["agent_rating"]) for r in valid)/len(valid),2),
            "baseline_mean": round(sum(float(r["baseline_rating"]) for r in valid)/len(valid),2),
            "missed_important": [r["missed_important"] for r in valid if r.get("missed_important")]}


def reminder_pairs(value):
    pairs = set()
    for item in value.split(";"):
        if not item.strip():
            continue
        category, separator, due_date = item.partition("|")
        if not separator:
            raise ValueError("Reminder labels must use category|YYYY-MM-DD pairs separated by semicolons")
        pairs.add((category.strip().lower(), dt.date.fromisoformat(due_date.strip()).isoformat()))
    return pairs


def evaluate_reminder_pairs(rows, prediction_key):
    tp = fp = fn = 0
    for row in rows:
        expected = reminder_pairs(row["expected_reminders"])
        predicted = reminder_pairs(row.get(prediction_key, ""))
        tp += len(expected & predicted)
        fp += len(predicted - expected)
        fn += len(expected - predicted)
    return {
        "true_reminders": tp,
        "false_reminders": fp,
        "missed_reminders": fn,
        "precision": ratio(tp, tp + fp),
        "recall": ratio(tp, tp + fn),
    }


def evaluate_life_admin(path):
    with Path(path).open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or "expected_reminders" not in reader.fieldnames:
            raise ValueError("Life-admin labels need an expected_reminders column")
        rows = list(reader)
    if not rows:
        return {"count": 0, "message": "No labelled life-admin rows; results unavailable"}
    predictions = []
    for row in rows:
        analysis = mail_analysis({"subject": row["subject"], "body": row["body"]})
        category = life_admin_category({"subject": row["subject"], "body": row["body"]})
        predicted = ";".join(
            f"{category}|{value.isoformat()}" for value in analysis["dates"]
        ) if category else ""
        predictions.append({**row, "rule_reminders": predicted})
    result = {"count": len(rows), "rule_only": evaluate_reminder_pairs(predictions, "rule_reminders")}
    if any(row.get("baseline_reminders") for row in rows):
        baseline_rows = [row for row in rows if row.get("baseline_reminders") is not None]
        result["baseline"] = evaluate_reminder_pairs(baseline_rows, "baseline_reminders")
    if any(row.get("agent_reminders") for row in rows):
        agent_rows = [row for row in rows if row.get("agent_reminders") is not None]
        result["rule_plus_agent"] = evaluate_reminder_pairs(agent_rows, "agent_reminders")
    return result


def planner_violations(row, blocks):
    day = dt.date.fromisoformat(row["day"])
    tasks = json.loads(row["tasks_json"])
    events = json.loads(row["events_json"])
    task_by_id = {task["id"]: task for task in tasks}
    settings = {
        "timezone": row.get("timezone") or "Asia/Singapore",
    }
    timezone = ZoneInfo(settings["timezone"])
    with patch("personal_agent.config", return_value=settings):
        free_slots = compute_free_slots(
            day, events, days=7, sleep_start=row["sleep_start"], sleep_end=row["sleep_end"],
            current_time=dt.datetime.combine(day - dt.timedelta(days=1), dt.time.min, timezone))
    cap = int(float(row["max_deep_work_hours"]) * 60)
    buffer_hours = int(row["deadline_buffer_hours"])
    deep_work = {}
    exercise_days = set()
    slot_violations = deadline_violations = 0
    for block in blocks:
        start = dt.datetime.fromisoformat(block["start"])
        end = dt.datetime.fromisoformat(block["end"])
        block_day = block["day"]
        if not any(
            slot["day"] == block_day
            and start >= dt.datetime.fromisoformat(slot["start"])
            and end <= dt.datetime.fromisoformat(slot["end"])
            for slot in free_slots
        ):
            slot_violations += 1
        task = task_by_id.get(block.get("task_id"), {})
        category = task.get("category", block.get("category", ""))
        if category in ("study", "work"):
            deep_work[block_day] = deep_work.get(block_day, 0) + int((end - start).total_seconds() // 60)
        if category == "exercise":
            exercise_days.add(block_day)
        if task.get("deadline"):
            cutoff = dt.datetime.combine(
                dt.date.fromisoformat(task["deadline"]), dt.time.min, end.tzinfo
            ) - dt.timedelta(hours=buffer_hours)
            if end > cutoff:
                deadline_violations += 1
    overloaded_days = sum(minutes > cap for minutes in deep_work.values())
    target = int(row["exercise_sessions_per_week"])
    return {
        "overloaded_days": overloaded_days,
        "slot_violations": slot_violations,
        "deadline_buffer_violations": deadline_violations,
        "skipped_exercise_sessions": max(0, target - len(exercise_days)),
    }


def evaluate_planner(path):
    rows = read_csv_rows(path)
    if not rows:
        return {"cases": 0, "message": "No labelled planner cases; results unavailable"}
    results = {}
    for label, field in (("agent", "agent_blocks_json"), ("baseline", "baseline_blocks_json")):
        selected = [row for row in rows if row.get(field)]
        if not selected:
            continue
        totals = {
            "overloaded_days": 0, "slot_violations": 0,
            "deadline_buffer_violations": 0, "skipped_exercise_sessions": 0,
        }
        for row in selected:
            blocks = json.loads(row[field])
            violations = planner_violations(row, blocks)
            for name in totals:
                totals[name] += violations[name]
        results[label] = {"cases": len(selected), **totals}
    return {"cases": len(rows), **results}


def main():
    root = Path(__file__).resolve().parent
    result = {"email": evaluate_email(root / "evaluation" / "email_labels.csv"),
              "digest": evaluate_digest(root / "evaluation" / "digest_ratings.csv"),
              "life_admin": evaluate_life_admin(root / "evaluation" / "life_admin_labels.csv"),
              "planner": evaluate_planner(root / "evaluation" / "planner_cases.csv")}
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
