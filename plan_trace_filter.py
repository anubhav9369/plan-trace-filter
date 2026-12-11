#!/usr/bin/env python3
"""plan-trace-filter: keep only the events of an approval trace you ask for.

A long run leaves one big ``trace.jsonl`` (the format from
``plan-trace``: one JSON event per line with ``step_id``, ``ts``,
``modality``, ``kind``, ``ref``, ``note``). Before sign-off the human
often wants just one step's record, or only the approvals, or only
the events from one day — without pulling them out by hand. This
tool filters the trace in one command and writes the matching
events back as JSONL.

Usage:
    python3 plan_trace_filter.py <trace.jsonl> [--out FILE]
        [--step ID ...] [--kind KIND ...] [--modality MOD ...]
        [--day YYYY-MM-DD ...] [--since TS] [--until TS]
        [--has-ref | --no-ref] [--invert] [--count] [--json]

Matching: several values for one flag mean OR (``--kind approve
send`` keeps approvals and sends); different flags combine with AND
(``--step s1 --kind approve`` keeps only s1's approvals).
``--day`` matches the UTC date of ``ts``. ``--since`` / ``--until``
are inclusive ISO-8601 bounds (a trailing ``Z`` or an offset is
accepted). ``--invert`` keeps the events that do NOT match.
``--count`` prints only the number of kept events. The filter report
(kept / dropped / total) goes to stderr, so the filtered trace is
the only thing on stdout; ``--json`` prints the report as JSON.

Exit codes: 0 = filtered, 3 = INVALID input (missing file, bad JSON,
event missing ``step_id`` / ``ts``, empty trace, bad ``--day`` /
``--since`` / ``--until`` value, ``--has-ref`` with ``--no-ref``).
"""
import argparse
import json
import re
import sys
from datetime import datetime, timezone

REQUIRED = ["step_id", "ts"]
DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class InvalidInput(Exception):
    """Raised when the input or the flags cannot be honoured."""


def read_trace(path):
    """Read trace.jsonl into a list of events, validating each one."""
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError as e:
        raise InvalidInput("cannot read %s: %s" % (path, e))
    events = []
    for n, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError as e:
            raise InvalidInput("line %d: bad JSON: %s" % (n, e))
        if not isinstance(event, dict):
            raise InvalidInput("line %d: event is not an object" % n)
        for key in REQUIRED:
            if key not in event or event[key] in (None, ""):
                raise InvalidInput("line %d: event missing %r" % (n, key))
        events.append(event)
    if not events:
        raise InvalidInput("empty trace: %s has no events" % path)
    return events


def parse_ts(value, flag):
    """Parse an ISO-8601 timestamp into an aware UTC datetime."""
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        raise InvalidInput("%s: not an ISO-8601 timestamp: %r" % (flag, value))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def event_ts(event, line_no=None):
    """Parse an event's ``ts`` field; raise InvalidInput on bad values."""
    try:
        return parse_ts(str(event["ts"]), "ts")
    except InvalidInput:
        where = "line %d: " % line_no if line_no else ""
        raise InvalidInput("%sevent has bad ts: %r" % (where, event["ts"]))


def parse_day(value):
    """Validate a YYYY-MM-DD day; raise InvalidInput on bad values."""
    if not DAY_RE.match(value):
        raise InvalidInput("--day: not a YYYY-MM-DD date: %r" % value)
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        raise InvalidInput("--day: not a real date: %r" % value)
    return value


def matches(event, args, parsed):
    """True when the event passes every active filter."""
    if args.step and event.get("step_id") not in args.step:
        return False
    if args.kind and event.get("kind") not in args.kind:
        return False
    if args.modality and event.get("modality") not in args.modality:
        return False
    if args.day:
        day = event_ts(event).date().isoformat()
        if day not in args.day:
            return False
    if parsed["since"] is not None and event_ts(event) < parsed["since"]:
        return False
    if parsed["until"] is not None and event_ts(event) > parsed["until"]:
        return False
    if args.has_ref and not event.get("ref"):
        return False
    if args.no_ref and event.get("ref"):
        return False
    return True


def filter_events(events, args):
    """Return (kept, report) for the events under the given filters."""
    parsed = {
        "since": parse_ts(args.since, "--since") if args.since else None,
        "until": parse_ts(args.until, "--until") if args.until else None,
    }
    if args.has_ref and args.no_ref:
        raise InvalidInput("--has-ref and --no-ref cannot be used together")
    kept = []
    for event in events:
        if matches(event, args, parsed) != args.invert:
            kept.append(event)
    return kept, {"total": len(events), "kept": len(kept),
                  "dropped": len(events) - len(kept)}


def build_parser():
    parser = argparse.ArgumentParser(
        description="Filter an approval trace (trace.jsonl) by step, kind, "
                    "modality, day, time range, or evidence presence.")
    parser.add_argument("trace", help="input trace.jsonl")
    parser.add_argument("--out", help="write filtered JSONL here (default: stdout)")
    parser.add_argument("--step", nargs="+", default=[],
                        help="keep only these step_id values")
    parser.add_argument("--kind", nargs="+", default=[],
                        help="keep only these kind values")
    parser.add_argument("--modality", nargs="+", default=[],
                        help="keep only these modality values")
    parser.add_argument("--day", nargs="+", default=[],
                        help="keep only events from these UTC dates (YYYY-MM-DD)")
    parser.add_argument("--since", help="keep events at or after this ISO-8601 time")
    parser.add_argument("--until", help="keep events at or before this ISO-8601 time")
    ref = parser.add_mutually_exclusive_group()
    ref.add_argument("--has-ref", action="store_true",
                     help="keep only events with an evidence ref")
    ref.add_argument("--no-ref", action="store_true",
                     help="keep only events without an evidence ref")
    parser.add_argument("--invert", action="store_true",
                        help="keep the events that do NOT match the filters")
    parser.add_argument("--count", action="store_true",
                        help="print only the number of kept events")
    parser.add_argument("--json", action="store_true",
                        help="print the filter report as JSON (to stderr)")
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        args.day = [parse_day(d) for d in args.day]
        events = read_trace(args.trace)
        kept, report = filter_events(events, args)
    except InvalidInput as e:
        print("INVALID: %s" % e, file=sys.stderr)
        return 3
    if args.count:
        print(report["kept"])
    elif args.out:
        try:
            with open(args.out, "w", encoding="utf-8") as f:
                for event in kept:
                    f.write(json.dumps(event) + "\n")
        except OSError as e:
            print("INVALID: cannot write %s: %s" % (args.out, e), file=sys.stderr)
            return 3
    else:
        for event in kept:
            print(json.dumps(event))
    if args.json:
        print(json.dumps(report), file=sys.stderr)
    else:
        print("kept %d of %d events (%d dropped)"
              % (report["kept"], report["total"], report["dropped"]),
              file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
