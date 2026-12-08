"""Discover CLI. This entry point never loads the team's API or mailbox keys."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path

from .contracts import DEFAULT_INTERESTS, RefreshBatch, Source, SourceStatus


def default_data_dir():
    return Path(__file__).resolve().parents[1] / "data"


def read_sources(path=None):
    if path:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    else:
        payload = json.loads(Path(__file__).with_name("sources.example.json").read_text(encoding="utf-8"))
    if not isinstance(payload, list) or len(payload) > 20:
        raise ValueError("Source configuration must be a list of at most 20 sources.")
    sources = [Source(**row) for row in payload]
    if len({s.id for s in sources}) != len(sources):
        raise ValueError("Source IDs must be unique.")
    return sources


def stamp(value=None):
    result = dt.datetime.fromisoformat(value.replace("Z", "+00:00")) if value else dt.datetime.now(dt.timezone.utc)
    if result.tzinfo is None:
        raise ValueError("Reference time must include a timezone offset.")
    return result


def emit(value, output=None):
    rendered = json.dumps(value, indent=2, ensure_ascii=True, allow_nan=False)
    if output:
        destination = Path(output)
        if destination.exists():
            raise ValueError("Output already exists; choose a new filename to preserve evidence.")
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("x", encoding="utf-8") as stream:
            stream.write(rendered + "\n")
    else:
        print(rendered)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Isolated English Discover component; no paid API calls.")
    parser.add_argument("--data-dir", type=Path, default=default_data_dir())
    parser.add_argument("--timezone", default="Asia/Singapore")
    parser.add_argument("--interests", default=",".join(DEFAULT_INTERESTS),
                        help="Comma-separated interests, for example: AI,technology,research")
    parser.add_argument("--as-of", help="Aware ISO timestamp for deterministic offline replay; not evidence of past real use.")
    commands = parser.add_subparsers(dest="command", required=True)
    refresh = commands.add_parser("refresh", help="Explicitly read configured public feeds.")
    refresh.add_argument("--sources", type=Path)
    commands.add_parser("view", help="Read cached results without creating storage.")
    commands.add_parser("generate", help="Generate a new immutable digest from stored source evidence.")
    snapshot = commands.add_parser("snapshot", help="Export an immutable snapshot for evaluation.")
    snapshot.add_argument("--id")
    snapshot.add_argument("--output", type=Path)
    snapshot.add_argument("--code-commit", required=True)
    serve = commands.add_parser("serve", help="Run a separate loopback Discover preview, not the integrated team app.")
    serve.add_argument("--port", type=int, default=8766)
    serve.add_argument("--sources", type=Path)
    daily = commands.add_parser("daily", help="Run the independent daily process; keep this terminal running.")
    daily.add_argument("--sources", type=Path)
    daily.add_argument("--time", default="07:30")
    daily.add_argument("--once", action="store_true")
    for name in ("import-feed", "import-newsletter", "import-transcript"):
        command = commands.add_parser(name)
        command.add_argument("path", type=Path)
        command.add_argument("--url", required=True, help="Original public source/permalink; HTTP(S) only.")
        command.add_argument("--name", required=True)
        command.add_argument("--source-id", required=True)
        if name != "import-feed":
            command.add_argument("--published-at", help="Explicit source publication timestamp; never inferred from import time.")
        if name == "import-transcript":
            command.add_argument("--title", required=True)
    evaluate = commands.add_parser("evaluate", help="Validate actual observation JSON files; empty input produces no scores.")
    evaluate.add_argument("directory", type=Path)
    prompt = commands.add_parser("comparison-prompt")
    prompt.add_argument("--id")
    packet = commands.add_parser("evaluation-packet", help="Prepare unscored comparisons; a real person must supply ratings.")
    packet.add_argument("snapshot", type=Path)
    packet.add_argument("model_output", type=Path, help="JSON containing items, model, prompt, raw_output, generated_at.")
    packet.add_argument("--participant", required=True)
    packet.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        from .service import DiscoverService
        interests = tuple(value.strip() for value in args.interests.split(","))
        if not 1 <= len(interests) <= 12 or any(not value or len(value) > 100 for value in interests):
            raise ValueError("Provide one to twelve nonempty interests, each at most 100 characters.")
        service = DiscoverService(args.data_dir, timezone=args.timezone, interests=interests)
        reference = stamp(args.as_of)
        if args.command == "view":
            emit(service.get_discover_view(reference))
        elif args.command == "refresh":
            result = service.refresh_sources(read_sources(args.sources), reference, replay=bool(args.as_of))
            digest = service.generate_digest(reference, trigger="manual", replay=bool(args.as_of))
            emit({"refresh": result, "digest": digest})
        elif args.command == "generate":
            emit(service.generate_digest(reference, trigger="manual", replay=bool(args.as_of)))
        elif args.command == "snapshot":
            import re
            if not re.fullmatch(r"[0-9a-f]{40}", args.code_commit):
                raise ValueError("Record a full 40-character Git commit SHA.")
            result = service.get_snapshot(args.id)
            if result is None:
                raise ValueError("No saved snapshot is available.")
            result["code_commit"] = args.code_commit
            result["replay"] = bool(result.get("replay")) or bool(args.as_of)
            emit(result, args.output)
        elif args.command == "serve":
            from .web import DiscoverWeb, make_server
            app = DiscoverWeb(service, read_sources(args.sources))
            server = make_server(app, args.port)
            print(f"Discover preview: http://127.0.0.1:{server.server_port}/discover")
            print("The team application has not been modified. Press Ctrl+C to stop.")
            try:
                server.serve_forever()
            finally:
                server.server_close()
        elif args.command == "daily":
            if args.as_of and not args.once:
                raise ValueError("Replay time is allowed only with --once, never with a persistent daily runner.")
            sources = read_sources(args.sources)
            while True:
                emit(service.tick(sources, reference if args.once else stamp(), brief_time=args.time, replay=bool(args.as_of)))
                if args.once:
                    break
                time.sleep(30)
        elif args.command.startswith("import-"):
            from .ingestion import import_newsletter, import_transcript, parse_feed
            if args.path.stat().st_size > 2_000_000:
                raise ValueError("Import exceeds the 2 MB limit.")
            source = Source(args.source_id, args.url, args.name, args.command.removeprefix("import-"))
            payload = args.path.read_bytes()
            if args.command == "import-feed":
                articles = parse_feed(payload, source, reference)
            elif args.command == "import-newsletter":
                articles = import_newsletter(payload, source, reference, published_at=args.published_at)
            else:
                articles = import_transcript(payload.decode("utf-8"), source, reference, args.title, published_at=args.published_at)
            batch = RefreshBatch(articles, [SourceStatus(source.id, source.name, source.url,
                "ok" if articles else "empty", reference.isoformat(), len(articles), "User-supplied source imported.")])
            result = service.ingest(batch, reference, replay=bool(args.as_of))
            emit({"import": result, "digest": service.generate_digest(reference, trigger="import", replay=bool(args.as_of))})
        elif args.command == "evaluate":
            from .evaluation import evaluate_directory
            emit(evaluate_directory(args.directory, reference))
        elif args.command == "comparison-prompt":
            from .evaluation import comparison_prompt
            snapshot = service.get_snapshot(args.id)
            if snapshot is None:
                raise ValueError("No snapshot is available.")
            print(comparison_prompt(snapshot))
        elif args.command == "evaluation-packet":
            from .evaluation import make_packet
            snapshot = json.loads(args.snapshot.read_text(encoding="utf-8"))
            model = json.loads(args.model_output.read_text(encoding="utf-8"))
            if snapshot.get("replay") or args.as_of:
                raise ValueError("Replayed snapshots cannot create prospective human-evaluation packets.")
            emit(make_packet(snapshot, model.pop("items"), model, args.participant, reference.isoformat()), args.output)
        return 0
    except KeyboardInterrupt:
        print("Discover stopped.")
        return 0
    except (ValueError, OSError, KeyError, TypeError) as exc:
        # Avoid printing untrusted content or file contents in the generic error path.
        print(f"Discover command failed ({type(exc).__name__}). Check the documented inputs and source status.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
