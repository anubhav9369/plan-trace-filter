# plan-trace-filter

Keep only the events of an approval trace you ask for — one step's
record, only the approvals, only one day's events — without pulling
them out by hand.

A long run leaves one big `trace.jsonl` (the format from
[`plan-trace`](https://github.com/anubhav9369/plan-trace): one JSON
event per line with `step_id`, `ts`, `modality`, `kind`, `ref`,
`note`). Before sign-off the human often wants a slice of it: one
step's evidence for its reviewer, all the sends in one place, or the
text evidence apart from the audio evidence. This tool filters the
trace in one command and writes the matching events back as JSONL.

## What it does

| Flag | Keeps ... |
|---|---|
| `--step ID ...` | events from those steps |
| `--kind KIND ...` | events of those kinds (`propose`, `approve`, `send`, ...) |
| `--modality MOD ...` | events of those modalities (`text`, `audio`, `image`) |
| `--day YYYY-MM-DD ...` | events from those UTC dates |
| `--since TS` / `--until TS` | events at or after / before an ISO-8601 time (inclusive) |
| `--has-ref` / `--no-ref` | events with / without an evidence `ref` |
| `--invert` | the events that do NOT match the other flags |
| `--count` | prints only the number of kept events |
| `--out FILE` | writes the filtered JSONL to a file instead of stdout |

Several values for one flag mean OR (`--kind approve send` keeps
approvals and sends); different flags combine with AND (`--step s1
--kind approve` keeps only s1's approvals). Events keep their input
order. The filter report (kept / dropped / total) goes to stderr, so
the filtered trace is the only thing on stdout; `--json` prints the
report as JSON.

## Usage

```bash
python3 plan_trace_filter.py <trace.jsonl> [--out FILE]
    [--step ID ...] [--kind KIND ...] [--modality MOD ...]
    [--day YYYY-MM-DD ...] [--since TS] [--until TS]
    [--has-ref | --no-ref] [--invert] [--count] [--json]
```

Exit codes: `0` = filtered, `3` = INVALID input (missing file, bad
JSON, event missing `step_id` / `ts`, empty trace, bad `--day` /
`--since` / `--until` value, `--has-ref` with `--no-ref`). An empty
result is valid — a filter that matches nothing exits 0 with
`kept 0`.

## Example

`examples/trace.jsonl` holds one run of 8 events across 3 steps and
2 days. The approvals only:

```bash
python3 plan_trace_filter.py examples/trace.jsonl --kind approve
```

`examples/approvals.jsonl` is that output: the voice approval from
s2 and the text approval from s3.

```bash
# one step's evidence, counted
python3 plan_trace_filter.py examples/trace.jsonl --step s2 --has-ref --count
# 1

# everything except the proposals
python3 plan_trace_filter.py examples/trace.jsonl --kind propose --invert
```
